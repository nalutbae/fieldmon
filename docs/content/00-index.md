---
title: FieldMon 사용설명서
nav: 홈
group: 
description: FieldMon 산업용 필드버스 모니터링 프레임워크 사용설명서 — 설치부터 화면별 사용법, 현장 장비 연결, 운영까지
---

# FieldMon 사용설명서

<p class="lead">FieldMon 은 RS-485 · Modbus RTU · Modbus TCP 로 연결된 현장 설비의 값을 한 화면에 모아 보여 주고,
태그 · 알람 · 3D 디지털 트윈으로 운영하도록 돕는 웹 기반 모니터링 프레임워크입니다.
이 설명서는 FieldMon 을 설치하고 현장 장비를 연결해 운영하는 엔지니어와 운전원을 위해 쓰였습니다.</p>

![FieldMon 라이브 모니터 화면](assets/img/monitor.png)
*라이브 모니터 — 기기별 실측값과 경보, 수신 프레임을 실시간으로 보여 줍니다.*

## 어디서부터 읽을까요?

<div class="cards">
<a class="card" href="01-overview.md"><strong>처음이라면</strong><span>FieldMon 이 무엇을 하는지, 화면이 어떻게 구성되는지 먼저 살펴보세요.</span></a>
<a class="card" href="02-install.md"><strong>설치하기</strong><span>Docker 한 줄로 실행하거나, PC 에 직접 설치합니다.</span></a>
<a class="card" href="03-quickstart.md"><strong>10분 따라하기</strong><span>시뮬레이터로 기기 추가부터 알람 규칙까지 한 바퀴 돌아봅니다.</span></a>
<a class="card" href="11-field-connection.md"><strong>현장 장비 연결</strong><span>Modbus 주소를 포인트로 옮기는 법과 바이트 순서 찾는 법.</span></a>
<a class="card" href="13-troubleshooting.md"><strong>문제가 생겼다면</strong><span>증상별로 원인과 해결 방법을 정리했습니다.</span></a>
<a class="card" href="15-twin-dev.md"><strong>디지털 트윈 만들기</strong><span>개발자용 — 실제 CAD·파츠리스트로 PLC 와 같이 움직이는 설비 트윈을 만들고 FieldMon 과 통신을 맞춥니다.</span></a>
<a class="card" href="download/FieldMon_UserManual_KO_v1.0.pdf"><strong>PDF 로 받기</strong><span>인쇄하거나 현장에 배포할 수 있는 PDF 판입니다.</span></a>
</div>

## 설명서 구성

| 부분 | 내용 |
|---|---|
| **시작하기** | [소개](01-overview.md) · [설치와 실행](02-install.md) · [빠른 시작](03-quickstart.md) |
| **화면별 사용법** | [라이브 모니터](04-monitor.md) · [기기·데이터 매퍼](05-devices.md) · [관계 빌더](06-relations.md) · [태그](07-tags.md) · [알람 액션](08-alarms.md) · [3D 디지털 트윈](09-twin.md) · [통신 설정·DB 관리](10-settings.md) |
| **현장 적용** | [현장 장비 연결](11-field-connection.md) · [운영과 유지보수](12-operations.md) |
| **참고** | [문제 해결](13-troubleshooting.md) · [부록](14-appendix.md) |
| **디지털 트윈 제작 (개발자)** | [개요](15-twin-dev.md) · [Quick Start](16-twin-quickstart.md) · [설비 트윈 제작 과정](17-twin-process.md) · [모듈 규격](18-twin-contract.md) · [바인딩·애니메이션](19-twin-binding.md) · [CAD·파츠리스트 모델](20-twin-cad.md) · [설비 동작 모델](21-twin-sim.md) · [트윈 서버](22-twin-server.md) · [통신 인터페이스](23-twin-interface.md) · [배포·실설비 전환](24-twin-deploy.md) · [AI 에이전트 가이드](25-twin-ai-agent.md) |

## 표기 규칙

- 화면의 버튼·메뉴 이름은 **굵게** 씁니다. 예: **기기 추가**, **설정 저장**
- 입력하거나 화면에 나타나는 값은 `고정폭 글꼴`로 씁니다. 예: `ABCD`, `/dev/ttyUSB0`
- 키보드 키는 <kbd>Esc</kbd> 처럼 표시합니다.
- 주의가 필요한 내용은 아래와 같은 상자로 강조합니다.

!!! note "참고"
    알아 두면 좋은 내용입니다.

!!! warning "주의"
    잘못 다루면 데이터가 지워지거나 설비 운전에 영향을 줄 수 있는 내용입니다.

!!! tip "이 사이트 사용법"
    오른쪽 위 검색창(단축키 <kbd>/</kbd>)으로 설명서 전체를 검색할 수 있습니다.
    그림을 누르면 크게 볼 수 있고, ◐ 버튼으로 밝게/어둡게 화면을 바꿀 수 있습니다.
    인터넷이 없는 PC 에서도 `docs/index.html` 파일을 열면 그대로 동작합니다.
