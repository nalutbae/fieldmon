"""알람 액션 — 태그 알람 전이를 감지해 규칙을 실행한다.

설계 노트
---------
- 전이 감지는 WS 브로드캐스트 루프(~0.3s)마다 ``check_alarm_transitions`` 가 수행한다.
  직전 상태는 ``STATE["alarm_prev"]`` 에만 유지되고, 재기동 시 오발보를 막기 위해
  첫 관측은 '기준점'만 잡고 전이를 발생시키지 않는다.
- 규칙은 DB(alarm_rules)에 저장하고 매 전이 배치마다 읽는다 (전이 자체가 드묾).
- 쿨다운은 프로세스 메모리(monotonic) 기준 — 재기동 시 초기화되어도 무해하다.
- 웹훅은 urllib(stdlib)을 스레드에서 실행, 5초 타임아웃, http/https 만 허용.
- set_tag 액션은 대상이 source='manual' 인 태그여야 한다 (인터락 시뮬레이션).
- 자기 자신을 set_tag 하는 규칙은 거부한다 (기록 혼란 방지).
- 액션 실행 결과는 alarm_actions 에 모두 남는다 (성공/실패 무관).
"""

from __future__ import annotations

import asyncio
import json
import time
import urllib.error
import urllib.request
from datetime import datetime

from . import tags as tags_mod

TRIGGERS = ("alarm", "warning", "recovered", "any")
ACTION_TYPES = ("webhook", "set_tag")
WEBHOOK_TIMEOUT_S = 5.0
WEBHOOK_MAX_BODY_LOG = 300


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _rank(level: str) -> int:
    return {"normal": 0, "warning": 1, "alarm": 2}.get(level, 0)


def trigger_matches(trigger: str, frm: str, to: str) -> bool:
    """규칙 트리거가 (from→to) 전이에 반응하는지."""
    if trigger == "alarm":
        return to == "alarm" and frm != "alarm"
    if trigger == "warning":
        # 정상 → (경고|알람) 으로 '악화'되는 순간만
        return frm == "normal" and to in ("warning", "alarm")
    if trigger == "recovered":
        return to == "normal" and frm != "normal"
    if trigger == "any":
        return frm != to
    return False


# ---------------- 규칙 실행 ----------------

def _webhook_payload(rule: dict, tag: dict, frm: str, to: str, value, ts: str) -> dict:
    return {
        "event": "tag_alarm",
        "rule": rule["name"],
        "tag": tag.get("name"),
        "from": frm,
        "to": to,
        "value": value,
        "unit": tag.get("unit") or "",
        "ts": ts,
        "severity": to,
    }


def _post_json(url: str, payload: dict) -> str:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "fieldmon/1.0"},
    )
    with urllib.request.urlopen(req, timeout=WEBHOOK_TIMEOUT_S) as resp:
        status = getattr(resp, "status", None) or resp.getcode()
        if 200 <= int(status) < 300:
            return f"ok (HTTP {status})"
        raise RuntimeError(f"HTTP {status}")


async def _execute_rule(db, STATE: dict, rule: dict, tag: dict, frm: str, to: str, value, test: bool = False) -> str:
    ts = _now_iso()
    rule_id, name = rule["id"], rule["name"]
    action_type = rule["action_type"]
    target = rule["action_target"]
    result: str
    try:
        if action_type == "webhook":
            payload = _webhook_payload(rule, tag, frm, to, value, ts)
            result = await asyncio.to_thread(_post_json, target, payload)
        elif action_type == "set_tag":
            tid = int(target)
            raw_val = (rule.get("action_payload") or "1").strip()
            val = float(raw_val)
            if tid == tag.get("id"):
                raise RuntimeError("자기 자신을 대상으로 쓸 수 없습니다")
            tgt = next((t for t in STATE.get("tags", []) if t["id"] == tid), None)
            if tgt is None:
                raise RuntimeError(f"대상 태그 {tid} 없음")
            if tgt["source"] != "manual":
                raise RuntimeError(f"대상 태그 '{tgt['name']}' 은(는) 수동 입력 태그가 아닙니다")
            await tags_mod.record_manual_value(db, STATE, tid, val)
            result = f"ok (태그 '{tgt['name']}' ← {val})"
        else:
            result = f"error: unknown action_type {action_type}"
    except Exception as exc:  # noqa: BLE001 — 액션 실패가 루프를 멈추면 안 됨
        result = f"error: {exc}"[:300]

    await db.execute(
        "INSERT INTO alarm_actions (ts, rule_id, rule_name, tag_id, tag_name, action_type, target, result, test)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (ts, rule_id, name, tag.get("id"), tag.get("name"), action_type, target, result, 1 if test else 0),
    )
    await db.execute(
        "UPDATE alarm_rules SET last_fired_at=?, last_result=?, updated_at=datetime('now') WHERE id=?",
        (ts, result[:300], rule_id),
    )
    return result


async def check_alarm_transitions(db, STATE: dict) -> int:
    """태그들의 알람 상태를 직전 스냅샷과 비교해 전이를 기록하고 액션을 실행한다."""
    prev: dict[int, str] = STATE.setdefault("alarm_prev", {})
    tags = STATE.get("tags", [])
    tag_state = STATE.get("tag_state", {})
    transitions = []
    for t in tags:
        tid = t["id"]
        cur = tag_state.get(tid, {}).get("alarm", "normal")
        old = prev.get(tid)
        if old is None:
            prev[tid] = cur
            continue
        if old != cur:
            transitions.append((t, old, cur))
            prev[tid] = cur
    if not transitions:
        return 0

    # 규칙은 전이가 있을 때만 읽는다 (빈도 낮음)
    cur = await db.execute(
        "SELECT id, name, tag_id, trigger, action_type, action_target, action_payload,"
        " cooldown_s, enabled FROM alarm_rules WHERE enabled = 1"
    )
    cols = [d[0] for d in cur.description]
    rules = [dict(zip(cols, r)) for r in await cur.fetchall()]

    now_mono = time.monotonic()
    fired = STATE.setdefault("alarm_rule_fired", {})

    for tag, frm, to in transitions:
        value = tag_state.get(tag["id"], {}).get("value")
        await db.execute(
            "INSERT INTO alarm_events (tag_id, tag_name, from_alarm, to_alarm, value) VALUES (?,?,?,?,?)",
            (tag["id"], tag["name"], frm, to, value),
        )
        for rule in rules:
            if rule["tag_id"] != tag["id"]:
                continue
            if not trigger_matches(rule["trigger"], frm, to):
                continue
            # "아직 발화한 적 없음" 은 None 으로 구분한다. 0.0 을 쓰면 monotonic 시계가
            # 부팅 후 경과 시간이라, 재부팅 직후(경과 < cooldown) 첫 발화까지 막힌다.
            last = fired.get(rule["id"])
            if last is not None and now_mono - last < (rule["cooldown_s"] or 0):
                continue
            fired[rule["id"]] = now_mono
            await _execute_rule(db, STATE, rule, tag, frm, to, value)

    await db.commit()
    return len(transitions)


async def fire_rule_now(db, STATE: dict, rule_id: int) -> str:
    """수동 발화(테스트) — 쿨다운 무시, 현재 상태 기준으로 액션만 실행."""
    cur = await db.execute(
        "SELECT id, name, tag_id, trigger, action_type, action_target, action_payload FROM alarm_rules WHERE id=?",
        (rule_id,),
    )
    row = await cur.fetchone()
    if not row:
        raise KeyError(f"규칙 {rule_id} 없음")
    cols = [d[0] for d in cur.description]
    rule = dict(zip(cols, row))
    tag = next((t for t in STATE.get("tags", []) if t["id"] == rule["tag_id"]), None)
    if tag is None:
        raise KeyError(f"태그 {rule['tag_id']} 없음 (삭제되었나요?)")
    st = STATE.get("tag_state", {}).get(tag["id"], {})
    result = await _execute_rule(db, STATE, rule, tag, st.get("alarm", "normal"),
                                 st.get("alarm", "normal"), st.get("value"), test=True)
    await db.commit()
    return result


async def prune_alarm_history(db, days: int) -> None:
    """알람 이력(alarm_events/actions)을 보관기간만큼 정리한다."""
    await db.execute(
        "DELETE FROM alarm_events WHERE ts < datetime('now', 'localtime', ?)",
        (f"-{int(days)} days",),
    )
    await db.execute(
        "DELETE FROM alarm_actions WHERE ts < datetime('now', 'localtime', ?)",
        (f"-{int(days)} days",),
    )
    await db.commit()
