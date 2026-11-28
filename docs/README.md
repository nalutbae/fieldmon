# docs — FieldMon 사용설명서

FieldMon 사용자(설치·운영 담당 엔지니어, 운전원)를 위한 설명서입니다.

- **사이트** — 이 폴더의 `index.html` 을 브라우저로 열면 됩니다. 외부 CDN·서버가 필요 없어 인터넷이 막힌 현장 PC 에서도 동작합니다.
- **PDF** — [`download/FieldMon_UserManual_KO_v1.0.pdf`](download/FieldMon_UserManual_KO_v1.0.pdf) (배포·인쇄용, A4)

## 폴더 구조

```
docs/
├── content/            원고 (Markdown) — 고칠 곳은 여기
├── assets/
│   ├── css/            site.css (사이트) · print.css (PDF)
│   ├── js/             site.js (검색·테마·그림 확대) · search-index.js (빌드 생성)
│   ├── img/            스크린샷 (tools/capture.py 가 생성) · favicon.svg
│   └── diagrams/       본문에 넣는 SVG 다이어그램
├── tools/capture.py    스크린샷 자동 캡처
├── build.py            원고 → 사이트(*.html) + PDF
├── *.html              빌드 결과 (커밋한다 — GitHub Pages 로 바로 배포 가능)
└── download/           빌드된 PDF
```

## 고치고 다시 만들기

```bash
python -m venv docs/.venv
docs/.venv/bin/pip install -r docs/requirements.txt      # Windows: docs\.venv\Scripts\pip

docs/.venv/bin/python docs/build.py          # 사이트만
docs/.venv/bin/python docs/build.py --pdf    # 사이트 + PDF (설치된 Edge 사용, --browser chrome 가능)
```

원고 작성 규칙은 `build.py` 맨 위 설명에 있습니다 (front matter, 장 간 링크, 그림 설명, 알림 상자, SVG 삽입).

## 스크린샷 다시 찍기

UI 가 바뀌면 시연용 서버를 띄우고 캡처 스크립트를 돌립니다. **`--reset-demo` 는 DB 를 factory 데이터셋으로 초기화** 하므로
운영 DB 가 아닌 빈 데이터 디렉터리로 띄운 서버에서만 실행하세요.

```bash
# 1) 시연용 백엔드 (빈 데이터 디렉터리)
cd backend && FIELDMON_DATA_DIR=/tmp/fieldmon-docs .venv/bin/uvicorn app.main:app --port 8710
# 2) 화면 개발 서버
cd frontend && npm run dev
# 3) 캡처 (--modbus: 가상 Modbus TCP 슬레이브로 Modbus 화면까지)
docs/.venv/bin/python docs/tools/capture.py --reset-demo --modbus
# 4) 다시 빌드
docs/.venv/bin/python docs/build.py --pdf
```

## 배포

- **GitHub Pages** — 저장소 Settings → Pages → *Deploy from a branch* → `main` / `/docs`. (`.nojekyll` 포함)
- **사내 웹 서버** — `docs/` 폴더를 그대로 정적 파일로 올립니다 (`content/`, `tools/`, `build.py` 는 빼도 됩니다).
- **오프라인 배포** — `docs/` 폴더를 압축해 전달하거나 PDF 만 전달합니다.
