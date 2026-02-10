from __future__ import annotations
import csv
import os
from datetime import datetime
from typing import Dict, Any, Optional

DEFAULT_PATH = os.path.join("data", "immuno_events.csv")

FIELDNAMES = [
    "ts",
    "patient_id",
    "patient_name",
    "drug",
    "route",
    "azole",
    "creat",
    "level",
    "dose_current_mg_day",
    "dose_suggested_text",
    "target",
    "next_level_when",
    "note",
]

def ensure_dir(path: str) -> None:
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)

def append_event(row: Dict[str, Any], path: str = DEFAULT_PATH) -> None:
    ensure_dir(path)
    exists = os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if not exists:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDNAMES})

def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")

def load_patient_events(patient_id: str, path: str = DEFAULT_PATH):
    # Devuelve lista de dicts (sin pandas para no romper)
    if not patient_id or not os.path.exists(path):
        return []
    out = []
    with open(path, "r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row.get("patient_id") == patient_id:
                out.append(row)
    return out
