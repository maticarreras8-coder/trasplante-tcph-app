from datetime import timedelta

def next_level_timedelta(drug: str) -> timedelta:
    drug = drug.lower()
    if drug == "csa":
        return timedelta(hours=24)
    if drug == "tacro":
        return timedelta(hours=72)
    if drug == "siro":
        return timedelta(hours=96)
    return timedelta(hours=48)
