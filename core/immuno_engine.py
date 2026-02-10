from dataclasses import dataclass
from typing import Optional, Tuple


# ----------------------------
# Helpers
# ----------------------------
def round_to(x: float, step: float) -> float:
    if step <= 0:
        return x
    return round(x / step) * step


@dataclass
class DoseResult:
    status: str  # "low" | "in_range" | "high" | "hold"
    target: str
    level_action: str
    azole_action: str
    combined_action: str
    new_dose_mg_day: Optional[float]
    new_dose_display: str
    next_level_when: str


# ----------------------------
# Rules: targets
# ----------------------------
def target_range(drug: str) -> Tuple[float, float]:
    drug = drug.lower()
    if drug == "csa":
        return (200.0, 400.0)
    if drug == "tacro":
        return (8.0, 12.0)
    if drug == "siro":
        return (6.0, 12.0)
    raise ValueError("drug must be one of: csa, tacro, siro")


# ----------------------------
# Rules: level-based adjustment
# Returns: (status, recommended_factor, action_text, hold_flag)
# factor: multiply current dose by factor
# ----------------------------
def level_factor_csa(level: float) -> Tuple[str, Optional[float], str, bool]:
    if level < 100:
        return ("low", 1.50, "↑ dosis 50–100% (default +50%)", False)
    if 100 <= level < 200:
        return ("low", 1.30, "↑ dosis 25–50% (default +30%)", False)
    if 200 <= level <= 400:
        return ("in_range", 1.00, "En rango → mantener", False)
    # >400
    return ("hold", 0.50, "Supraterapéutico >400 → EV: susp 6 h / VO: saltear 1 dosis, reiniciar 50%", True)


def level_factor_tacro(level: float) -> Tuple[str, Optional[float], str, bool]:
    if level < 5:
        return ("low", 1.50, "↑ dosis 50–100% (default +50%)", False)
    if 5 <= level < 8:
        return ("low", 1.30, "↑ dosis 25–50% (default +30%)", False)
    if 8 <= level <= 12:
        return ("in_range", 1.00, "En rango → mantener", False)
    if 12 < level <= 15:
        return ("high", 0.70, "↓ dosis 25–50% (default −30%)", False)
    # >15
    return ("hold", 0.50, "Supraterapéutico >15 → EV: susp 12 h / VO: saltear 1 dosis, reiniciar 50%", True)


def level_factor_siro(level: float, creat: Optional[float]) -> Tuple[str, Optional[float], str, bool]:
    if level < 6:
        return ("low", 1.25, "↑ dosis 25%", False)
    if 6 <= level <= 12:
        return ("in_range", 1.00, "En rango → mantener", False)
    if 12 < level <= 14 and (creat is not None and creat > 1.3):
        return ("high", 0.75, "12–14 + creat>1.3 → ↓ 25%", False)
    if 14 < level <= 16:
        return ("high", 0.75, ">14 → ↓ 25%", False)
    # >16
    return ("hold", 0.50, ">16 → saltear 1 dosis y reiniciar 50%", True)


# ----------------------------
# Azole interaction factors (multiplicative)
# default is midpoint of your ranges
# ----------------------------
def azole_factor(drug: str, azole: str) -> Tuple[float, str, bool]:
    drug = drug.lower()
    azole = azole.lower()

    if azole in ("none", "ninguno", ""):
        return (1.0, "Sin azoles", False)

    # CsA
    if drug == "csa":
        if azole == "fluco":
            return (0.70, "Fluconazol: ↓ 20–50% (default −30%)", False)
        if azole == "vori":
            return (0.50, "Voriconazol: ↓ ~50%", False)
        if azole == "posa":
            return (0.70, "Posaconazol: ↓ ~30%", False)
        if azole == "isavu":
            return (1.0, "Isavuconazol: monitorizar (sin factor fijo)", False)

    # Tacro
    if drug == "tacro":
        if azole == "fluco":
            return (0.60, "Fluconazol: ↓ ~40%", False)
        if azole == "vori":
            return (0.40, "Voriconazol: ↓ ~60%", False)
        if azole == "posa":
            return (0.22, "Posaconazol: ↓ 75–80% (default −78%)", False)
        if azole == "isavu":
            return (1.0, "Isavuconazol: monitorizar (sin factor fijo)", False)

    # Siro
    if drug == "siro":
        if azole == "fluco":
            return (0.40, "Fluconazol: ↓ 50–70% (default −60%)", False)
        if azole == "vori":
            return (0.0, "Voriconazol: ❌ contraindicado con sirolimus", True)
        if azole == "posa":
            return (0.20, "Posaconazol: ↓ ~80%", False)
        if azole == "isavu":
            return (1.0, "Isavuconazol: monitorizar (sin factor fijo)", False)

    return (1.0, "Interacción no parametrizada → monitorizar", False)


# ----------------------------
# Next level rules (your rules)
# ----------------------------
def next_level(drug: str, route: str, changed: bool, in_range: bool) -> str:
    drug = drug.lower()
    route = route.lower()

    if drug == "csa":
        if not in_range or changed:
            if route == "iv":
                return "Repetir nivel a las 24 h (CsA EV)"
            else:
                return "Repetir nivel luego de 2 tomas con nueva dosis (CsA VO)"
        return "En rango: repetir en 4–5 días (o antes si se agregan interacciones/IR)"
    # Tacro/Siro
    if not in_range or changed:
        return "Repetir nivel a las 72 h tras inicio/cambio (NO antes)"
    return "En rango: repetir en 5 días (o antes si se agregan interacciones/IR)"


# ----------------------------
# Main engine
# ----------------------------
def recommend(
    drug: str,
    current_dose_mg_day: float,
    level: float,
    route: str,              # "iv" | "po" | "xl" (xl only tacro)
    weight_kg: Optional[float],
    azole: str,              # none/fluco/vori/posa/isavu
    creat: Optional[float] = None,
    consider_change: bool = True,
    order: str = "level_then_azole",
    ) -> DoseResult:
    lo, hi = target_range(drug)
    tgt = f"{lo:.0f}–{hi:.0f}" if drug == "csa" else f"{lo:g}–{hi:g}"

    # Level-based
    if drug == "csa":
        status, lf, ltxt, hold = level_factor_csa(level)
    elif drug == "tacro":
        status, lf, ltxt, hold = level_factor_tacro(level)
    else:
        status, lf, ltxt, hold = level_factor_siro(level, creat)

    # Azole-based
    af, atxt, azole_block = azole_factor(drug, azole)

    if azole_block:
        return DoseResult(
            status="hold",
            target=tgt,
            level_action=ltxt,
            azole_action=atxt,
            combined_action="Contraindicación por interacción → NO recomendar dosis. Cambiar azol o cambiar IS.",
            new_dose_mg_day=None,
            new_dose_display="❌",
            next_level_when="Definir estrategia alternativa y monitorizar según plan clínico.",
        )

    # Combine
    new_dose = current_dose_mg_day

    combined_notes = []
    if consider_change:
        # Si hay "hold", prioriza acción de hold
        if hold and lf is not None:
            new_dose = current_dose_mg_day * lf
            combined_notes.append("Aplicar conducta de hold/skip según vía, luego reiniciar al 50% (default).")
        else:
            if order == "azole_then_level":
                if af != 1.0:
                    new_dose = new_dose * af
                    combined_notes.append("Ajuste por azol aplicado primero.")
                if lf is not None:
                    new_dose = new_dose * lf
                    combined_notes.append("Ajuste por nivel aplicado después.")
            else:
                if lf is not None:
                    new_dose = new_dose * lf
                    combined_notes.append("Ajuste por nivel aplicado primero.")
                if af != 1.0:
                    new_dose = new_dose * af
                    combined_notes.append("Ajuste por azol aplicado después.")


    # Rounding / display
    display = ""
    if drug == "csa":
        if route == "iv":
            # EV continua: mg/día; ampollas de 50 mg
            new_dose = round_to(new_dose, 50.0)  # redondeo práctico a 50 mg
            vials = new_dose / 50.0 if new_dose else 0
            mg_h = new_dose / 24.0 if new_dose else 0
            display = f"{new_dose:.0f} mg/día EV (≈ {vials:.1f} ampollas de 50 mg/día; {mg_h:.1f} mg/h)"
        else:
            # jarabe: VO cada 12h; múltiplos 25 mg por toma
            per_dose = new_dose / 2.0
            per_dose = round_to(per_dose, 25.0)
            new_dose = per_dose * 2.0
            display = f"{per_dose:.0f} mg VO c/12 h (total {new_dose:.0f} mg/día)"
    elif drug == "tacro":
        if route == "iv":
            # EV continua: mg/día (no redondeo rígido, pero lo dejamos a 0.1)
            new_dose = round(new_dose, 1)
            display = f"{new_dose:.1f} mg/día EV (infusión continua)"
        elif route == "xl":
            # XL: una toma diaria; redondeo a 0.5 mg
            new_dose = round_to(new_dose, 0.5)
            display = f"{new_dose:.1f} mg VO XL una vez al día"
        else:
            # VO BID: 0.5 mg por toma
            per_dose = new_dose / 2.0
            per_dose = round_to(per_dose, 0.5)
            new_dose = per_dose * 2.0
            display = f"{per_dose:.1f} mg VO c/12 h (total {new_dose:.1f} mg/día)"
    else:
        # Siro VO diaria, redondeo 0.5 mg
        new_dose = round_to(new_dose, 0.5)
        display = f"{new_dose:.1f} mg VO una vez al día"

    in_range = (lo <= level <= hi)
    nxt = next_level(drug, route if route != "xl" else "po", changed=True, in_range=in_range)

    return DoseResult(
        status=status,
        target=tgt,
        level_action=ltxt,
        azole_action=atxt,
        combined_action=" / ".join(combined_notes) if combined_notes else "Sin cambio sugerido.",
        new_dose_mg_day=new_dose,
        new_dose_display=display,
        next_level_when=nxt,
    )
