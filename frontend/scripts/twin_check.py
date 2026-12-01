"""트윈 모듈 자동 점검 — 사람과 AI 에이전트가 같은 기준으로 확인한다 (설명서 24·25장).

    python frontend/scripts/twin_check.py <twin-id> [--url http://localhost:5173] [--offline] [--switch 10] [--out twin-check]

점검 항목
  1. ?twin=<id> 로 열어 마운트 완료(data-phase=ready)까지 기다린다
  2. 머리의 "점검" 칩(설정 문제)이 없는가
  3. 캔버스 1개 · 라벨 수 · 머리 칩 내용
  4. 보기 전환(기기 배치 뷰 ↔ 트윈)을 N 번 반복해도 오류·WebGL 경고가 없는가
  5. (--offline) 시뮬레이터를 끄면 라벨이 "오프라인" 으로 바뀌는가 — 끝나면 다시 켠다
  스크린샷: <out>/<id>-ready.png · <id>-offline.png, 콘솔 로그: <out>/<id>-console.txt

필요: pip install playwright (docs/requirements.txt 에 포함). 설치된 Chrome/Edge 를 쓴다 (--browser).
헤드리스 캡처는 GPU 없이 그려서 느리다 — 기능 확인용이지 성능 측정용이 아니다.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

IGNORE = ("GPU stall", "GL Driver Message", "PCFSoftShadowMap", "Blit feedback loop")


def set_simulator(base: str, enabled: bool) -> None:
    req = urllib.request.Request(f"{base}/api/serial/simulator", data=json.dumps({"enabled": enabled}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req, timeout=10).read()


def main() -> int:
    ap = argparse.ArgumentParser(description="FieldMon 트윈 모듈 자동 점검")
    ap.add_argument("twin", help="registry.ts 의 트윈 id")
    ap.add_argument("--url", default="http://localhost:5173", help="fieldmon 화면 주소")
    ap.add_argument("--browser", default="chrome", help="chrome | msedge | chromium")
    ap.add_argument("--switch", type=int, default=5, help="보기 전환 반복 횟수")
    ap.add_argument("--offline", action="store_true", help="시뮬레이터를 껐다 켜며 오프라인 처리 확인 (시뮬레이터 모드 전용)")
    ap.add_argument("--out", default="twin-check", help="결과 폴더")
    args = ap.parse_args()

    base = args.url.rstrip("/")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(f"{'OK  ' if ok else 'FAIL'} {name}{' — ' + detail if detail else ''}")

    with sync_playwright() as pw:
        launch = {"headless": True, "args": ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]}
        browser = pw.chromium.launch(**launch) if args.browser == "chromium" else pw.chromium.launch(channel=args.browser, **launch)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: logs.append(f"[{m.type}] {m.text}") if m.type in ("error", "warning") and not any(s in m.text for s in IGNORE) else None)
        page.on("pageerror", lambda e: logs.append(f"[pageerror] {e}"))

        page.goto(f"{base}/?twin={args.twin}", wait_until="load")
        page.wait_for_timeout(1500)
        page.get_by_role("button", name="Digital Twin").first.click()
        ready = f"[data-testid=twin-host][data-twin={args.twin}][data-phase=ready]"
        try:
            page.wait_for_selector(ready, timeout=120_000)
            check("마운트", True)
        except Exception:
            phase = page.get_attribute("[data-testid=twin-host]", "data-phase") if page.locator("[data-testid=twin-host]").count() else "없음"
            check("마운트", False, f"data-phase={phase}")
            (out / f"{args.twin}-console.txt").write_text("\n".join(logs), encoding="utf-8")
            page.screenshot(path=str(out / f"{args.twin}-error.png"))
            browser.close()
            return 1
        page.wait_for_timeout(5000)  # 첫 스냅샷·모델 반영

        issues = page.locator("[data-testid=twin-issues] span").first
        check("점검 칩 없음", page.locator("[data-testid=twin-issues]").count() == 0,
              issues.get_attribute("title") if page.locator("[data-testid=twin-issues]").count() else "")
        canvases = page.locator("[data-testid=twin-module-host] canvas").count()
        check("캔버스 1개", canvases == 1, f"{canvases}개")
        chips = page.eval_on_selector_all("[data-testid=twin-host] header span.rounded", "els => els.map(e => e.textContent).join(' | ')")
        labels = page.locator(".fm-twin-label").count()
        print(f"     머리 칩: {chips}")
        print(f"     라벨: {labels}개")
        page.screenshot(path=str(out / f"{args.twin}-ready.png"))

        before = len(logs)
        for _ in range(args.switch):
            page.click("[data-testid=twin-view-generic]")
            page.wait_for_timeout(700)
            page.click(f"[data-testid=twin-view-{args.twin}]")
            page.wait_for_selector(ready, timeout=120_000)
            page.wait_for_timeout(700)
        new = [l for l in logs[before:] if "error" in l or "WebGL" in l or "context" in l.lower()]
        check(f"보기 전환 {args.switch}회", not new, "; ".join(new[:3]))
        check("전환 후 캔버스 1개", page.locator("[data-testid=twin-module-host] canvas").count() == 1)

        if args.offline:
            set_simulator(base, False)
            try:
                page.wait_for_timeout(12_000)
                off = page.eval_on_selector_all(".fm-twin-label", "els => els.filter(e => e.textContent.includes('오프라인')).length")
                stale_chip = page.locator("[data-testid=twin-host] header", has_text="온라인0/").count() > 0
                check("오프라인 처리", stale_chip, f"오프라인 라벨 {off}/{labels} (라벨에 상태를 쓰지 않는 트윈은 0 이어도 정상)")
                page.screenshot(path=str(out / f"{args.twin}-offline.png"))
            finally:
                set_simulator(base, True)

        errors = [l for l in logs if l.startswith("[error]") or l.startswith("[pageerror]") or f"[twin:{args.twin}]" in l]
        check("콘솔 오류·트윈 경고 없음", not errors, "; ".join(errors[:3]))
        (out / f"{args.twin}-console.txt").write_text("\n".join(logs), encoding="utf-8")
        browser.close()

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} 통과 · 결과: {out.resolve()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
