"""Gorunum katmanina hazir analitik baglam.

Hesaplar veri surumune gore onbelleklenir; ice aktarma sonrasi surum
artinca bir sonraki istekte yeniden uretilir.
"""

import threading

import numpy as np
import pandas as pd

from analytics.metrics import LOWER_IS_BETTER, TEST_LABELS, derive_test_metrics
from analytics.model import (DIMENSIONS, build_player_features,
                             cluster_profiles, score_dimensions,
                             validate_against_tests, weekly_load)

_lock = threading.Lock()
_cache = {"version": None, "ctx": None}


def _test_summary(store):
    """Oyuncu x hafta bazinda test ozetleri ve dogrulama tablosu."""
    tests = store.frame("test_results")
    fvp = store.frame("fvp_results")
    weights = store.frame("players").set_index("player_id")["weight_kg"]

    detail, agg = [], {}
    for _, r in tests.iterrows():
        trials = [float(x) for x in str(r["trials"]).split(";") if x not in ("", "nan")]
        extras = {}
        if isinstance(r["extras"], str) and r["extras"]:
            extras = {k: float(v) for k, v in
                      (kv.split("=") for kv in r["extras"].split(";") if "=" in kv)}
        m = derive_test_metrics(r["test_kind"], trials, extras,
                                weights.get(r["player_id"]))
        detail.append({
            "player_id": r["player_id"], "test_kind": r["test_kind"],
            "week": r["week"], "label": TEST_LABELS.get(r["test_kind"], r["test_kind"]),
            "metrics": m,
        })
        d = agg.setdefault(r["player_id"], {})
        if r["test_kind"] == "sprint40":
            d.setdefault("sprint40_best", []).append(m.get("best_s"))
            if m.get("max_speed_kmh"):
                d.setdefault("sprint40_maxspeed", []).append(m["max_speed_kmh"])
        elif r["test_kind"] == "yoyo":
            d.setdefault("yoyo_distance", []).append(m.get("distance_m"))
        elif r["test_kind"] == "rast" and m.get("p_max_w"):
            d.setdefault("rast_pmax", []).append(m["p_max_w"])
        elif str(r["test_kind"]).startswith("agility"):
            d.setdefault("cod_best", []).append(m.get("best_s"))
    for _, f in fvp.iterrows():
        if pd.notna(f["pmax"]):
            agg.setdefault(f["player_id"], {}).setdefault("fvp_pmax", []).append(f["pmax"])

    table = pd.DataFrame({pid: {k: float(pd.Series(v).dropna().mean())
                                for k, v in d.items() if len(v)}
                          for pid, d in agg.items()}).T
    table.index.name = "player_id"
    return pd.DataFrame(detail), table


def _sessions_index(gps):
    """(tarih, format) bazinda oturum listesi."""
    df = gps[~gps["combined"]]
    df = df[df["session_date"].notna()]
    g = df.groupby([df["session_date"].dt.date, "fmt", "squad"])
    rows = []
    for (date, fmt, squad), sub in g:
        rows.append({
            "date": date, "fmt": fmt, "squad": squad,
            "players": int(sub["player_id"].nunique()),
            "drills": int(sub.groupby(["set_no", "game_no", "drill_title"]).ngroups),
            "minutes": round(float(sub["duration_min"].sum()), 0),
            "distance_km": round(float(sub["total_distance_m"].sum()) / 1000, 1),
            "avg_intensity": round(float(
                (sub["total_distance_m"].sum() / sub["duration_min"].sum())
                if sub["duration_min"].sum() else 0), 1),
        })
    return sorted(rows, key=lambda r: (r["date"], r["fmt"]), reverse=True)


def build_context(store):
    """Tum sayfalarin kullandigi analitik baglami dondurur (onbellekli)."""
    version = store.version()
    with _lock:
        if _cache["version"] == version and _cache["ctx"] is not None:
            return _cache["ctx"]

    players = store.frame("players").set_index("player_id")
    gps = store.frame("gps_records")

    feats = build_player_features(gps)
    scores, loadings, contrib, zmat = score_dimensions(feats)
    profiles, centers = cluster_profiles(scores)
    tests_detail, test_table = _test_summary(store)
    validation = validate_against_tests(scores, test_table)
    load = weekly_load(gps)

    # Takim ici yuzdelik dilim (genel skor)
    pct = scores["genel"].rank(pct=True).mul(100).round(0)

    ctx = {
        "version": version,
        "players": players,
        "gps": gps,
        "features": feats,
        "scores": scores,
        "loadings": loadings,
        "contrib": contrib,
        "zmatrix": zmat,
        "profiles": profiles,
        "cluster_centers": centers,
        "tests_detail": tests_detail,
        "test_table": test_table,
        "fvp": store.frame("fvp_results"),
        "validation": validation,
        "load": load,
        "percentile": pct,
        "sessions": _sessions_index(gps),
        "dimensions": DIMENSIONS,
        "test_labels": TEST_LABELS,
        "lower_is_better": LOWER_IS_BETTER,
    }
    with _lock:
        _cache["version"] = version
        _cache["ctx"] = ctx
    return ctx


def player_card(ctx, player_id):
    """Tek oyuncu icin detay sayfasi verisi."""
    p = ctx["players"].loc[player_id]
    scores = ctx["scores"]
    has_scores = player_id in scores.index

    dims = list(DIMENSIONS)
    radar = ([float(scores.loc[player_id, d]) for d in dims]
             if has_scores else None)
    team_avg = [float(scores[d].mean()) for d in dims] if len(scores) else None

    contrib = ctx["contrib"].get(player_id, {}) if has_scores else {}

    tl = ctx["load"][ctx["load"]["player_id"] == player_id]
    trend = {
        "dates": [d.strftime("%d.%m") for d in tl["session_date"]],
        "dist_per_min": [round(float(v), 1) for v in tl["dist_per_min"]],
        "minutes": [round(float(v), 1) for v in tl["minutes"]],
        "hsr": [round(float(v), 1) for v in tl["hsr"]],
    }

    # Test gecmisi: tur -> hafta -> ozet
    td = ctx["tests_detail"]
    mine = td[td["player_id"] == player_id] if len(td) else td
    tests = {}
    for _, r in mine.iterrows():
        tests.setdefault(r["test_kind"], {"label": r["label"], "weeks": {}})
        tests[r["test_kind"]]["weeks"][int(r["week"]) if pd.notna(r["week"]) else 0] = r["metrics"]
    for kind, block in tests.items():
        wk = sorted(block["weeks"])
        if len(wk) >= 2:
            a = block["weeks"][wk[0]].get("primary")
            b = block["weeks"][wk[-1]].get("primary")
            if a is not None and b is not None and a != 0:
                delta = (b - a) / abs(a) * 100
                if kind in LOWER_IS_BETTER:
                    delta = -delta
                block["delta_pct"] = round(delta, 1)

    fvp = ctx.get("fvp")
    age = None
    if pd.notna(p.get("birth_date")):
        age = int((pd.Timestamp.now() - pd.Timestamp(p["birth_date"])).days // 365.25)

    return {
        "player": p, "player_id": player_id, "age": age,
        "has_scores": has_scores,
        "genel": float(scores.loc[player_id, "genel"]) if has_scores else None,
        "percentile": int(ctx["percentile"].get(player_id, 0)) if has_scores else None,
        "profile": ctx["profiles"].get(player_id, "—") if has_scores else "—",
        "radar": radar, "team_avg": team_avg,
        "contrib": contrib,
        "trend": trend,
        "tests": tests,
        "minutes_total": (float(ctx["features"].loc[player_id, "minutes_total"])
                          if has_scores else 0),
        "drill_count": (int(ctx["features"].loc[player_id, "drill_count"])
                        if has_scores else 0),
    }
