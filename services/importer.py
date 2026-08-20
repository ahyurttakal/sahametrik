"""Kullanici dosyasi ice aktarma servisi.

Yuklenen her dosya once ilgili okuyucudan gecirilir, adlar mevcut kadroya
baglanir, eslesmeyen adlar yeni oyuncu olarak acilir ve sonuc ozeti
arayuze raporlanir.
"""

import io

import pandas as pd

from analytics.ingest import (infer_session_context, read_fvp_csv,
                              read_roster_workbook, read_statsports_csv,
                              read_test_workbook)
from analytics.metrics import week_from_filename
from analytics.naming import build_matcher


class ImportReport:
    def __init__(self, filename):
        self.filename = filename
        self.inserted = 0
        self.new_players = []
        self.warnings = []
        self.kind = None

    def as_dict(self):
        return {
            "filename": self.filename,
            "kind": self.kind,
            "inserted": self.inserted,
            "new_players": self.new_players,
            "warnings": self.warnings,
        }


def _resolver(store):
    pl = store.frame("players")
    resolve = build_matcher(pl["full_name"].tolist())
    by_name = dict(zip(pl["full_name"], pl["player_id"]))
    return resolve, by_name


def _bind_players(store, names, squad, report, height=None, weight=None):
    """Ham ad dizisini player_id dizisine cevirir; gerekirse oyuncu acar."""
    resolve, by_name = _resolver(store)
    pending, ids = {}, []
    next_id = store.next_player_id()
    h = list(height) if height is not None else [None] * len(names)
    w = list(weight) if weight is not None else [None] * len(names)
    for raw, hh, ww in zip(names, h, w):
        canon = resolve(raw)
        if canon is None:
            canon = str(raw).strip().title()
            if canon not in pending and canon not in by_name:
                pending[canon] = {
                    "player_id": next_id, "full_name": canon, "squad": squad,
                    "height_cm": float(hh) if pd.notna(hh) else None,
                    "weight_kg": float(ww) if pd.notna(ww) else None,
                    "birth_date": None,
                }
                by_name[canon] = next_id
                report.new_players.append(canon)
                next_id += 1
        ids.append(by_name[canon])
    if pending:
        store.add_players(list(pending.values()))
    return ids


def import_file(store, file_storage, file_kind, squad, fmt=None,
                session_date=None, week=None):
    """Tek dosyayi ice aktarir; ImportReport dondurur.

    file_kind: gps | test | fvp | roster
    """
    name = file_storage.filename
    report = ImportReport(name)
    report.kind = file_kind
    data = file_storage.read()
    buf = io.BytesIO(data)

    if file_kind == "gps":
        df = read_statsports_csv(buf, name)
        ctx = infer_session_context(name)
        df["fmt"] = fmt or ctx["format"] or "Bilinmiyor"
        df["set_no"] = ctx["set_no"]
        df["game_no"] = ctx["game_no"]
        df["combined"] = ctx["combined"]
        if session_date:
            df["session_date"] = df["session_date"].fillna(pd.Timestamp(session_date))
        elif ctx["date"] is not None:
            df["session_date"] = df["session_date"].fillna(ctx["date"])
        if ctx["combined"]:
            report.warnings.append(
                "Dosya birleşik ihracat olarak işaretlendi; skor hesaplarında "
                "çift sayımı önlemek için analiz dışı tutulur.")
        df["squad"] = squad
        df["player_id"] = _bind_players(
            store, df["player_name"], squad, report,
            df["height_cm"], df["weight_kg"])
        df = df.drop(columns=["player_name", "height_cm", "weight_kg",
                              "position"])
        report.inserted = store.append("gps_records", df)

    elif file_kind == "test":
        t = read_test_workbook(io.BytesIO(data), name)
        t["week"] = week or week_from_filename(name)
        t["squad"] = squad
        t["player_id"] = _bind_players(store, t["player_name"], squad, report)
        t["trials"] = t["trials"].apply(lambda v: ";".join(str(x) for x in v))
        t["extras"] = t["extras"].apply(
            lambda d: ";".join("{}={}".format(k, v) for k, v in d.items()))
        report.inserted = store.append(
            "test_results", t.drop(columns=["player_name"]))

    elif file_kind == "fvp":
        f = read_fvp_csv(io.BytesIO(data), name)
        f["week"] = week or week_from_filename(name) or 1
        f["squad"] = squad
        f["player_id"] = _bind_players(store, f["player_name"], squad, report)
        report.inserted = store.append(
            "fvp_results", f.drop(columns=["player_name"]))

    elif file_kind == "roster":
        r = read_roster_workbook(io.BytesIO(data), name)
        r["squad"] = squad
        _bind_players(store, r["player_name"], squad, report,
                      r["height_cm"], r["weight_kg"])
        # Mevcut oyuncularin boy/kilo bilgisini guncelle
        pl = store.frame("players")
        resolve = build_matcher(pl["full_name"].tolist())
        from sqlalchemy import text as _text
        with store.engine.begin() as conn:
            for _, row in r.iterrows():
                canon = resolve(row["player_name"])
                if canon is None:
                    continue
                conn.execute(_text(
                    "UPDATE players SET height_cm=COALESCE(:h, height_cm), "
                    "weight_kg=COALESCE(:w, weight_kg), "
                    "birth_date=COALESCE(:b, birth_date) "
                    "WHERE full_name=:n"),
                    {"h": None if pd.isna(row["height_cm"]) else float(row["height_cm"]),
                     "w": None if pd.isna(row["weight_kg"]) else float(row["weight_kg"]),
                     "b": None if pd.isna(row["birth_date"]) else row["birth_date"].date(),
                     "n": canon})
        report.inserted = len(r)
    else:
        raise ValueError("Bilinmeyen dosya türü: {}".format(file_kind))

    store.bump_version()
    return report
