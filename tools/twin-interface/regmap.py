"""레지스터 맵(JSON) — fieldmon 통신 인터페이스를 하나의 원본으로 맞추는 도구 (설명서 23장)

    python regmap.py check   map.json                                   # 맵 자체 점검 (겹침·비트 충돌·블록 넘침)
    python regmap.py doc     map.json -o docs/REGMAP.md                 # PLC 담당자용 주소표 (Markdown)
    python regmap.py dataset map.json --id my-line --name "우리 라인" -o backend/app/datasets/my_line.py
    python regmap.py apply   map.json --url http://localhost:8710 --modbus 192.168.0.10:502   # 실행 중인 fieldmon 에 등록
    python regmap.py verify  map.json --url http://localhost:8710 --modbus 192.168.0.10:502   # 구성 + 실제 값 대조

맵 형식 (예: regmap.example.json)
  {
    "title", "version", "plc_base": "D03000", "block_size": 20,
    "transport": {"protocol": "Modbus TCP", "port": 502, "byte_order": "ABCD", ...},
    "command": {"addr": 900, "plc": "D03900", "slave": 2, "codes": {"1": "시작", ...}},
    "devices": [
      {"slave": 1, "start": 0, "name": "메인 PLC", "desc": "...", "points": [
         {"r": 0, "name": "운전", "src": "plc.flags", "bit": 0},
         {"r": 2, "name": "토출 압력", "src": "p.out10", "type": "i16", "scale": 0.1, "unit": "bar", "min": 0, "max": 12}
      ]},
      {"slave": 7, "start": 120, "name": "로봇1", "vars": {"n": 0}, "points": "robot"}     # 템플릿 사용
    ],
    "templates": {"robot": [{"r": 0, "name": "상태", "src": "rob.{n}.st"}, ...]},
    "tags": [...], "relations": [...]          # (선택) fieldmon 태그·관계
  }

fieldmon 대응 규칙 (모든 도구가 같은 규칙을 쓴다)
  기기   slave_address = slave, mb_function = 3 (FC03 Holding), mb_start = start, mb_count = 자동
  포인트 byte_index = r × 2, byte_length 2, data_type = INT16 (type i16) | UINT16, byte_order = ABCD,
         bit_index = bit, scale, unit, alarm_min = min, alarm_max = max
  Modbus 주소 n (0부터) = PLC 디바이스 plc_base + n
표준 라이브러리만 쓴다 (Modbus TCP·WebSocket 클라이언트 내장).
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import socket
import struct
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# ───────────────────────── 맵 읽기 ─────────────────────────


def load_map(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def points_of(m: dict, d: dict) -> list[dict]:
    pts = d["points"]
    if isinstance(pts, list):
        return pts
    tpl = m.get("templates", {}).get(pts)
    if tpl is None:
        raise SystemExit(f"국번 {d['slave']}: 템플릿 '{pts}' 없음")
    vars_ = dict(d.get("vars", {}))
    for legacy in ("robot", "axis"):  # 이전 형식 호환
        if legacy in d and "n" not in vars_:
            vars_["n"] = d[legacy]
    out = []
    for p in tpl:
        q = dict(p)
        for k, v in vars_.items():
            q["src"] = q.get("src", "").replace("{" + k + "}", str(v))
            q["name"] = q["name"].replace("{" + k + "}", str(v))
        out.append(q)
    return out


def fm_device(d: dict) -> dict:
    return {"slave_address": int(d["slave"]), "name": d["name"], "description": d.get("desc", ""),
            "mb_function": 3, "mb_start": int(d["start"]), "mb_count": None}


def fm_point(p: dict) -> dict:
    return {"name": p["name"], "byte_index": int(p["r"]) * 2, "byte_length": 2,
            "data_type": "INT16" if p.get("type") == "i16" else "UINT16",
            "scale": float(p.get("scale", 1.0)), "unit": p.get("unit", ""),
            "alarm_min": p.get("min"), "alarm_max": p.get("max"),
            "byte_order": "ABCD", "bit_index": p.get("bit")}


def plc_dev(m: dict, addr: int, bit: int | None = None) -> str:
    base = m.get("plc_base")
    if not base:
        return ""
    mm = re.match(r"([A-Za-z%]+)(\d+)", base)
    prefix, num, width = mm.group(1), int(mm.group(2)), len(mm.group(2))
    s = f"{prefix}{str(num + addr).zfill(width)}"
    return s + (f".{bit:X}" if bit is not None else "")


def decode(raw: int, p: dict) -> float:
    if p.get("bit") is not None:
        return float((raw >> int(p["bit"])) & 1)
    v = raw - 0x10000 if p.get("type") == "i16" and raw > 0x7FFF else raw
    return v * float(p.get("scale", 1.0))


# ───────────────────────── check ─────────────────────────


def cmd_check(m: dict) -> int:
    bs = int(m.get("block_size", 0)) or None
    errors, warns = [], []
    slaves, blocks = set(), []
    total = 0
    for d in m["devices"]:
        s, start = int(d["slave"]), int(d["start"])
        if s in slaves:
            errors.append(f"국번 {s} 중복")
        slaves.add(s)
        pts = points_of(m, d)
        total += len(pts)
        if not pts:
            errors.append(f"국번 {s} {d['name']}: 포인트 없음")
            continue
        top = max(int(p["r"]) for p in pts)
        size = bs or top + 1
        if bs and top >= bs:
            errors.append(f"국번 {s}: r={top} 가 블록 크기 {bs} 를 넘음")
        if bs and start != (s - 1) * bs:
            warns.append(f"국번 {s}: start {start} ≠ (국번−1)×{bs} = {(s - 1) * bs} (규칙을 벗어남 — 의도라면 무시)")
        blocks.append((start, start + size, s))
        names, regs = set(), {}
        for p in pts:
            if p["name"] in names:
                errors.append(f"국번 {s}: 포인트 이름 '{p['name']}' 중복")
            names.add(p["name"])
            r = int(p["r"])
            if p.get("type") not in (None, "u16", "i16"):
                errors.append(f"국번 {s} '{p['name']}': type {p.get('type')} (u16 | i16 만)")
            if p.get("bit") is not None and not 0 <= int(p["bit"]) <= 15:
                errors.append(f"국번 {s} '{p['name']}': bit {p['bit']} (0~15)")
            if float(p.get("scale", 1.0)) == 0:
                errors.append(f"국번 {s} '{p['name']}': scale 0")
            prev = regs.get(r)
            if prev is None:
                regs[r] = {"src": p.get("src"), "bits": {p.get("bit")} if p.get("bit") is not None else set(), "word": p.get("bit") is None}
            else:
                if prev["src"] != p.get("src"):
                    errors.append(f"국번 {s} r={r}: 원천 키 충돌 {prev['src']} / {p.get('src')}")
                if p.get("bit") is None or prev["word"]:
                    errors.append(f"국번 {s} r={r}: 워드 포인트와 다른 포인트가 같은 레지스터")
                elif p["bit"] in prev["bits"]:
                    errors.append(f"국번 {s} r={r}: 비트 {p['bit']} 중복")
                else:
                    prev["bits"].add(p["bit"])
    blocks.sort()
    for (a0, a1, s0), (b0, b1, s1) in zip(blocks, blocks[1:]):
        if b0 < a1:
            errors.append(f"국번 {s0} 블록 [{a0},{a1}) 과 국번 {s1} 블록 [{b0},{b1}) 이 겹침")
    span = max(b[1] for b in blocks) if blocks else 0
    cmd = m.get("command")
    if cmd:
        a = int(cmd["addr"])
        if any(b0 <= a < b1 for b0, b1, _ in blocks):
            errors.append(f"명령 레지스터 {a} 가 읽기 블록 안에 있음")
        if not cmd.get("codes"):
            warns.append("명령 코드 표(codes)가 비어 있음")
    for t in m.get("tags", []):
        if t.get("slave") is not None and not any(
                int(d["slave"]) == t["slave"] and any(p["name"] == t.get("point") for p in points_of(m, d)) for d in m["devices"]):
            errors.append(f"태그 '{t['name']}': 국번 {t['slave']} 포인트 '{t.get('point')}' 없음")
    print(f"{m.get('title', '레지스터 맵')} v{m.get('version', '?')} — 기기 {len(m['devices'])} · 포인트 {total} · "
          f"읽기 영역 0~{span - 1} ({plc_dev(m, 0)}~{plc_dev(m, span - 1)})" + (f" · 명령 {cmd['addr']}" if cmd else ""))
    for w in warns:
        print("  주의", w)
    for e in errors:
        print("  오류", e)
    print("통과" if not errors else f"오류 {len(errors)}건")
    return 1 if errors else 0


# ───────────────────────── doc ─────────────────────────


def cmd_doc(m: dict, out: str) -> int:
    L = [f"# {m.get('title', '레지스터 맵')}", "",
         f"> 버전 {m.get('version', '?')} · **생성 문서 — 직접 고치지 마세요.** 원본: 레지스터 맵 JSON → `python regmap.py doc`", ""]
    if m.get("purpose"):
        L += [m["purpose"], ""]
    L += ["## 통신 설정", "", "| 항목 | 값 |", "|---|---|"]
    for k, v in m.get("transport", {}).items():
        L.append(f"| {k} | {v} |")
    bs = m.get("block_size")
    L += ["", "## 주소 규칙", "",
          f"- Modbus 주소 n (0부터) = PLC `{plc_dev(m, 0) or '(plc_base 미지정)'}` + n. Modbus 도구의 4xxxx(1부터) 표기와 1 차이가 난다.",
          f"- 기기(국번) k 의 블록 = {bs} 워드, 시작 = (k − 1) × {bs}. 표에 없는 워드는 예약(0)." if bs else "- 기기별 시작 주소는 표 참고.",
          "- `INT16` 2의 보수, `UINT16` 0~65535, **공학값 = 레지스터 × 배율**. 비트는 워드 안의 비트 번호(16진).",
          "- fieldmon 은 기기마다 FC03 으로 블록을 읽고, 포인트 byte_index = r × 2, 바이트 순서 ABCD 로 해석한다.", ""]
    L += ["## 레지스터 표", ""]
    for d in m["devices"]:
        pts = points_of(m, d)
        size = bs or max(int(p["r"]) for p in pts) + 1
        L += [f"### 국번 {d['slave']} · {d['name']}", "",
              f"Modbus {d['start']}~{d['start'] + size - 1}" + (f" · {plc_dev(m, d['start'])}~{plc_dev(m, d['start'] + size - 1)}" if m.get('plc_base') else "")
              + (f" — {d['desc']}" if d.get("desc") else ""), "",
              "| Modbus | PLC | 이름 | 형식 | 배율·단위 | 원천 키 | 비고 |", "|---:|---|---|---|---|---|---|"]
        for p in pts:
            a = int(d["start"]) + int(p["r"])
            bit = p.get("bit")
            typ = "BIT" if bit is not None else ("INT16" if p.get("type") == "i16" else "UINT16")
            sc = "" if bit is not None else (f"×{p['scale']} {p.get('unit', '')}".strip() if p.get("scale", 1) != 1 else p.get("unit", ""))
            L.append(f"| {a}{'.' + format(bit, 'X') if bit is not None else ''} | {plc_dev(m, a, bit)} | {p['name']} | {typ} | {sc} | "
                     f"`{p.get('src', '')}` | {p.get('note', '')} |")
        L.append("")
    cmd = m.get("command")
    if cmd:
        L += ["## 명령 레지스터", "",
              f"Modbus **{cmd['addr']}** ({cmd.get('plc') or plc_dev(m, int(cmd['addr']))}) · FC06 · 국번 {cmd.get('slave', '-')}. "
              "PLC 는 매 스캔 값이 0 이 아니면 처리하고 0 으로 되돌린다.", "", "| 코드 | 동작 |", "|---:|---|"]
        L += [f"| {c} | {n} |" for c, n in cmd.get("codes", {}).items()]
        L.append("")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(L), encoding="utf-8")
    print(f"작성: {out}")
    return 0


# ───────────────────────── dataset ─────────────────────────


def cmd_dataset(m: dict, ds_id: str, name: str, out: str, desc: str) -> int:
    devs, pts, waves = [], [], []
    for d in m["devices"]:
        fd = fm_device(d)
        x, y = (d.get("pos") or [0.0, 0.0])[:2]
        devs.append(f"    dev({fd['slave_address']}, {fd['name']!r}, {fd['description']!r}, {float(x)}, {float(y)}, 0.0, 'box', "
                    f"mb_function=3, mb_start={fd['mb_start']}),")
        for p in points_of(m, d):
            fp = fm_point(p)
            pts.append(f"    pt({fd['slave_address']}, {fp['name']!r}, {fp['byte_index']}, {fp['data_type']!r}, {fp['scale']}, {fp['unit']!r}, "
                       f"{fp['alarm_min']!r}, {fp['alarm_max']!r}, byte_order='ABCD', bit_index={fp['bit_index']!r}),")
            lo, hi = p.get("min"), p.get("max")
            base = (lo + hi) / 2 if lo is not None and hi is not None else 0.0
            waves.append(f"    wave({fd['slave_address']}, {fp['name']!r}, {base}, 0.0, 60.0, 0.0, 0.0, -1e9, 1e9),")
    code = f'''"""{ds_id} — {name} (레지스터 맵에서 생성 — 직접 고치지 마세요)

원본: {m.get('title', '레지스터 맵')} v{m.get('version', '?')}
다시 만들기: python tools/twin-interface/regmap.py dataset <map.json> --id {ds_id} --name "{name}" -o <이 파일>

이 데이터셋은 Modbus 폴링용이다. 적용 후 Settings → 통신 설정을 Modbus TCP (PLC 또는 트윈 서버 주소)로 바꾼다.
(내장 시뮬레이터용 파형은 검증기 요구로 넣은 고정값이다)
"""

from __future__ import annotations

from .base import build_dataset, dev, pt, wave

_DEVICES = [
{chr(10).join(devs)}
]

_POINTS = [
{chr(10).join(pts)}
]

_WAVES = [
{chr(10).join(waves)}
]

RAW = {{
    "id": {ds_id!r},
    "name": {name!r},
    "description": {desc!r},
    "devices": _DEVICES,
    "points": _POINTS,
    "relations": [],
    "waves": _WAVES,
    "spikes": [],
    "tags": [],
}}

DATASET = build_dataset(RAW)
'''
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(code, encoding="utf-8")
    print(f"작성: {out} — 기기 {len(devs)} · 포인트 {len(pts)}")
    print(f"등록: backend/app/datasets/__init__.py 에  from .{Path(out).stem} import DATASET as {Path(out).stem.upper()}  와 DATASETS 튜플 항목 추가")
    return 0


# ───────────────────────── REST · Modbus · WebSocket ─────────────────────────


def http(url: str, method: str = "GET", body: Any = None) -> Any:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {url} → {e.code} {e.read().decode('utf-8', 'replace')[:300]}")


def modbus_read(host: str, port: int, unit: int, addr: int, count: int) -> list[int]:
    out: list[int] = []
    with socket.create_connection((host, port), timeout=3) as s:
        tid = 1
        while count > 0:
            n = min(125, count)
            s.sendall(struct.pack(">HHHBBHH", tid, 0, 6, unit, 3, addr, n))
            hdr = recv_exact(s, 7)
            _, _, length, _ = struct.unpack(">HHHB", hdr)
            pdu = recv_exact(s, length - 1)
            if pdu[0] & 0x80:
                raise SystemExit(f"Modbus 예외 {pdu[1]} (주소 {addr}, {n}개)")
            out += list(struct.unpack(f">{pdu[1] // 2}H", pdu[2:2 + pdu[1]]))
            addr, count, tid = addr + n, count - n, tid + 1
    return out


def recv_exact(s: socket.socket, n: int) -> bytes:
    b = b""
    while len(b) < n:
        chunk = s.recv(n - len(b))
        if not chunk:
            raise ConnectionError("연결이 끊겼습니다")
        b += chunk
    return b


def ws_snapshot(base_url: str) -> dict:
    """fieldmon /ws/telemetry 에서 스냅샷 1건 (연결 즉시 1건을 보낸다)"""
    m = re.match(r"https?://([^/:]+)(?::(\d+))?", base_url)
    host, port = m.group(1), int(m.group(2) or 80)
    key = base64.b64encode(os.urandom(16)).decode()
    with socket.create_connection((host, port), timeout=5) as s:
        s.sendall((f"GET /ws/telemetry HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += s.recv(4096)
        head, buf = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise SystemExit(f"WebSocket 연결 실패: {head.splitlines()[0].decode()}")
        payload = b""
        while True:
            while len(buf) < 2:
                buf += s.recv(65536)
            b0, b1 = buf[0], buf[1]
            n, i = b1 & 0x7F, 2
            if n == 126:
                while len(buf) < 4:
                    buf += s.recv(65536)
                n, i = struct.unpack(">H", buf[2:4])[0], 4
            elif n == 127:
                while len(buf) < 10:
                    buf += s.recv(65536)
                n, i = struct.unpack(">Q", buf[2:10])[0], 10
            while len(buf) < i + n:
                buf += s.recv(65536)
            payload += buf[i:i + n]
            buf = buf[i + n:]
            if b0 & 0x80:  # FIN
                if (b0 & 0x0F) in (1, 0):
                    msg = json.loads(payload.decode("utf-8"))
                    if msg.get("type") == "snapshot":
                        return msg
                payload = b""


# ───────────────────────── apply ─────────────────────────


def cmd_apply(m: dict, url: str, modbus: str | None, poll_ms: int, replace: bool) -> int:
    api = url.rstrip("/") + "/api"
    existing = {d["slave_address"]: d for d in http(f"{api}/devices")["devices"]}
    clash = [s for s in (int(d["slave"]) for d in m["devices"]) if s in existing]
    if clash and not replace:
        raise SystemExit(f"이미 있는 국번 {clash} — 빈 데이터셋(blank)에 적용하거나 --replace (해당 기기 삭제 후 다시 등록)")
    for s in clash:
        http(f"{api}/devices/{existing[s]['id']}", "DELETE")
    n_pts = 0
    for d in m["devices"]:
        fd = fm_device(d)
        fd.update({"pos_x": float((d.get("pos") or [0, 0])[0]), "pos_y": float((d.get("pos") or [0, 0])[1]), "pos_z": 0.0, "mesh_id": "box"})
        dev_id = http(f"{api}/devices", "POST", fd)["id"]
        for p in points_of(m, d):
            http(f"{api}/datapoints", "POST", {"device_id": dev_id, **fm_point(p)})
            n_pts += 1
    print(f"등록: 기기 {len(m['devices'])} · 포인트 {n_pts}")
    if modbus:
        host, _, port = modbus.partition(":")
        cfg = {"protocol": "modbus_tcp", "tcp_host": host, "tcp_port": int(port or 502), "poll_interval_ms": poll_ms, "simulator": 0}
        http(f"{api}/serial/config", "PUT", cfg)
        print(f"통신 설정: Modbus TCP {host}:{port or 502}, {poll_ms}ms 폴링, 내장 시뮬레이터 끔")
    return 0


# ───────────────────────── verify ─────────────────────────


def cmd_verify(m: dict, url: str, modbus: str | None, unit: int | None, rounds: int) -> int:
    api = url.rstrip("/") + "/api"
    fails: list[str] = []
    devs = {d["slave_address"]: d for d in http(f"{api}/devices")["devices"]}
    pts_by_dev: dict[int, dict[str, dict]] = {}
    for p in http(f"{api}/datapoints")["data_points"]:
        pts_by_dev.setdefault(p["device_id"], {})[p["name"]] = p
    # 1) 구성 대조
    n = 0
    for d in m["devices"]:
        s = int(d["slave"])
        fd = devs.get(s)
        if not fd:
            fails.append(f"국번 {s} {d['name']}: fieldmon 에 기기 없음")
            continue
        if fd.get("mb_start") != int(d["start"]) or fd.get("mb_function") not in (3, None):
            fails.append(f"국번 {s}: fieldmon mb_start {fd.get('mb_start')} fc {fd.get('mb_function')} ≠ 맵 start {d['start']} fc 3")
        have = pts_by_dev.get(fd["id"], {})
        for p in points_of(m, d):
            n += 1
            want = fm_point(p)
            got = have.get(p["name"])
            if not got:
                fails.append(f"국번 {s} '{p['name']}': fieldmon 에 포인트 없음")
                continue
            for k in ("byte_index", "data_type", "bit_index", "byte_order"):
                g, w = got.get(k), want[k]
                if k in ("data_type", "byte_order"):
                    g, w = str(g).upper(), str(w).upper()
                if g != w:
                    fails.append(f"국번 {s} '{p['name']}': {k} fieldmon {got.get(k)!r} ≠ 맵 {want[k]!r}")
            if abs(float(got.get("scale", 1)) - want["scale"]) > 1e-9:
                fails.append(f"국번 {s} '{p['name']}': scale fieldmon {got.get('scale')} ≠ 맵 {want['scale']}")
        extra = set(have) - {p["name"] for p in points_of(m, d)}
        if extra:
            fails.append(f"국번 {s}: 맵에 없는 fieldmon 포인트 {sorted(extra)[:5]}")
    print(f"[구성] 기기 {len(m['devices'])} · 포인트 {n} — {'일치' if not fails else f'불일치 {len(fails)}건'}")
    for f in fails[:40]:
        print("  ", f)

    # 2) 실제 값 대조 — PLC(또는 트윈 서버)를 직접 읽어 맵으로 해석한 값 vs fieldmon 이 해석해 보여 주는 값
    if modbus:
        host, _, port = modbus.partition(":")
        port_i = int(port or 502)
        ok: dict[tuple[int, str], bool] = {}
        zero: dict[tuple[int, str], bool] = {}
        for _ in range(rounds):
            regs: dict[int, list[int]] = {}
            for d in m["devices"]:
                size = int(m.get("block_size") or (max(int(p["r"]) for p in points_of(m, d)) + 1))
                regs[int(d["slave"])] = modbus_read(host, port_i, unit if unit is not None else int(d["slave"]), int(d["start"]), size)
            snap = ws_snapshot(url)
            live = {dv["slave_address"]: {v["name"]: v["value"] for v in dv["values"]} for dv in snap["devices"]}
            for d in m["devices"]:
                s = int(d["slave"])
                for p in points_of(m, d):
                    k = (s, p["name"])
                    want = decode(regs[s][int(p["r"])], p)
                    got = live.get(s, {}).get(p["name"])
                    tol = max(abs(float(p.get("scale", 1.0))) * 1.01, abs(want) * 0.02)
                    hit = got is not None and abs(got - want) <= tol
                    ok[k] = ok.get(k, False) or hit
                    zero[k] = zero.get(k, True) and want == 0 and (got in (0, None))
            time.sleep(0.4)
        bad = [k for k, v in ok.items() if not v]
        zeros = [k for k, v in zero.items() if v]
        print(f"[값] {rounds}회 대조 — 일치 {len(ok) - len(bad)}/{len(ok)} · 계속 0 이라 판단 보류 {len(zeros)}")
        for s, name in bad[:30]:
            print(f"   불일치 국번 {s} '{name}'")
        if bad:
            print("   흔한 원인: 바이트 순서(ABCD/CDAB), 주소 1 차이(4xxxx 표기), 부호(i16), 배율, 비트 번호, 블록 시작 주소")
        fails += [f"값 불일치 {k}" for k in bad]
    print("통과" if not fails else f"실패 {len(fails)}건")
    return 1 if fails else 0


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    ap = argparse.ArgumentParser(description="레지스터 맵 ↔ fieldmon 인터페이스 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("check", "doc", "dataset", "apply", "verify"):
        p = sub.add_parser(c)
        p.add_argument("map")
        if c == "doc":
            p.add_argument("-o", "--out", default="REGMAP.md")
        if c == "dataset":
            p.add_argument("--id", required=True)
            p.add_argument("--name", required=True)
            p.add_argument("--desc", default="레지스터 맵에서 생성한 Modbus 데이터셋")
            p.add_argument("-o", "--out", required=True)
        if c in ("apply", "verify"):
            p.add_argument("--url", default="http://localhost:8710", help="fieldmon 주소 (백엔드 또는 nginx)")
            p.add_argument("--modbus", help="host:port — apply: 폴링 대상으로 설정 / verify: 직접 읽어 값 대조")
        if c == "apply":
            p.add_argument("--poll-ms", type=int, default=300)
            p.add_argument("--replace", action="store_true")
        if c == "verify":
            p.add_argument("--unit", type=int, help="Modbus Unit ID (기본: 국번)")
            p.add_argument("--rounds", type=int, default=3)
    a = ap.parse_args()
    if getattr(a, "url", None):
        # Windows 는 localhost → ::1(IPv6) 연결 거부를 확인하는 데 약 2초씩 걸린다 → IPv4 로 직접
        a.url = a.url.replace("://localhost", "://127.0.0.1")
    if getattr(a, "modbus", None):
        a.modbus = re.sub(r"^localhost(?=:|$)", "127.0.0.1", a.modbus)
    m = load_map(a.map)
    if a.cmd == "check":
        return cmd_check(m)
    if a.cmd == "doc":
        return cmd_doc(m, a.out)
    if a.cmd == "dataset":
        return cmd_dataset(m, a.id, a.name, a.out, a.desc)
    if a.cmd == "apply":
        return cmd_apply(m, a.url, a.modbus, a.poll_ms, a.replace)
    return cmd_verify(m, a.url, a.modbus, a.unit, a.rounds)


if __name__ == "__main__":
    sys.exit(main())
