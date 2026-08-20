"""Veri katmani: sema, tohumlama ve onbellekli okuma.

Analitik hesaplar pandas uzerinde calisir; bu modul veritabanini tek
noktadan yonetir ve veri surumu (data version) degistikce onbellegi
gecersiz kilar.
"""

import os
import threading

import pandas as pd
from sqlalchemy import (Boolean, Column, Date, DateTime, Float, Integer,
                        MetaData, String, Table, create_engine, insert,
                        select, text)

_metadata = MetaData()

players = Table(
    "players", _metadata,
    Column("player_id", Integer, primary_key=True),
    Column("full_name", String(120), nullable=False),
    Column("squad", String(16), nullable=False, default="Genel"),
    Column("height_cm", Float),
    Column("weight_kg", Float),
    Column("birth_date", Date),
)

gps_records = Table(
    "gps_records", _metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("player_id", Integer, nullable=False),
    Column("squad", String(16)),
    Column("session_date", DateTime),
    Column("session_title", String(120)),
    Column("drill_title", String(120)),
    Column("fmt", String(24)),
    Column("set_no", Integer),
    Column("game_no", Integer),
    Column("combined", Boolean, default=False),
    Column("duration_min", Float),
    Column("total_distance_m", Float),
    Column("distance_per_min", Float),
    Column("max_speed_kmh", Float),
    Column("hsr_m", Float),
    Column("sprint_distance_m", Float),
    Column("sprint_count", Float),
    Column("z15_20_m", Float),
    Column("z20_25_m", Float),
    Column("z25_plus_m", Float),
    Column("acc_count", Float),
    Column("dec_count", Float),
    Column("acc_dec_efforts", Float),
    Column("max_acc_ms2", Float),
    Column("max_dec_ms2", Float),
    Column("explosive_distance_m", Float),
    Column("hml_distance_m", Float),
    Column("hmld_per_min", Float),
    Column("dsl", Float),
    Column("speed_intensity", Float),
    Column("avg_metabolic_power", Float),
    Column("energy_kcal", Float),
    Column("avg_hr", Float),
    Column("max_hr", Float),
    Column("source_file", String(200)),
)

test_results = Table(
    "test_results", _metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("player_id", Integer, nullable=False),
    Column("squad", String(16)),
    Column("test_kind", String(24), nullable=False),
    Column("week", Integer),
    Column("trials", String(200)),
    Column("extras", String(200)),
    Column("source_file", String(200)),
)

fvp_results = Table(
    "fvp_results", _metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("player_id", Integer, nullable=False),
    Column("squad", String(16)),
    Column("week", Integer),
    Column("max_speed_kmh", Float),
    Column("v0", Float),
    Column("f0", Float),
    Column("sfv", Float),
    Column("pmax", Float),
    Column("source_file", String(200)),
)

meta = Table(
    "meta", _metadata,
    Column("key", String(40), primary_key=True),
    Column("value", String(120)),
)


class Store:
    def __init__(self, database_uri, seed_dir=None):
        if database_uri.startswith("sqlite:///"):
            os.makedirs(os.path.dirname(database_uri.replace("sqlite:///", "")),
                        exist_ok=True)
        self.engine = create_engine(database_uri, future=True)
        self.seed_dir = seed_dir
        self._lock = threading.Lock()
        self._cache = {}
        _metadata.create_all(self.engine)
        self._ensure_seeded()

    # ------------------------------------------------------------ tohumlama
    def _ensure_seeded(self):
        with self.engine.connect() as conn:
            n = conn.execute(text("SELECT COUNT(*) FROM players")).scalar()
        if n and n > 0:
            return
        if not self.seed_dir or not os.path.isdir(self.seed_dir):
            self._set_version(1)
            return
        frames = {
            "players": ("players.csv", {"birth_date": "date"}),
            "gps_records": ("gps_records.csv", {"session_date": "datetime"}),
            "test_results": ("test_results.csv", {}),
            "fvp_results": ("fvp_results.csv", {}),
        }
        with self.engine.begin() as conn:
            for table, (fname, dates) in frames.items():
                path = os.path.join(self.seed_dir, fname)
                if not os.path.exists(path):
                    continue
                df = pd.read_csv(path)
                for col, kind in dates.items():
                    if col in df.columns:
                        df[col] = pd.to_datetime(df[col], errors="coerce")
                        if kind == "date":
                            df[col] = df[col].dt.date
                cols = [c.name for c in _metadata.tables[table].columns
                        if c.name in df.columns]
                df[cols].to_sql(table, conn, if_exists="append", index=False)
        self._set_version(1)

    # ------------------------------------------------------------- surum
    def version(self):
        with self.engine.connect() as conn:
            row = conn.execute(
                select(meta.c.value).where(meta.c.key == "data_version")
            ).first()
        return int(row[0]) if row else 0

    def _set_version(self, v):
        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM meta WHERE key='data_version'"))
            conn.execute(insert(meta).values(key="data_version", value=str(v)))

    def bump_version(self):
        with self._lock:
            self._set_version(self.version() + 1)
            self._cache.clear()

    # ------------------------------------------------------------- okuma
    def frame(self, name):
        """Tabloyu DataFrame olarak dondurur; veri surumune gore onbellekli."""
        key = (name, self.version())
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        df = pd.read_sql_table(name, self.engine)
        if name == "gps_records":
            df["session_date"] = pd.to_datetime(df["session_date"])
            df["combined"] = df["combined"].fillna(False).astype(bool)
        if name == "players":
            df["birth_date"] = pd.to_datetime(df["birth_date"], errors="coerce")
        with self._lock:
            self._cache[key] = df
        return df

    # ------------------------------------------------------------- yazma
    def next_player_id(self):
        with self.engine.connect() as conn:
            v = conn.execute(text("SELECT MAX(player_id) FROM players")).scalar()
        return (v or 0) + 1

    def add_players(self, rows):
        if not rows:
            return
        with self.engine.begin() as conn:
            conn.execute(insert(players), rows)

    def append(self, table_name, df):
        if df is None or df.empty:
            return 0
        cols = [c.name for c in _metadata.tables[table_name].columns
                if c.name in df.columns]
        with self.engine.begin() as conn:
            df[cols].to_sql(table_name, conn, if_exists="append", index=False)
        return len(df)
