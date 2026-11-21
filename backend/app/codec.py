"""데이터 타입 메타데이터 — 프레임 페이로드의 타입/길이 규칙.

leaf 모듈 (app 안의 다른 모듈을 import 하지 않는다) — engine 과 datasets 양쪽이
공유한다. import 순서 사이클을 막기 위해 여기만 분리했다.
"""

from __future__ import annotations

# 데이터 타입별 자연 바이트 길이.
# 포인트 정의 검증(API 400 처리)과 디코딩 가드 양쪽에서 함께 사용한다.
DATA_TYPE_BYTES = {
    "INT8": 1, "UINT8": 1, "BIT": 1,
    "INT16": 2, "UINT16": 2,
    "INT32": 4, "UINT32": 4, "FLOAT32": 4,
}


def type_byte_length(data_type: str) -> int:
    """지원 데이터 타입의 자연 바이트 길이. 미지원 타입은 ValueError."""
    try:
        return DATA_TYPE_BYTES[data_type.upper()]
    except KeyError:
        raise ValueError(f"unknown type {data_type}")
