"""Robust statistics. Crypto market data is heavy-tailed, so we use median/MAD
instead of mean/stddev: a handful of extreme tokens must not mask each other."""

from __future__ import annotations

import math
from statistics import median


def mad(values: list[float]) -> float:
    if not values:
        return 0.0
    m = median(values)
    return median([abs(v - m) for v in values])


def robust_z(values: list[float | None]) -> list[float | None]:
    """Modified z-score (Iglewicz & Hoaglin): 0.6745 * (x - median) / MAD. |z| > 3.5 = outlier."""
    clean = [v for v in values if v is not None and math.isfinite(v)]
    if len(clean) < 5:
        return [None for _ in values]
    m = median(clean)
    d = mad(clean)
    if d == 0:
        # fall back to mean absolute deviation to avoid division by zero on flat data
        d = sum(abs(v - m) for v in clean) / len(clean) or 1.0
        scale = 0.7979  # sqrt(2/pi)
    else:
        scale = 0.6745
    return [None if v is None or not math.isfinite(v) else scale * (v - m) / d for v in values]


def safe_log10(x: float | None) -> float | None:
    if x is None or x <= 0:
        return None
    return math.log10(x)


def percentile(values: list[float], q: float) -> float | None:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    k = (len(vals) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return vals[int(k)]
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)
