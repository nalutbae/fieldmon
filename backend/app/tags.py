"""태그(TAG) 시스템 — SCADA 스타일 태그.

데이터 포인트에 사람이 읽고 관리할 수 있는 이름(태그)을 붙이고, 태그 단위로
현재값/품질/알람을 추적하며, 이력을 tag_values 테이블에 쌓는다.

수명주기
--------
1. 시드(데이터셋 전환 포함)나 CRUD 이후 ``refresh_tags()`` 로 캐시 재구성
2. 매 프레임마다 ``record_frame()`` — 디코딩된 포인트 값 → 태그 값/알람 평가
3. WS 스냅샷에 ``tags`` 배열로 방출 (``tag_snapshot()``)
4. 오래된 이력은 ``prune_tag_values()`` 가 주기적으로 삭제

알람 평가 (deadband 히스테리시스)
----------------------------------
- ``alarm_high`` 이상 / ``alarm_low`` 이하면 즉시 'alarm'
- 한 번 alarm 에 진입하면, 값이 alarm 경계에서 deadband 이상 벗어나기 전까지 유지
- 그 외 ``warn_*`` 구간이면 'warning', 아니면 'normal'
"""

from __future__ import annotations

import math
import os
import time
from datetime import datetime

from . import expression as expr_mod

QualityGood = "good"
QualityUnbound = "unbound"
QualityBad = "bad"
#: 마지막 값은 있으나 소스 기기가 침묵 중 (OPC 의 "Uncertain — last usable value")
QualityStale = "stale"


# tag_values.ts 저장 포맷.
#
# SQLite 의 ``datetime('now','localtime')`` 출력과 **같은 레이아웃**(공백 구분)을
# 써야 한다. 'T' 구분자를 쓰면 문자열 비교에서 ' '(0x20) < 'T'(0x54) 때문에
# 같은 날짜의 모든 행이 경계값보다 "크다"고 판정되어 시간 창 필터가 무력화된다.
# 밀리초 접미사는 초 필드 뒤에 붙으므로 사전순 비교가 그대로 성립한다.
TS_FORMAT = "%Y-%m-%d %H:%M:%S.%f"


def _now_iso() -> str:
    return datetime.now().strftime(TS_FORMAT)[:-3]


def ts_from_epoch(epoch: float) -> str:
    """epoch(초) → tag_values.ts 와 같은 포맷의 로컬 타임스탬프.

    ``from``/``to`` 쿼리 파라미터(epoch) 를 저장 포맷으로 변환할 때 쓴다.
    """
    return datetime.fromtimestamp(float(epoch)).strftime(TS_FORMAT)[:-3]


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


#: 태그 값 이력 보관기간 (일). 환경변수로 조정할 수 있다.
TAG_HISTORY_DAYS_ENV = "FIELDMON_TAG_HISTORY_DAYS"

#: 보관기간 기본값 (일)
TAG_HISTORY_DAYS_DEFAULT = 7


def tag_history_days() -> int:
    """태그 값 이력 보관기간(일). 잘못된 값이면 기본값으로 대체한다."""
    days = _env_int(TAG_HISTORY_DAYS_ENV, TAG_HISTORY_DAYS_DEFAULT)
    return days if days > 0 else TAG_HISTORY_DAYS_DEFAULT


# ---------------------------------------------------------------- 알람 평가

def eval_tag_alarm(prev: str, value: float, tag: dict) -> str:
    """데드밴드 히스테리시스가 적용된 알람 판정."""
    ah, al = tag.get("alarm_high"), tag.get("alarm_low")
    wh, wl = tag.get("warn_high"), tag.get("warn_low")
    db = tag.get("deadband") or 0.0

    if ah is not None and value >= ah:
        return "alarm"
    if al is not None and value <= al:
        return "alarm"
    if prev == "alarm":
        # 히스테리시스: 경계에서 deadband 만큼 벗어나야만 해제
        if ah is not None and value > ah - db:
            return "alarm"
        if al is not None and value < al + db:
            return "alarm"
    if (wh is not None and value >= wh) or (wl is not None and value <= wl):
        return "warning"
    return "normal"


# ---------------------------------------------------------------- 캐시

def empty_state() -> dict:
    return {
        "tags": [],          # 바인딩까지 해석된 태그 목록
        "by_point": {},      # point_id -> [tag_id]
        "state": {},         # tag_id -> {value, quality, alarm, ts}
        "inserts": 0,        # 누적 insert 카운터 (보존기간 정리용)
    }


async def _fetch_rows(db):
    cur = await db.execute(
        """
        SELECT t.id, t.name, t.description, t.group_id, t.kind, t.source,
               t.device_id, t.point_id, t.device_slave, t.point_name,
               t.unit, t.precision, t.expression,
               t.warn_low, t.warn_high, t.alarm_low, t.alarm_high, t.deadband,
               t.color, t.enabled, g.name AS group_name
          FROM tags t
          LEFT JOIN tag_groups g ON g.id = t.group_id
         ORDER BY COALESCE(g.sort_order, 999), t.name COLLATE NOCASE
        """
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in await cur.fetchall()]


async def _resolve_bindings(db, tags: list[dict]) -> None:
    """(slave, 포인트명) → 현재 point_id 로 바인딩을 재해석한다 (데이터셋 전환 대응)."""
    cur = await db.execute(
        """
        SELECT d.slave_address, dp.name, dp.id AS point_id, d.id AS device_id, d.name AS device_name
          FROM data_points dp JOIN devices d ON d.id = dp.device_id
        """
    )
    by_key = {(r[0], r[1]): {"point_id": r[2], "device_id": r[3], "device_name": r[4]}
              for r in await cur.fetchall()}
    for t in tags:
        if t["source"] != "point":
            t["bound"] = True
            t["device_name"] = None
            continue
        hit = None
        if t.get("device_slave") is not None and t.get("point_name"):
            hit = by_key.get((t["device_slave"], t["point_name"]))
        if hit:
            t["point_id"] = hit["point_id"]
            t["device_id"] = hit["device_id"]
            t["device_name"] = hit["device_name"]
            t["bound"] = True
        else:
            t["point_id"] = None
            t["device_id"] = None
            t["device_name"] = None
            t["bound"] = False


def build_expression_plan(tags: list[dict]) -> dict:
    """표현식 태그의 컴파일 결과와 평가 순서를 계산한다.

    반환: {
        "order": [tag_id, ...],          # 위상정렬된 평가 순서 (순환/오류 태그 제외)
        "compiled": {tag_id: (ast, ref_names)},
        "errors": {tag_id: message},     # 파싱/순환/미참조 오류
    }
    """
    by_name = {t["name"]: t for t in tags}
    expr_tags = [t for t in tags if t["source"] == "expression"]
    compiled: dict[int, tuple] = {}
    errors: dict[int, str] = {}

    for t in expr_tags:
        src = (t.get("expression") or "").strip()
        try:
            ast, refs = expr_mod.compile_expression(src)
        except expr_mod.ExprError as e:
            errors[t["id"]] = str(e)
            continue
        missing = sorted(r for r in refs if r not in by_name)
        if missing:
            errors[t["id"]] = f"알 수 없는 태그 참조: {', '.join(missing)}"
            continue
        compiled[t["id"]] = (ast, refs)

    # 위상정렬 — 표현식 태그 간 의존 그래프에서 순환 탐지
    id_by_name = {t["name"]: t["id"] for t in expr_tags}
    deps: dict[int, set[int]] = {}
    for t in expr_tags:
        if t["id"] in errors:
            continue
        deps[t["id"]] = {
            id_by_name[r] for r in compiled[t["id"]][1] if r in id_by_name
        }

    WHITE, GRAY, BLACK = 0, 1, 2
    color = {tid: WHITE for tid in deps}
    order: list[int] = []

    def visit(u: int, stack: list[int]) -> bool:
        color[u] = GRAY
        for v in deps.get(u, ()):  # 의존 태그를 먼저 평가
            if color.get(v) == WHITE:
                if not visit(v, stack + [u]):
                    return False
            elif color.get(v) == GRAY:
                cycle = stack + [u, v]
                label = " → ".join(
                    next((tt["name"] for tt in expr_tags if tt["id"] == tid), str(tid))
                    for tid in cycle
                )
                for tid in set(cycle):
                    errors[tid] = f"순환 참조: {label}"
                return False
        color[u] = BLACK
        order.append(u)
        return True

    for t in expr_tags:
        tid = t["id"]
        if tid in deps and color.get(tid) == WHITE:
            visit(tid, [])

    # 순환에 연루된 태그는 평가 순서에서 제외
    order = [tid for tid in order if tid not in errors]
    return {"order": order, "compiled": compiled, "errors": errors}


def validate_expression(tags: list[dict], name: str, source_expr: str) -> str | None:
    """저장 전 검증 — 파싱/미참조/순환을 검사해 오류 메시지(또는 None)를 반환."""
    candidate = [dict(t) for t in tags]
    for t in candidate:
        if t["name"] == name:
            t["source"] = "expression"
            t["expression"] = source_expr
            break
    else:
        candidate.append({"id": -1, "name": name, "source": "expression",
                          "expression": source_expr})
    plan = build_expression_plan(candidate)
    for t in candidate:
        if t["name"] == name and t["id"] in plan["errors"]:
            return plan["errors"][t["id"]]
    return None


async def evaluate_expression_tags(db, STATE: dict, record: bool = True) -> int:
    """표현식 태그를 위상 순서로 평가해 tag_state 를 갱신한다.

    tag_values 삽입은 값/품질 변화 또는 30초 하트비트일 때만 (과다 쓰기 방지).

    - 입력이 하나라도 없거나(None) 비활성이면 평가 생략, state 에 사유 기록
    - 수치 오류(0 나누기 등)는 quality='bad', tag_values 에 value=NULL 로 기록
    - 반환값은 갱신된 표현식 태그 수
    """
    plan = STATE.get("expr_plan")
    if not plan:
        return 0
    tags = STATE.get("tags", [])
    by_id = {t["id"]: t for t in tags}
    by_name = {t["name"]: t for t in tags}
    tag_state = STATE["tag_state"]
    ts = _now_iso()
    now_mono = time.monotonic()
    last_ins = STATE.setdefault("derived_last_insert", {})
    HEARTBEAT_S = 30.0
    rows = []
    evaluated = 0

    def want_insert(tid, value, quality):
        key = (value, quality)
        prev = last_ins.get(tid)
        if prev is not None and prev[0] == key and (now_mono - prev[1]) < HEARTBEAT_S:
            return False
        last_ins[tid] = (key, now_mono)
        return True

    stale_inputs: list[str] = []

    def ref_value(name: str):
        t = by_name.get(name)
        if t is None:
            raise expr_mod.ExprError(f"알 수 없는 태그 참조: {name}")
        st = tag_state.get(t["id"])
        if not st or st.get("value") is None:
            raise expr_mod.ExprError(f"참조 태그 '{name}' 값 없음")
        if st.get("quality") == QualityStale:
            stale_inputs.append(name)
        return float(st["value"])

    for tid in plan["order"]:
        tag = by_id.get(tid)
        if tag is None or not tag.get("enabled"):
            continue
        ast, _refs = plan["compiled"][tid]
        prev = tag_state.get(tid, {})
        stale_inputs.clear()
        try:
            value = expr_mod.eval_ast(ast, ref_value)
        except expr_mod.ExprError as e:
            # 입력 부재 계열 — tag_values 를 오염시키지 않고 상태만 기록
            tag_state[tid] = {"value": None, "quality": QualityBad,
                              "alarm": prev.get("alarm", "normal"), "ts": ts,
                              "error": str(e)}
            continue
        if value is None or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))):
            tag_state[tid] = {"value": None, "quality": QualityBad,
                              "alarm": prev.get("alarm", "normal"), "ts": ts,
                              "error": "계산 결과가 유효하지 않습니다 (0으로 나누기 등)"}
            if want_insert(tid, None, QualityBad):
                rows.append((tid, ts, None, None, QualityBad))
            evaluated += 1
            continue
        value = float(value)
        alarm = eval_tag_alarm(prev.get("alarm", "normal"), value, tag)
        # 입력 중 하나라도 stale 이면 결과도 stale — 오래된 값으로 계산한 결과를
        # 'good' 으로 내보내지 않는다.
        quality = QualityStale if stale_inputs else QualityGood
        tag_state[tid] = {"value": value, "quality": quality, "alarm": alarm,
                          "ts": ts, "error": None}
        if want_insert(tid, value, quality):
            rows.append((tid, ts, value, None, quality))
        evaluated += 1

    # 컴파일/순환 오류 태그 — 상태에 오류만 기록 (이력에는 남기지 않음)
    for tid, msg in plan["errors"].items():
        if tid in by_id:
            tag_state[tid] = {"value": None, "quality": QualityBad,
                              "alarm": tag_state.get(tid, {}).get("alarm", "normal"),
                              "ts": ts, "error": msg}

    if rows and record:
        await db.executemany(
            "INSERT INTO tag_values (tag_id, ts, value, value_text, quality) VALUES (?,?,?,?,?)",
            rows,
        )
        STATE["tag_inserts"] = STATE.get("tag_inserts", 0) + len(rows)
        if STATE["tag_inserts"] >= 500:
            STATE["tag_inserts"] = 0
            await prune_tag_values(db, _env_int("FIELDMON_TAG_HISTORY_DAYS", 7))
    return evaluated


async def refresh_tags(db, STATE: dict) -> None:
    """DB → STATE['tags*'] 재구성. CRUD/시드/데이터셋 전환 후 호출."""
    tags = await _fetch_rows(db)
    await _resolve_bindings(db, tags)
    state = STATE.setdefault("tag_state", {})
    keep = {t["id"] for t in tags}
    STATE["tags"] = tags
    STATE["tag_state"] = {k: v for k, v in state.items() if k in keep}
    by_point: dict[int, list[int]] = {}
    for t in tags:
        if t["source"] == "point" and t["bound"] and t["point_id"] is not None and t["enabled"]:
            by_point.setdefault(t["point_id"], []).append(t["id"])
    STATE["tags_by_point"] = by_point
    STATE["expr_plan"] = build_expression_plan(tags)
    # 표현식 태그를 즉시 1회 평가 (초기 값/오류 표시). 실패해도 기동을 막지 않는다.
    try:
        await evaluate_expression_tags(db, STATE, record=False)
    except Exception as exc:  # noqa: BLE001 — 평가 실패가 기동을 막아선 안 됨
        print(f"[tags] 표현식 초기 평가 실패: {exc}", flush=True)


# ---------------------------------------------------------------- 기록

async def record_frame_values(db, STATE: dict, items: list[dict]) -> int:
    """process_frame 결과 items 로 바인딩된 태그 값을 기록한다."""
    by_point = STATE.get("tags_by_point") or {}
    if not items or (not by_point and not (STATE.get("expr_plan") or {}).get("order")):
        return 0
    if not by_point:
        STATE["derived_pending"] = True
        return 0
    id_map = {t["id"]: t for t in STATE.get("tags", [])}
    tag_state = STATE["tag_state"]
    ts = _now_iso()
    epoch = time.time()
    rows = []
    for item in items:
        for tag_id in by_point.get(item["point_id"], ()):  # point → tags
            tag = id_map.get(tag_id)
            if not tag:
                continue
            v = item["value"]
            prev = tag_state.get(tag_id, {})
            alarm = eval_tag_alarm(prev.get("alarm", "normal"), v, tag)
            # "updated" 는 stale 판정용 epoch — ts 문자열을 다시 파싱하지 않기 위함
            tag_state[tag_id] = {"value": v, "quality": QualityGood, "alarm": alarm,
                                 "ts": ts, "updated": epoch}
            rows.append((tag_id, ts, v, None, QualityGood))
    if not rows:
        STATE["derived_pending"] = True
        return 0
    await db.executemany(
        "INSERT INTO tag_values (tag_id, ts, value, value_text, quality) VALUES (?,?,?,?,?)",
        rows,
    )
    STATE["tag_inserts"] = STATE.get("tag_inserts", 0) + len(rows)
    if STATE["tag_inserts"] >= 500:
        STATE["tag_inserts"] = 0
        await prune_tag_values(db, _env_int("FIELDMON_TAG_HISTORY_DAYS", 7))
    STATE["derived_pending"] = True
    return len(rows)


async def record_manual_value(db, STATE: dict, tag_id: int, value: float) -> dict:
    """수동(manual) 태그에 값을 기록하고 기록된 상태를 반환한다."""
    tag = next((t for t in STATE.get("tags", []) if t["id"] == tag_id), None)
    if tag is None:
        raise KeyError(f"태그 {tag_id} 없음")
    ts = _now_iso()
    prev = STATE["tag_state"].get(tag_id, {})
    alarm = eval_tag_alarm(prev.get("alarm", "normal"), value, tag)
    await db.execute(
        "INSERT INTO tag_values (tag_id, ts, value, value_text, quality) VALUES (?,?,?,?,?)",
        (tag_id, ts, value, None, QualityGood),
    )
    await db.commit()
    state = {"value": value, "quality": QualityGood, "alarm": alarm, "ts": ts}
    STATE["tag_state"][tag_id] = state
    # 이 태그를 참조하는 표현식 태그들도 갱신
    await evaluate_expression_tags(db, STATE)
    return STATE["tag_state"].get(tag_id, state)


def mark_stale_tags(STATE: dict, now: float, timeout_s: float) -> bool:
    """``timeout_s`` 동안 갱신되지 않은 포인트 태그의 품질을 'stale' 로 내린다.

    값과 알람 상태는 그대로 둔다 (마지막으로 알려진 값). 기기가 다시 보고하면
    ``record_frame_values`` 가 품질을 'good' 으로 되돌린다.
    수동(manual) 태그는 사람이 넣은 값이라 시간이 지나도 stale 이 되지 않는다.
    하나라도 바뀌면 True — 호출 측이 파생 태그를 다시 평가해 품질을 전파한다.
    """
    tag_state = STATE.get("tag_state") or {}
    changed = False
    for t in STATE.get("tags", []):
        if t.get("source") != "point":
            continue
        st = tag_state.get(t["id"])
        if not st or st.get("quality") != QualityGood:
            continue
        updated = st.get("updated")
        if updated is not None and now - updated > timeout_s:
            st["quality"] = QualityStale
            changed = True
    return changed


async def prune_tag_values(db, days: int) -> None:
    """보관기간이 지난 태그 이력을 삭제한다.

    기본 7일 (``FIELDMON_TAG_HISTORY_DAYS``). 주기적으로 호출된다.
    """
    await db.execute(
        "DELETE FROM tag_values WHERE ts < datetime('now', 'localtime', ?)",
        (f"-{int(days)} days",),
    )
    await db.commit()


def find_expression_dependents(tags: list[dict], name: str) -> list[str]:
    """`name` 을 참조하는 표현식 태그의 이름 목록 (자기참조 포함).

    이름 변경/삭제 시 깨지는 파생 태그를 미리 알려주기 위한 용도.
    """
    deps: list[str] = []
    for t in tags:
        if t.get("source") != "expression":
            continue
        try:
            _ast, refs = expr_mod.compile_expression(t.get("expression") or "")
        except expr_mod.ExprError:
            continue  # 이미 깨진 수식은 방해하지 않음
        if name in refs:
            deps.append(t["name"])
    return sorted(deps)


# ---------------------------------------------------------------- 스냅샷

def tag_snapshot(STATE: dict) -> list[dict]:
    """WS 스냅샷에 실을 태그 목록 (값+품질+알람 포함)."""
    out = []
    for t in STATE.get("tags", []):
        st = STATE.get("tag_state", {}).get(t["id"]) or {}
        if t["source"] == "point" and not t.get("bound"):
            quality = QualityUnbound
        else:
            quality = st.get("quality", QualityGood) if st else QualityUnbound
        out.append({
            "id": t["id"],
            "name": t["name"],
            "group_id": t["group_id"],
            "kind": t["kind"],
            "unit": t["unit"],
            "color": t["color"],
            "enabled": bool(t["enabled"]),
            "source": t["source"],
            "bound": bool(t.get("bound", False)),
            "value": st.get("value"),
            "quality": quality,
            "alarm": st.get("alarm", "normal"),
            "ts": st.get("ts"),
            "expression": t.get("expression"),
            "expression_error": st.get("error") if t["source"] == "expression" else None,
        })
    return out


def tag_public(t: dict, STATE: dict) -> dict:
    """REST 응답용 (현재값 포함 전체 필드)."""
    st = STATE.get("tag_state", {}).get(t["id"]) or {}
    if t["source"] == "point" and not t.get("bound"):
        quality = QualityUnbound
    else:
        quality = st.get("quality", QualityGood)
    return {
        "id": t["id"],
        "name": t["name"],
        "description": t["description"],
        "group_id": t["group_id"],
        "group_name": t.get("group_name"),
        "kind": t["kind"],
        "source": t["source"],
        "device_id": t.get("device_id"),
        "device_name": t.get("device_name"),
        "point_id": t.get("point_id"),
        "device_slave": t.get("device_slave"),
        "point_name": t.get("point_name"),
        "unit": t["unit"],
        "precision": t["precision"],
        "warn_low": t["warn_low"], "warn_high": t["warn_high"],
        "alarm_low": t["alarm_low"], "alarm_high": t["alarm_high"],
        "deadband": t["deadband"],
        "color": t["color"],
        "enabled": bool(t["enabled"]),
        "bound": bool(t.get("bound", t["source"] == "manual")),
        "value": st.get("value"),
        "quality": quality,
        "alarm": st.get("alarm", "normal"),
        "value_ts": st.get("ts"),
        "expression": t.get("expression"),
        "expression_error": st.get("error") if t["source"] == "expression" else None,
    }
