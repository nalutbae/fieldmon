"""데이터셋 패키지 — 가상 공장 DB를 프로파일로 선택할 수 있게 한다.

사용 가능한 프로파일
--------------------
- ``factory``  : 공장 설비 (기존 시드 이관, 기본값)
- ``water``    : 수처리장 (정수 공정 라인)
- ``building`` : 스마트빌딩 (HVAC·승강기·조명 설비군)
- ``blank``    : 완전 초기화 (기기/포인트/관계 0건)

각 프로파일은 ``app/datasets/<id>.py`` 에 있고, ``DATASET`` 이라는 이름의
:class:`~app.datasets.base.Dataset` 인스턴스를 노출한다.
"""

from __future__ import annotations

from .base import (
    Dataset,
    DeviceSpec,
    PointSpec,
    RelationSpec,
    build_dataset,
    validate_dataset,
)
from .building import DATASET as BUILDING
from .blank import DATASET as BLANK
from .factory import DATASET as FACTORY
from .water import DATASET as WATER

#: 프로파일 id → Dataset. 순서는 API 응답 및 UI 목록 순서와 같다.
DATASETS: dict[str, Dataset] = {
    ds.id: ds
    for ds in (FACTORY, WATER, BUILDING, BLANK)
}

#: 부팅 시 기본값으로 사용할 데이터셋 id.
DEFAULT_DATASET_ID = "factory"


def get_dataset(dataset_id: str) -> Dataset | None:
    """데이터셋 id 로 Dataset 을 찾는다. 없으면 None."""
    if not dataset_id:
        return None
    return DATASETS.get(str(dataset_id).strip().lower())


def list_datasets() -> list[Dataset]:
    """등록된 모든 데이터셋 (고정 순서)."""
    return list(DATASETS.values())


__all__ = [
    "DATASETS",
    "DEFAULT_DATASET_ID",
    "Dataset",
    "DeviceSpec",
    "PointSpec",
    "RelationSpec",
    "build_dataset",
    "get_dataset",
    "list_datasets",
    "validate_dataset",
]
