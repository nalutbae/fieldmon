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


# ------------------------------------------------------------------
# 바이트 순서 (byte order / endianness)
# ------------------------------------------------------------------
# 32비트 값의 바이트를 최상위부터 A B C D 라 할 때, 와이어(페이로드)에 실리는 순서.
#
#   ABCD  빅 엔디언 — Modbus 표준 (상위 워드 먼저, 워드 안도 상위 바이트 먼저)
#   CDAB  워드 스왑 — 하위 워드 먼저, 워드 안은 빅 엔디언 (많은 PLC 의 FLOAT/INT32)
#   BADC  바이트 스왑 — 상위 워드 먼저, 워드 안은 리틀 엔디언
#   DCBA  리틀 엔디언 — FieldMon 자체 프레임의 기본값 (기존 데이터 호환)
#
# 16비트 값은 워드 안의 바이트 순서만 의미가 있다: ABCD·CDAB → 빅, DCBA·BADC → 리틀.
# 8비트 값에는 영향이 없다.

BYTE_ORDERS = ("ABCD", "CDAB", "BADC", "DCBA")
DEFAULT_BYTE_ORDER = "DCBA"

#: 사람이 쓰기 쉬운 별칭
_BYTE_ORDER_ALIASES = {
    "BIG": "ABCD", "BE": "ABCD", "LITTLE": "DCBA", "LE": "DCBA",
    "WORDSWAP": "CDAB", "WORD_SWAP": "CDAB", "BYTESWAP": "BADC", "BYTE_SWAP": "BADC",
}

# 와이어 순서 → 빅 엔디언 순서로 바꾸는 인덱스 순열.
# 네 순열 모두 자기 자신이 역함수(involution)라서 인코딩에도 그대로 쓴다.
_PERM = {
    4: {"ABCD": (0, 1, 2, 3), "CDAB": (2, 3, 0, 1), "BADC": (1, 0, 3, 2), "DCBA": (3, 2, 1, 0)},
    2: {"ABCD": (0, 1), "CDAB": (0, 1), "BADC": (1, 0), "DCBA": (1, 0)},
}


def normalize_byte_order(order: str | None) -> str:
    """바이트 순서 문자열 정규화. None/빈 값은 기본값(DCBA). 미지원 값은 ValueError."""
    if order is None or not str(order).strip():
        return DEFAULT_BYTE_ORDER
    key = str(order).strip().upper()
    key = _BYTE_ORDER_ALIASES.get(key, key)
    if key not in BYTE_ORDERS:
        raise ValueError(f"unknown byte order {order}")
    return key


def reorder(raw: bytes, order: str) -> bytes:
    """와이어 순서 ↔ 빅 엔디언 순서 변환 (양방향 동일)."""
    perm = _PERM.get(len(raw), {}).get(order)
    if perm is None:
        return bytes(raw)
    return bytes(raw[i] for i in perm)


#: 비트 추출(bit_index)을 허용하는 정수 타입
BIT_CAPABLE_TYPES = ("BIT", "INT8", "UINT8", "INT16", "UINT16", "INT32", "UINT32")


def max_bit_index(data_type: str) -> int | None:
    """data_type 에서 지정할 수 있는 최대 bit_index. 비트 추출이 안 되는 타입은 None."""
    dt = data_type.upper()
    if dt not in BIT_CAPABLE_TYPES:
        return None
    return DATA_TYPE_BYTES[dt] * 8 - 1
