"""blank — 완전 초기화(빈 운영) 데이터셋.

기기·포인트·관계가 모두 0건이다. 실제 운영 시작 상태를 재현할 때 사용한다.
시뮬레이터는 송신할 포인트가 없으므로 아무 패킷도 방송하지 않는다.
"""

from __future__ import annotations

from .base import build_dataset

#: 원본 정의 (JSON friendly) — 그대로 JSON 덤프/로드 가능
RAW = {
    "id": "blank",
    "name": "빈 데이터 (초기화)",
    "description": "완전 초기화 상태 — 기기 0대, 포인트 0개, 관계 0건",
    "devices": [],
    "points": [],
    "relations": [],
    "waves": [],
    "spikes": [],
}

DATASET = build_dataset(RAW)
