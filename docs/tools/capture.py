"""사용설명서 스크린샷 자동 캡처.

실행 중인 FieldMon(백엔드 + 프런트)을 브라우저로 조작해 설명서에 쓰는 화면을
``docs/assets/img/`` 에 다시 찍는다. UI 가 바뀌면 이 스크립트만 다시 돌리면 된다.

준비
----
1. 시연용 백엔드 (빈 데이터 디렉터리 권장 — ``--reset-demo`` 가 DB 를 factory 로 초기화한다)

       cd backend
       FIELDMON_DATA_DIR=/tmp/fieldmon-docs uvicorn app.main:app --port 8710

2. 프런트 개발 서버:  ``cd frontend && npm run dev``  (http://localhost:5173)

3. 캡처 (docs 도구 venv — ``pip install -r docs/requirements.txt``)

       python docs/tools/capture.py --reset-demo --modbus

``--modbus`` 를 주면 가상 Modbus TCP 슬레이브(backend/scripts/modbus_slave_sim.py)를 띄워
Modbus 수신 화면까지 찍고, 끝나면 원래 설정(FieldMon 프레임 + 시뮬레이터)으로 되돌린다.

브라우저는 설치된 Edge/Chrome 을 그대로 쓴다 (``--browser msedge|chrome|chromium``).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "docs" / "assets" / "img"


# ---------------------------------------------------------------- REST 헬퍼

class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None

    def wait(self, timeout: float = 30.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                self.call("GET", "/api/health")
                return
            except Exception:
                time.sleep(0.5)
        raise SystemExit(f"백엔드 {self.base} 에 연결할 수 없습니다")


def prepare_demo(api: Api, reset: bool) -> None:
    """설명서에 보일 시연 상태를 만든다 — 알람 규칙과 액션 이력이 있도록."""
    if reset:
        api.call("POST", "/api/db/load-dataset", {"name": "factory", "confirm": True})
    api.call("PUT", "/api/serial/config", {"protocol": "fieldmon"})
    api.call("POST", "/api/serial/simulator", {"enabled": True})

    tags = {t["name"]: t for t in api.call("GET", "/api/tags")["tags"]}
    if "라인 인터락" not in tags:
        groups = api.call("GET", "/api/tag-groups")["groups"]
        group = next((g["id"] for g in groups if g["name"] == "데모 태그"), None)
        tags["라인 인터락"] = api.call("POST", "/api/tags", {
            "name": "라인 인터락", "source": "manual", "kind": "digital", "group_id": group,
            "description": "알람 규칙이 1 로 세우는 수동 태그", "color": "#f472b6"})
    rules = api.call("GET", "/api/alarm-rules")["rules"]
    rule = next((r for r in rules if r["name"] == "베어링 과열 → 라인 인터락"), None)
    if rule is None:
        rule = api.call("POST", "/api/alarm-rules", {
            "name": "베어링 과열 → 라인 인터락",
            "description": "펌프 베어링이 경보에 들어가면 라인 인터락을 건다",
            "tag_id": tags["펌프A 베어링 온도"]["id"], "trigger": "alarm",
            "action_type": "set_tag", "action_target": str(tags["라인 인터락"]["id"]),
            "action_payload": "1", "cooldown_s": 60})
        api.call("POST", f"/api/alarm-rules/{rule['id']}/test")


# ---------------------------------------------------------------- 캡처

class Shooter:
    def __init__(self, page: Page, out: Path):
        self.page = page
        self.out = out
        out.mkdir(parents=True, exist_ok=True)

    def tab(self, name: str, settle: float = 1.2) -> None:
        self.page.get_by_role("button", name=name).first.click()
        self.page.wait_for_timeout(int(settle * 1000))

    def full(self, name: str) -> None:
        self.page.screenshot(path=str(self.out / f"{name}.png"))
        print(f"  ✓ {name}.png", flush=True)

    def element(self, name: str, locator) -> None:
        locator.first.scroll_into_view_if_needed()
        self.page.wait_for_timeout(300)
        locator.first.screenshot(path=str(self.out / f"{name}.png"))
        print(f"  ✓ {name}.png", flush=True)

    def dialog(self, name: str) -> None:
        dlg = self.page.get_by_role("dialog")
        dlg.wait_for()
        self.page.wait_for_timeout(400)
        self.element(name, dlg)
        self.page.keyboard.press("Escape")
        if dlg.count():
            self.page.get_by_role("button", name="취소").first.click()
        self.page.wait_for_timeout(300)

    def section(self, text: str):
        return self.page.locator("section").filter(has_text=text)


def capture_main(s: Shooter) -> None:
    p = s.page
    # 1) 라이브 모니터
    s.tab("Live Monitor")
    s.full("monitor")
    s.element("monitor-statusbar", p.locator("div.fm-panel").filter(has_text="Telemetry Link"))
    s.element("monitor-console", s.section("Raw Hex Console"))

    # 2) 기기·데이터 매퍼
    s.tab("Devices")
    p.get_by_text("사출성형 펌프 A").first.click()
    p.wait_for_timeout(800)
    s.full("devices")
    s.element("byte-tester", s.section("바이트 테스터"))
    p.get_by_title("기기 수정").first.click()
    s.dialog("device-form")
    p.get_by_title("포인트 수정").first.click()
    s.dialog("point-form")

    # 3) 관계
    s.tab("Relations")
    s.full("relations")
    p.get_by_title("관계 수정").first.click()
    s.dialog("relation-form")

    # 4) 태그
    s.tab("Tags")
    p.get_by_text("펌프A 베어링 온도").first.click()
    p.wait_for_timeout(2000)
    s.full("tags")
    # 수동 입력 태그 — 상세 화면의 "값 설정"
    p.get_by_text("라인 인터락").first.click()
    p.wait_for_timeout(1200)
    s.element("tag-manual-value", p.locator("form").filter(has_text="값 설정"))
    p.get_by_text("펌프A 베어링 온도").first.click()
    p.wait_for_timeout(600)
    p.get_by_role("button", name="태그 추가").first.click()
    p.get_by_role("dialog").wait_for()
    p.get_by_role("button", name="파생(수식)").click()
    p.get_by_placeholder("펌프A 베어링 온도").fill("보일러-펌프 온도차")
    p.get_by_placeholder("{보일러 드럼 온도} - 25").fill("{보일러 드럼 온도} - {펌프A 베어링 온도}")
    p.get_by_placeholder("℃").fill("℃")
    s.dialog("tag-form-expression")

    # 5) 알람 액션
    s.tab("알람 액션")
    s.full("alarms")
    p.get_by_role("button", name="규칙 추가").first.click()
    s.dialog("alarm-rule-form")

    # 6) 3D 디지털 트윈
    s.tab("Digital Twin", settle=3.5)
    s.full("twin")

    # 7) 설정
    s.tab("Settings")
    s.full("settings")
    s.element("datasets", s.section("Dataset Profiles"))
    s.element("simulator-panel", s.section("Data Source"))
    # DB 패널과 시리얼 설정은 내부 스크롤이 있어 화면을 세로로 늘려 전체를 찍는다
    p.set_viewport_size({"width": 1440, "height": 1700})
    p.wait_for_timeout(800)
    s.element("db-panel", s.section("Database Management"))
    s.element("settings-serial", s.section("Communication"))
    p.set_viewport_size({"width": 1440, "height": 960})
    p.wait_for_timeout(500)
    # 저장하지 않고 Modbus TCP 를 골라 입력 항목만 보여 준다
    p.get_by_role("button", name="Modbus TCP", exact=True).click()
    p.wait_for_timeout(400)
    s.element("settings-modbus-tcp", s.section("Communication"))
    p.get_by_role("button", name="되돌리기").click()
    p.wait_for_timeout(300)


def capture_modbus(s: Shooter, api: Api, args) -> None:
    """가상 Modbus TCP 슬레이브로 실수신 중인 화면."""
    p = s.page
    backend = ROOT / "backend"
    py = Path(args.backend_python) if args.backend_python else (
        backend / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
    sim = subprocess.Popen(
        [str(py), "scripts/modbus_slave_sim.py", "--api", api.base, "--host", "127.0.0.1",
         "--port", str(args.modbus_port), "--reload", "1"],
        cwd=backend, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    dev1 = next(d for d in api.call("GET", "/api/devices")["devices"] if d["slave_address"] == 1)
    points = [x for x in api.call("GET", "/api/datapoints")["data_points"] if x["device_id"] == dev1["id"]]
    try:
        # Modbus 장비처럼: 홀딩 레지스터 40101(=100)부터, 빅 엔디언(ABCD)
        api.call("PUT", f"/api/devices/{dev1['id']}", {"mb_function": 3, "mb_start": 100})
        for x in points:
            api.call("PUT", f"/api/datapoints/{x['id']}", {"byte_order": "ABCD"})
        time.sleep(2.5)
        api.call("PUT", "/api/serial/config", {
            "protocol": "modbus_tcp", "tcp_host": "127.0.0.1", "tcp_port": args.modbus_port,
            "poll_interval_ms": 500, "response_timeout_ms": 300})
        api.call("POST", "/api/serial/simulator", {"enabled": False})
        time.sleep(5)

        p.reload()
        p.wait_for_timeout(3000)
        s.tab("Settings")
        s.element("modbus-driver-status", s.section("Communication"))
        s.tab("Devices")
        p.get_by_text("사출성형 펌프 A").first.click()
        p.get_by_title("최근 로그 다시 불러오기").first.click()
        p.wait_for_timeout(1200)
        s.element("modbus-byte-tester", s.section("바이트 테스터"))
        s.element("modbus-points", s.section("데이터 포인트"))
        p.get_by_title("기기 수정").first.click()
        s.dialog("modbus-device-form")
    finally:
        api.call("PUT", "/api/serial/config", {"protocol": "fieldmon"})
        api.call("POST", "/api/serial/simulator", {"enabled": True})
        api.call("PUT", f"/api/devices/{dev1['id']}", {"mb_start": 0})
        for x in points:
            api.call("PUT", f"/api/datapoints/{x['id']}", {"byte_order": x["byte_order"]})
        sim.terminate()


def main() -> None:
    ap = argparse.ArgumentParser(description="FieldMon 사용설명서 스크린샷 캡처")
    ap.add_argument("--url", default="http://localhost:5173", help="프런트 주소")
    ap.add_argument("--api", default="http://127.0.0.1:8710", help="백엔드 주소")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="이미지 저장 폴더")
    ap.add_argument("--browser", default="msedge", help="msedge | chrome | chromium")
    ap.add_argument("--scale", type=float, default=1.5, help="device scale factor (선명도)")
    ap.add_argument("--reset-demo", action="store_true", help="DB 를 factory 데이터셋으로 초기화 (파괴적)")
    ap.add_argument("--warmup", type=float, default=12.0, help="데이터가 쌓이길 기다리는 시간(초)")
    ap.add_argument("--modbus", action="store_true", help="가상 Modbus 슬레이브로 Modbus 화면도 캡처")
    ap.add_argument("--modbus-port", type=int, default=5020)
    ap.add_argument("--backend-python", default=None, help="modbus_slave_sim 실행에 쓸 파이썬")
    args = ap.parse_args()

    api = Api(args.api)
    api.wait()
    print("시연 데이터 준비…", flush=True)
    prepare_demo(api, args.reset_demo)
    time.sleep(args.warmup)

    with sync_playwright() as pw:
        launcher = pw.chromium
        browser = (launcher.launch(headless=True) if args.browser == "chromium"
                   else launcher.launch(channel=args.browser, headless=True))
        ctx = browser.new_context(viewport={"width": 1440, "height": 960},
                                  device_scale_factor=args.scale, color_scheme="dark", locale="ko-KR")
        page = ctx.new_page()
        page.goto(args.url)
        page.wait_for_timeout(4000)
        shooter = Shooter(page, Path(args.out))
        print("화면 캡처…", flush=True)
        capture_main(shooter)
        if args.modbus:
            print("Modbus 화면 캡처…", flush=True)
            capture_modbus(shooter, api, args)
        browser.close()
    print(f"완료 → {args.out}")


if __name__ == "__main__":
    main()
