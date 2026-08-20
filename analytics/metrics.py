"""Saha testi ham verilerinden turetilmis metrikler.

RAST gucu klasik formulle hesaplanir: P = m * d^2 / t^3 (d = 35 m).
Yorgunluk indeksi (Pmax - Pmin) / toplam sure olarak raporlanir.
Yo-Yo IR1 mesafesinden VO2max kestirimi Bangsbo ve ark. esitligidir:
VO2max = mesafe * 0.0084 + 36.4.
"""

import numpy as np

RAST_DISTANCE_M = 35.0

TEST_LABELS = {
    "rast": "RAST Anaerobik Güç",
    "agility_505": "505 Çeviklik",
    "agility_pro": "Pro-Agility (5-10-5)",
    "sprint40": "40 m Sürat",
    "yoyo": "Yo-Yo IR1 Dayanıklılık",
}

# Puan tablolarinda "daha dusuk daha iyi" olan testler (sure tabanli)
LOWER_IS_BETTER = {"agility_505", "agility_pro", "sprint40"}


def derive_test_metrics(kind, trials, extras=None, weight_kg=None):
    """Tek bir test kaydindan ozet metrikler cikarir.

    Donen sozlukte 'primary' alani siralamada kullanilan ana degerdir.
    """
    extras = extras or {}
    t = [float(v) for v in trials if v is not None and np.isfinite(v)]
    out = {"trials": t}

    if kind == "rast":
        if weight_kg and len(t) >= 3:
            powers = [weight_kg * RAST_DISTANCE_M ** 2 / (ti ** 3) for ti in t]
            out.update({
                "p_max_w": round(max(powers), 1),
                "p_min_w": round(min(powers), 1),
                "p_avg_w": round(float(np.mean(powers)), 1),
                "fatigue_index": round((max(powers) - min(powers)) / sum(t), 2),
            })
            out["primary"] = out["p_max_w"]
        else:
            out["best_s"] = round(min(t), 2) if t else None
            out["primary"] = out["best_s"]
    elif kind in ("agility_505", "agility_pro", "sprint40"):
        out["best_s"] = round(min(t), 2) if t else None
        out["primary"] = out["best_s"]
        if kind == "sprint40" and extras.get("max_speed_kmh"):
            out["max_speed_kmh"] = round(float(extras["max_speed_kmh"]), 2)
    elif kind == "yoyo":
        dist = max(t) if t else None
        out["distance_m"] = round(dist, 0) if dist else None
        if dist:
            out["vo2max_est"] = round(dist * 0.0084 + 36.4, 1)
        out["primary"] = out["distance_m"]
    else:
        out["primary"] = t[0] if t else None
    return out


def week_from_filename(name):
    """"1.TESTLER" / "2.TESTLER" kalibindan hafta numarasi cikarir."""
    import re
    m = re.search(r"(\d)\s*\.\s*TEST", str(name).upper())
    return int(m.group(1)) if m else None
