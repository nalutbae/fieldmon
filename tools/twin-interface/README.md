# tools/twin-interface — fieldmon 통신 인터페이스 맞추기

설명서 **23장**의 도구입니다. 레지스터 맵 JSON 하나에서 fieldmon 데이터셋·PLC 주소표를 만들고, 실제 PLC(또는 트윈 서버)와 fieldmon 이 같은 해석을 하는지 검사합니다.
Python 표준 라이브러리만 씁니다 (Modbus TCP·WebSocket 클라이언트 내장).

```bash
python regmap.py check   map.json                                     # 맵 점검: 국번·블록 겹침·비트 충돌·명령 주소
python regmap.py doc     map.json -o docs/REGMAP.md                   # PLC 담당자용 주소표
python regmap.py dataset map.json --id my-line --name "우리 라인" -o backend/app/datasets/my_line.py
python regmap.py apply   map.json --url http://localhost:8710 --modbus 192.168.0.10:502   # 실행 중 fieldmon 에 등록 + 통신 설정
python regmap.py verify  map.json --url http://localhost:8710 --modbus 192.168.0.10:502   # 구성 대조 + 실제 값 대조
```

- `regmap.example.json` — 형식 예 (기기 5 · 포인트 26, 템플릿·명령 레지스터 포함).
- `apply` 는 **빈 데이터셋**(blank)에 쓰는 것이 원칙입니다. 같은 국번이 있으면 멈추고, `--replace` 를 주면 그 기기를 지우고 다시 등록합니다.
- `verify` 의 값 대조는 PLC 를 직접 읽어 맵대로 해석한 값과 fieldmon 이 보여 주는 값(WebSocket 스냅샷)을 3번 비교합니다.
  한 번이라도 맞으면 일치로 봅니다 (값이 계속 변하는 포인트 때문). 계속 0 인 포인트는 판단을 보류합니다.

검증 실적 (LINK 분류기 맵, 기기 16 · 포인트 178): 빈 fieldmon 에 `apply` 2.5초 → 16/16 온라인 → `verify` 구성 일치 · 값 178/178.
일부러 틀린 맵(시작 주소 1 차이, 배율 누락)으로 `verify` 하면 구성 2건과 값 8건을 정확히 잡습니다.
