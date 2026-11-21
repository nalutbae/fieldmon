"""시뮬레이터 파형(wave) 모델.

leaf 모듈 — engine 과 datasets 양쪽이 공유한다.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass
class Wave:
    """느리게 출렁이는 설비 파라미터 값."""
    base: float
    amp: float
    period: float
    phase: float
    noise: float
    min_v: float = 0.0
    max_v: float = 1e9

    def sample(self, t: float) -> float:
        v = self.base + self.amp * math.sin(2 * math.pi * t / self.period + self.phase)
        v += random.gauss(0, self.noise)
        return max(self.min_v, min(self.max_v, v))
