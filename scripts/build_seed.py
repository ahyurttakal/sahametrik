"""Ham pilot verisinden uygulama tohum setini uretir.

Kullanim:
    python scripts/build_seed.py <ham_klasor> [--anonymize] [--out seed]

Ham klasor, sahadan gelen dizin yapisiyla birebir calisir:
    <kok>/U15/DAR ALANLAR/... , <kok>/U15/TESTLER/... , <kok>/U15/FVP U15/...
    <kok>/U16/...

--anonymize verildiginde oyuncu adlari uretilmis takma adlarla degistirilir
ve gercek ad esleme tablosu seed disina (mapping_private.csv) yazilir. Halka
acik depoya veya demo ortamina gercek sporcu kimligi tasimamak icin bu mod
onerilir (18 yas alti sporcu verisi / KVKK).
"""

import argparse
import os
import re
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analytics.ingest import (infer_session_context, read_fvp_csv,
                              read_roster_workbook, read_statsports_csv,
                              read_test_workbook)
from analytics.metrics import week_from_filename
from analytics.naming import build_matcher

FIRST_NAMES = [
    "Ali", "Deniz", "Emir", "Kerem", "Baran", "Mert", "Onur", "Can",
    "Kaya", "Umut", "Ege", "Alp", "Cem", "Tuna", "Yaman", "Bora",
    "Demir", "Sarp", "Aras", "Toprak", "Çınar", "Doruk", "Efe", "Rüzgar",
]
LAST_NAMES = [
    "Yılmaz", "Demir", "Şahin", "Çelik", "Aydın", "Arslan", "Doğan",
    "Kılıç", "Kaya", "Koç", "Kurt", "Özkan", "Şimşek", "Polat", "Erdem",
    "Güneş", "Bulut", "Aksoy", "Yıldız", "Turan", "Ateş", "Duman",
    "Karaca", "Tekin",
]


def walk_raw(root):
    gps_files, test_files, fvp_files, roster_files = [], [], [], []
    for dirpath, _, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            low = (dirpath + "/" + f).lower()
            if f.startswith("."):
                continue
            if f.lower().endswith(".csv"):
                if "fvp" in low or "force" in low:
                    fvp_files.append(p)
                else:
                    gps_files.append(p)
            elif f.lower().endswith(".xlsx"):
                if "boy" in low or "kilo" in low:
                    roster_files.append(p)
                elif "test" in low:
                    test_files.append(p)
    return gps_files, test_files, fvp_files, roster_files


def squad_of(path):
    m = re.search(r"U\s*-?\s*(1[5-9])", path.upper())
    return "U{}".format(m.group(1)) if m else "Genel"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_root")
    ap.add_argument("--out", default="seed")
    ap.add_argument("--anonymize", action="store_true")
    args = ap.parse_args()

    gps_files, test_files, fvp_files, roster_files = walk_raw(args.raw_root)
    print("Bulunan dosyalar — GPS: {}, test: {}, FVP: {}, kadro: {}".format(
        len(gps_files), len(test_files), len(fvp_files), len(roster_files)))

    rosters = []
    for p in roster_files:
        r = read_roster_workbook(p, os.path.basename(p))
        r["squad"] = squad_of(p)
        rosters.append(r)
    roster = (pd.concat(rosters, ignore_index=True)
              .drop_duplicates("player_name") if rosters else
              pd.DataFrame(columns=["player_name", "height_cm", "weight_kg",
                                    "birth_date", "squad"]))
    resolve = build_matcher(roster["player_name"].tolist())

    players = {}

    def player_id(raw_name, squad_hint=None, height=None, weight=None):
        canon = resolve(raw_name) or str(raw_name).strip().title()
        if canon not in players:
            row = roster[roster["player_name"] == canon]
            players[canon] = {
                "player_id": len(players) + 1,
                "full_name": canon,
                "squad": (row["squad"].iloc[0] if len(row) else squad_hint) or "Genel",
                "height_cm": float(row["height_cm"].iloc[0]) if len(row) and pd.notna(row["height_cm"].iloc[0]) else height,
                "weight_kg": float(row["weight_kg"].iloc[0]) if len(row) and pd.notna(row["weight_kg"].iloc[0]) else weight,
                "birth_date": row["birth_date"].iloc[0] if len(row) and pd.notna(row["birth_date"].iloc[0]) else None,
            }
        return players[canon]["player_id"]

    # Kadrodaki herkes GPS verisi olmasa da listede yer alsin
    for _, r in roster.iterrows():
        player_id(r["player_name"], r["squad"])

    gps_rows = []
    for p in gps_files:
        df = read_statsports_csv(p, os.path.basename(p))
        ctx = infer_session_context(p)
        squad = squad_of(p)
        df["player_id"] = [
            player_id(n, squad, h, w) for n, h, w in
            zip(df["player_name"], df["height_cm"], df["weight_kg"])]
        df["squad"] = squad
        df["fmt"] = ctx["format"] or "Bilinmiyor"
        df["set_no"] = ctx["set_no"]
        df["game_no"] = ctx["game_no"]
        df["combined"] = ctx["combined"]
        if ctx["date"] is not None:
            df["session_date"] = df["session_date"].fillna(ctx["date"])
        gps_rows.append(df.drop(columns=["player_name", "height_cm",
                                         "weight_kg", "position"]))
    gps = pd.concat(gps_rows, ignore_index=True)

    test_rows = []
    for p in test_files:
        t = read_test_workbook(p, os.path.basename(p))
        t["week"] = week_from_filename(os.path.basename(p))
        t["squad"] = squad_of(p)
        t["player_id"] = [player_id(n, squad_of(p)) for n in t["player_name"]]
        test_rows.append(t.drop(columns=["player_name"]))
    tests = pd.concat(test_rows, ignore_index=True)
    tests["trials"] = tests["trials"].apply(lambda v: ";".join(str(x) for x in v))
    tests["extras"] = tests["extras"].apply(
        lambda d: ";".join("{}={}".format(k, v) for k, v in d.items()))

    fvp_rows = []
    for p in fvp_files:
        f = read_fvp_csv(p, os.path.basename(p))
        f["week"] = week_from_filename(os.path.basename(p)) or 1
        f["squad"] = squad_of(p)
        f["player_id"] = [player_id(n, squad_of(p)) for n in f["player_name"]]
        fvp_rows.append(f.drop(columns=["player_name"]))
    fvp = pd.concat(fvp_rows, ignore_index=True)

    pl = pd.DataFrame(players.values()).sort_values("player_id")

    os.makedirs(args.out, exist_ok=True)
    if args.anonymize:
        mapping = []
        alias = {}
        for i, row in enumerate(pl.itertuples()):
            fake = "{} {}".format(FIRST_NAMES[i % len(FIRST_NAMES)],
                                  LAST_NAMES[(i * 7 + i // len(FIRST_NAMES)) % len(LAST_NAMES)])
            alias[row.full_name] = fake
            mapping.append({"player_id": row.player_id,
                            "gercek_ad": row.full_name, "takma_ad": fake})
        pl["full_name"] = pl["full_name"].map(alias)
        pl["birth_date"] = None  # dogum tarihi disari cikmaz
        pd.DataFrame(mapping).to_csv(
            os.path.join(os.path.dirname(args.out) or ".", "mapping_private.csv"),
            index=False)
        print("Gercek ad eslemesi mapping_private.csv dosyasina yazildi "
              "(depoya eklemeyin).")

    pl.to_csv(os.path.join(args.out, "players.csv"), index=False)
    gps.to_csv(os.path.join(args.out, "gps_records.csv"), index=False)
    tests.to_csv(os.path.join(args.out, "test_results.csv"), index=False)
    fvp.to_csv(os.path.join(args.out, "fvp_results.csv"), index=False)
    print("Tohum set yazildi -> {} (oyuncu: {}, GPS satiri: {}, "
          "test: {}, FVP: {})".format(args.out, len(pl), len(gps),
                                      len(tests), len(fvp)))


if __name__ == "__main__":
    main()
