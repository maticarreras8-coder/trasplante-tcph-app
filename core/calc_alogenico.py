def cd34kg_ml(cd34_percent: float, volume_ml: float, gb_thousands: float, weight_kg: float) -> float:
    return (cd34_percent * volume_ml * gb_thousands) / (weight_kg * 100.0)

def cd3kg_final(cd3_percent: float, volume_ml: float, gb_thousands: float, weight_kg: float) -> float:
    return (cd3_percent * volume_ml * gb_thousands) / (weight_kg * 100.0 * 100.0)

def tnc_kg_final(volume_ml: float, gb_thousands: float, weight_kg: float) -> float:
    return (volume_ml * gb_thousands) / (100.0 * weight_kg)

def project_cd34kg_ml(cd34kg_initial: float, v0_ml: float, x_ml: float, drop: float = 0.20):
    if v0_ml <= 0:
        return None, None
    linear = cd34kg_initial * (x_ml / v0_ml)
    conservative = linear * (1.0 - drop)
    return linear, conservative
