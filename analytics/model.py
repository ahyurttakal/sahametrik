"""Cok boyutlu performans modeli.

GPS oturum verisinden dort fiziksel boyut icin bilesik skor uretir:
Hiz, Patlayicilik, Dayaniklilik ve Yon Degistirme. Her boyut, ilgili
metriklerin dakikaya normalize degerlerinin birinci temel bilesenidir
(PCA); skorlar T-skoru olceginde (ort. 50, ss 15) raporlanir. Dogrusal
yapi sayesinde her metrigin skora katkisi dogrudan ayristirilabilir ve
oyuncu bazinda aciklanabilir.
"""

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA

# Boyut tanimlari: (alan, etiket, yon) — yon +1 ise yuksek deger iyidir.
DIMENSIONS = {
    "hiz": {
        "label": "Hız",
        "features": [
            ("max_speed_p95", "Zirve hız (km/s)", 1),
            ("hsr_per_min", "Yüksek hızlı koşu (m/dk)", 1),
            ("z20_plus_per_min", ">20 km/s mesafe (m/dk)", 1),
        ],
    },
    "patlayicilik": {
        "label": "Patlayıcılık",
        "features": [
            ("acc_per_min", "İvmelenme (adet/dk)", 1),
            ("dec_per_min", "Yavaşlama (adet/dk)", 1),
            ("explosive_per_min", "Patlayıcı mesafe (m/dk)", 1),
            ("max_acc_p95", "Zirve ivme (m/s²)", 1),
        ],
    },
    "dayaniklilik": {
        "label": "Dayanıklılık",
        "features": [
            ("distance_per_min", "Toplam mesafe (m/dk)", 1),
            ("hmld_per_min", "HML mesafe (m/dk)", 1),
            ("metabolic_power", "Ort. metabolik güç (W/kg)", 1),
        ],
    },
    "yon_degistirme": {
        "label": "Yön Değiştirme",
        "features": [
            ("acc_dec_per_min", "İvmelenme+yavaşlama eforu (adet/dk)", 1),
            ("dsl_per_min", "Dinamik stres yükü (birim/dk)", 1),
            ("max_dec_p95", "Zirve yavaşlama (m/s²)", 1),
        ],
    },
}

MIN_DRILLS = 2  # skor uretmek icin gereken en az tekil oyun sayisi


def build_player_features(gps):
    """Oyun bazli GPS satirlarini oyuncu duzeyinde ozellik tablosuna cevirir.

    Beklenen sutunlar ingest.GPS_FIELDS ciktilariyla uyumludur; 'combined'
    isaretli birlesik ihracat satirlari cift saymayi onlemek icin disarida
    tutulur.
    """
    df = gps.copy()
    if "combined" in df.columns:
        df = df[~df["combined"].astype(bool)]
    df = df[df["duration_min"].fillna(0) > 1]

    per_min = lambda col: df[col] / df["duration_min"]
    df = df.assign(
        _hsr_pm=per_min("hsr_m"),
        _z20_pm=(df["z20_25_m"].fillna(0) + df["z25_plus_m"].fillna(0)) / df["duration_min"],
        _acc_pm=per_min("acc_count"),
        _dec_pm=per_min("dec_count"),
        _exp_pm=per_min("explosive_distance_m"),
        _hmld_pm=df["hml_distance_m"] / df["duration_min"],
        _accdec_pm=per_min("acc_dec_efforts"),
        _dsl_pm=per_min("dsl"),
        _dec_abs=df["max_dec_ms2"].abs(),
    )

    g = df.groupby("player_id")
    feats = pd.DataFrame({
        "drill_count": g.size(),
        "minutes_total": g["duration_min"].sum().round(1),
        "max_speed_p95": g["max_speed_kmh"].quantile(0.95),
        "hsr_per_min": g["_hsr_pm"].mean(),
        "z20_plus_per_min": g["_z20_pm"].mean(),
        "acc_per_min": g["_acc_pm"].mean(),
        "dec_per_min": g["_dec_pm"].mean(),
        "explosive_per_min": g["_exp_pm"].mean(),
        "max_acc_p95": g["max_acc_ms2"].quantile(0.95),
        "distance_per_min": g["distance_per_min"].mean(),
        "hmld_per_min": g["_hmld_pm"].mean(),
        "metabolic_power": g["avg_metabolic_power"].mean(),
        "acc_dec_per_min": g["_accdec_pm"].mean(),
        "dsl_per_min": g["_dsl_pm"].mean(),
        "max_dec_p95": g["_dec_abs"].quantile(0.95),
    })
    return feats[feats["drill_count"] >= MIN_DRILLS]


def _winsorize(s, limits=(0.02, 0.98)):
    lo, hi = s.quantile(limits[0]), s.quantile(limits[1])
    return s.clip(lo, hi)


def score_dimensions(features):
    """Boyut skorlarini, yuklemeleri ve katki ayrisimini hesaplar.

    Dondurulenler:
      scores    : oyuncu x boyut T-skorlari (+ 'genel')
      loadings  : boyut -> [(alan, etiket, agirlik)] PCA yuklemeleri
      contrib   : oyuncu -> boyut -> [(etiket, katki_t_puani)]
      zmatrix   : winsorize edilmis z-skor tablosu (rapor gorunumleri icin)
    """
    scores = pd.DataFrame(index=features.index)
    loadings, contrib = {}, {i: {} for i in features.index}
    z_all = pd.DataFrame(index=features.index)

    for dim, spec in DIMENSIONS.items():
        cols = [f for f, _, _ in spec["features"] if f in features.columns]
        block = features[cols].apply(_winsorize)
        z = (block - block.mean()) / block.std(ddof=0).replace(0, 1)
        z = z.fillna(0)
        z_all = z_all.join(z, how="left")

        n_comp = 1
        pca = PCA(n_components=n_comp)
        comp = pca.fit_transform(z.values)[:, 0]
        w = pca.components_[0]
        # Bilesen yonunu "yuksek = iyi" olacak sekilde sabitle
        if w.sum() < 0:
            w, comp = -w, -comp
        comp_sd = comp.std(ddof=0) or 1.0
        t = 50 + 15 * (comp - comp.mean()) / comp_sd
        scores[dim] = np.clip(t, 0, 100).round(1)

        labels = {f: lab for f, lab, _ in spec["features"]}
        loadings[dim] = [(c, labels[c], round(float(wi), 3))
                         for c, wi in zip(cols, w)]

        # Katki: her metrigin T-skoru sapmasina dogrusal katkisi
        scale = 15 / comp_sd
        for i in features.index:
            parts = [(labels[c], round(float(z.loc[i, c] * wi * scale), 1))
                     for c, wi in zip(cols, w)]
            contrib[i][dim] = sorted(parts, key=lambda x: -abs(x[1]))

    scores["genel"] = scores[list(DIMENSIONS)].mean(axis=1).round(1)
    return scores, loadings, contrib, z_all


PROFILE_NAMES = {
    "high": "Yüksek yoğunluk profili",
    "volume": "Hacim odaklı profil",
    "develop": "Gelişim profili",
}


def cluster_profiles(scores, k=3, random_state=42):
    """Boyut skorlari uzerinden oyuncu profillerini kumeler.

    Kume adlari veriden turetilir: genel ortalamasi en yuksek kume
    'yuksek yogunluk', dayanikliligi one cikan kume 'hacim odakli',
    kalan kume 'gelisim' olarak etiketlenir.
    """
    dims = list(DIMENSIONS)
    X = scores[dims].values
    if len(scores) < k:
        return pd.Series(PROFILE_NAMES["develop"], index=scores.index), {}
    km = KMeans(n_clusters=k, n_init=10, random_state=random_state).fit(X)
    centers = pd.DataFrame(km.cluster_centers_, columns=dims)
    order = centers.mean(axis=1).sort_values(ascending=False).index.tolist()
    name_map = {}
    name_map[order[0]] = PROFILE_NAMES["high"]
    if len(order) > 2:
        rest = order[1:]
        vol = max(rest, key=lambda c: centers.loc[c, "dayaniklilik"])
        name_map[vol] = PROFILE_NAMES["volume"]
        for c in rest:
            name_map.setdefault(c, PROFILE_NAMES["develop"])
    else:
        for c in order[1:]:
            name_map[c] = PROFILE_NAMES["develop"]
    labels = pd.Series([name_map[c] for c in km.labels_], index=scores.index)
    center_info = {name_map[c]: centers.loc[c].round(1).to_dict()
                   for c in centers.index}
    return labels, center_info


# Model skoru <-> saha testi eslesmeleri (beklenen yon ile)
VALIDATION_PAIRS = [
    ("hiz", "sprint40_best", "40 m sürat (sn)", -1),
    ("hiz", "sprint40_maxspeed", "40 m zirve hız (km/s)", 1),
    ("dayaniklilik", "yoyo_distance", "Yo-Yo IR1 mesafe (m)", 1),
    ("patlayicilik", "rast_pmax", "RAST zirve güç (W)", 1),
    ("patlayicilik", "fvp_pmax", "FVP zirve güç (W)", 1),
    ("yon_degistirme", "cod_best", "Çeviklik testi (sn)", -1),
]


def validate_against_tests(scores, test_table):
    """Model skorlari ile saha testleri arasindaki Pearson korelasyonlari.

    test_table: oyuncu indeksli, VALIDATION_PAIRS'te gecen sutunlari
    icerebilen tablo. En az 5 ortak gozlem bulunan ciftler raporlanir.
    """
    rows = []
    merged = scores.join(test_table, how="inner")
    for dim, col, label, direction in VALIDATION_PAIRS:
        if col not in merged.columns:
            continue
        sub = merged[[dim, col]].dropna()
        if len(sub) < 5:
            continue
        r, p = stats.pearsonr(sub[dim], sub[col])
        rows.append({
            "dimension": dim,
            "dim_label": DIMENSIONS[dim]["label"],
            "test_label": label,
            "n": len(sub),
            "r": round(float(r), 2),
            "p": round(float(p), 3),
            "expected": "negatif" if direction < 0 else "pozitif",
            "consistent": bool(np.sign(r) == direction and p < 0.10),
        })
    return rows


def weekly_load(gps):
    """Oyuncu ve tarih bazinda dis yuk ozetleri (zamansal grafikler icin)."""
    df = gps.copy()
    if "combined" in df.columns:
        df = df[~df["combined"].astype(bool)]
    df = df[df["duration_min"].fillna(0) > 0]
    g = df.groupby(["player_id", "session_date"])
    out = pd.DataFrame({
        "minutes": g["duration_min"].sum(),
        "total_distance": g["total_distance_m"].sum(),
        "hsr": g["hsr_m"].sum(),
        "dsl": g["dsl"].sum(),
        "dist_per_min": g["total_distance_m"].sum() / g["duration_min"].sum(),
    }).reset_index()
    return out.sort_values(["player_id", "session_date"])
