from datetime import datetime
from typing import Tuple, Dict, List

def _segment_time_in_ranges(t0: datetime, y0: float, t1: datetime, y1: float, lo: float, hi: float) -> Tuple[float,float,float]:
    dt = (t1 - t0).total_seconds()
    if dt <= 0:
        return 0.0, 0.0, 0.0

    if y0 == y1:
        if y0 < lo: return dt, 0.0, 0.0
        if y0 > hi: return 0.0, 0.0, dt
        return 0.0, dt, 0.0

    def u_at(th: float):
        return (th - y0) / (y1 - y0)

    us = [0.0, 1.0]
    for th in (lo, hi):
        u = u_at(th)
        if 0.0 < u < 1.0:
            us.append(u)
    us = sorted(set(us))

    low_s = in_s = high_s = 0.0
    for a, b in zip(us[:-1], us[1:]):
        um = (a + b) / 2.0
        ym = y0 + (y1 - y0) * um
        seg = (b - a) * dt
        if ym < lo: low_s += seg
        elif ym > hi: high_s += seg
        else: in_s += seg
    return low_s, in_s, high_s

def rosendaal_ttr(times: List[datetime], levels: List[float], lo: float, hi: float) -> Dict[str, float]:
    if len(times) < 2:
        return {"low": 0.0, "in": 0.0, "high": 0.0}
    low_s = in_s = high_s = 0.0
    for t0, y0, t1, y1 in zip(times[:-1], levels[:-1], times[1:], levels[1:]):
        a,b,c = _segment_time_in_ranges(t0, y0, t1, y1, lo, hi)
        low_s += a; in_s += b; high_s += c
    total = low_s + in_s + high_s
    if total <= 0:
        return {"low": 0.0, "in": 0.0, "high": 0.0}
    return {"low": 100*low_s/total, "in": 100*in_s/total, "high": 100*high_s/total}
