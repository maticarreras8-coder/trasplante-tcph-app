from datetime import datetime, timedelta
from typing import Tuple, Dict

TARGETS_DEFAULT: Dict[str, Tuple[float,float]] = {
    "csa": (200.0, 400.0),
    "tacro": (8.0, 12.0),
    "siro": (6.0, 12.0)
}

def in_range(drug: str, level: float, targets: Dict[str, Tuple[float,float]] = TARGETS_DEFAULT) -> str:
    lo, hi = targets[drug]
    if level < lo: return "low"
    if level > hi: return "high"
    return "in"

def next_due(drug: str, route: str, status: str,
             event_adjust: bool, event_route: bool, event_azole: bool, event_renal: bool,
             last_dt: datetime) -> Tuple[datetime, str]:
    changed = event_adjust or event_route or event_azole or event_renal

    if drug == "csa":
        if status != "in":
            if route == "ev":
                return last_dt + timedelta(hours=24), "CsA EV fuera de rango: repetir a 24 h del ajuste."
            return last_dt + timedelta(hours=24), "CsA VO fuera de rango: repetir luego de 2 tomas con nueva dosis (≈24 h)."
        if changed:
            if route == "ev":
                return last_dt + timedelta(hours=24), "CsA en rango pero hubo cambio (ajuste/vía/azole/riñón): control a 24 h."
            return last_dt + timedelta(hours=24), "CsA en rango pero hubo cambio (ajuste/vía/azole/riñón): control luego de 2 tomas (≈24 h)."
        return last_dt + timedelta(days=5), "CsA en rango: repetir en 4–5 días."

    if drug in ("tacro", "siro"):
        if status != "in":
            return last_dt + timedelta(hours=72), f"{drug.upper()} fuera de rango: repetir a 72 h de la nueva dosis."
        if changed:
            return last_dt + timedelta(hours=72), f"{drug.upper()} en rango pero hubo cambio (ajuste/vía/azole/riñón): control a 72 h."
        return last_dt + timedelta(days=5), f"{drug.upper()} en rango: repetir en 5 días."

    return last_dt + timedelta(hours=72), "Regla no definida: repetir en 72 h."
