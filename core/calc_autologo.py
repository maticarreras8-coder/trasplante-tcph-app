def cd34_basales_abs(pb_cd34_percent: float, hemogram_wbc: float) -> float:
    return (pb_cd34_percent * hemogram_wbc) / 100.0

def cd34kg_from_volemias(bag_cd34_percent: float, bag_wbc_thousands: float, volemias: float, weight_kg: float) -> float:
    return (bag_cd34_percent * bag_wbc_thousands * volemias) / (weight_kg * 100.0)

def project_cd34kg(cd34kg_initial: float, n0_volemias: float, x_volemias: float, drop: float = 0.20):
    if n0_volemias <= 0:
        return None, None
    linear = cd34kg_initial * (x_volemias / n0_volemias)
    conservative = linear * (1.0 - drop)
    return linear, conservative

def decision_by_final_cd34(cd34kg_final: float, indication: str):
    if cd34kg_final < 1.0:
        return "no"
    if 1.0 <= cd34kg_final < 2.0:
        return "warn"
    return "ok_mm" if indication == "mm" else "ok_lym"
