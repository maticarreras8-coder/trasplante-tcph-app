import sqlite3
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

DB_PATH = Path("tdm.db")

def conn():
    return sqlite3.connect(DB_PATH)

def _try(c, sql: str):
    try:
        c.execute(sql)
    except Exception:
        pass

def init_db():
    with conn() as c:
        c.execute("""
        CREATE TABLE IF NOT EXISTS patients(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mrn TEXT UNIQUE,
            name TEXT,
            csa_lo REAL, csa_hi REAL,
            tacro_lo REAL, tacro_hi REAL,
            siro_lo REAL, siro_hi REAL
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS tdm_levels(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            dt TEXT NOT NULL,
            drug TEXT NOT NULL,
            route TEXT NOT NULL,
            sample_type TEXT DEFAULT 'trough',
            level REAL NOT NULL,
            dose_mg_day REAL,
            azole TEXT NOT NULL,
            creat REAL,
            event_adjust INTEGER NOT NULL,
            event_route INTEGER NOT NULL,
            event_azole INTEGER NOT NULL,
            event_renal INTEGER NOT NULL,
            note TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )
        """)

        # Migrations (safe)
        _try(c, "ALTER TABLE patients ADD COLUMN csa_lo REAL")
        _try(c, "ALTER TABLE patients ADD COLUMN csa_hi REAL")
        _try(c, "ALTER TABLE patients ADD COLUMN tacro_lo REAL")
        _try(c, "ALTER TABLE patients ADD COLUMN tacro_hi REAL")
        _try(c, "ALTER TABLE patients ADD COLUMN siro_lo REAL")
        _try(c, "ALTER TABLE patients ADD COLUMN siro_hi REAL")

        _try(c, "ALTER TABLE tdm_levels ADD COLUMN sample_type TEXT DEFAULT 'trough'")

        c.commit()

def upsert_patient(mrn: str, name: str = "") -> int:
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO patients(mrn, name) VALUES(?, ?)", (mrn.strip(), name.strip()))
        c.execute("SELECT id FROM patients WHERE mrn = ?", (mrn.strip(),))
        pid = c.fetchone()[0]
        if name.strip():
            c.execute("UPDATE patients SET name=? WHERE id=?", (name.strip(), pid))
        c.commit()
        return pid

def update_patient_targets(patient_id: int,
                           csa_lo: float, csa_hi: float,
                           tacro_lo: float, tacro_hi: float,
                           siro_lo: float, siro_hi: float):
    with conn() as c:
        c.execute("""
            UPDATE patients
            SET csa_lo=?, csa_hi=?, tacro_lo=?, tacro_hi=?, siro_lo=?, siro_hi=?
            WHERE id=?
        """, (csa_lo, csa_hi, tacro_lo, tacro_hi, siro_lo, siro_hi, patient_id))
        c.commit()

def get_patient(patient_id: int) -> Dict[str, Any]:
    with conn() as c:
        row = c.execute("""
            SELECT id, mrn, name, csa_lo, csa_hi, tacro_lo, tacro_hi, siro_lo, siro_hi
            FROM patients WHERE id=?
        """, (patient_id,)).fetchone()
    if not row:
        return {}
    keys = ["id","mrn","name","csa_lo","csa_hi","tacro_lo","tacro_hi","siro_lo","siro_hi"]
    return dict(zip(keys, row))

def list_patients() -> List[Dict[str, Any]]:
    with conn() as c:
        rows = c.execute("SELECT id, mrn, name FROM patients ORDER BY mrn").fetchall()
    return [{"id": r[0], "mrn": r[1], "name": r[2] or ""} for r in rows]

def add_level(**kwargs):
    cols = ["patient_id","dt","drug","route","sample_type","level","dose_mg_day","azole","creat",
            "event_adjust","event_route","event_azole","event_renal","note"]
    vals = [kwargs.get(k) for k in cols]
    with conn() as c:
        c.execute(f"INSERT INTO tdm_levels({','.join(cols)}) VALUES({','.join(['?']*len(cols))})", vals)
        c.commit()

def delete_level(level_id: int):
    with conn() as c:
        c.execute("DELETE FROM tdm_levels WHERE id=?", (level_id,))
        c.commit()

def update_level(level_id: int, **fields):
    if not fields:
        return
    keys = list(fields.keys())
    sets = ", ".join([f"{k}=?" for k in keys])
    vals = [fields[k] for k in keys] + [level_id]
    with conn() as c:
        c.execute(f"UPDATE tdm_levels SET {sets} WHERE id=?", vals)
        c.commit()

def get_levels(patient_id: int, drug: Optional[str] = None):
    with conn() as c:
        if drug and drug != "all":
            rows = c.execute("""
                SELECT id, dt, drug, route, sample_type, level, dose_mg_day, azole, creat,
                       event_adjust, event_route, event_azole, event_renal, note
                FROM tdm_levels
                WHERE patient_id=? AND drug=?
                ORDER BY dt
            """, (patient_id, drug)).fetchall()
        else:
            rows = c.execute("""
                SELECT id, dt, drug, route, sample_type, level, dose_mg_day, azole, creat,
                       event_adjust, event_route, event_azole, event_renal, note
                FROM tdm_levels
                WHERE patient_id=?
                ORDER BY dt
            """, (patient_id,)).fetchall()

    cols = ["id","dt","drug","route","sample_type","level","dose_mg_day","azole","creat",
            "event_adjust","event_route","event_azole","event_renal","note"]
    return [dict(zip(cols, r)) for r in rows]
