"""Ham veri okuyuculari.

Desteklenen kaynaklar:
  * StatSports Apex oturum ihracati (.csv, ';' ayracli, ondalik virgul)
  * Saha testi calisma kitaplari (.xlsx; RAST / 505 veya Pro Agility / 40 m / Yo-Yo)
  * Kuvvet-Hiz Profili ihracati (.csv)
  * Boy-kilo / dogum tarihi kadro tablolari (.xlsx)

Tum okuyucular DataFrame dondurur; kalici katman services.importer icindedir.
"""

import io
import re
import unicodedata

import numpy as np
import pandas as pd

from .naming import normalize_label, normalize_name

# Uygulamanin izledigi GPS metrikleri: (kaynak sutun, alan adi)
GPS_FIELDS = [
    ("Total Distance", "total_distance_m"),
    ("Distance Per Min", "distance_per_min"),
    ("Max Speed", "max_speed_kmh"),
    ("High Speed Running (Absolute)", "hsr_m"),
    ("Sprint Distance", "sprint_distance_m"),
    ("Sprints", "sprint_count"),
    (">15-20 Km/H Distance (M)", "z15_20_m"),
    (">20-25 Km/H Distance (M)", "z20_25_m"),
    (">25 Km/H Distance (M)", "z25_plus_m"),
    ("Accelerations (Absolute)", "acc_count"),
    ("Decelerations (Absolute)", "dec_count"),
    ("Acc + Dec (>3m/s/s) Tot Effs", "acc_dec_efforts"),
    ("Max Acceleration", "max_acc_ms2"),
    ("Max Deceleration", "max_dec_ms2"),
    ("Explosive Distance (Absolute)", "explosive_distance_m"),
    ("HML Distance", "hml_distance_m"),
    ("HMLD Per Minute", "hmld_per_min"),
    ("Dynamic Stress Load", "dsl"),
    ("Speed Intensity", "speed_intensity"),
    ("Average Metabolic Power", "avg_metabolic_power"),
    ("Energy Expenditure (Kcal)", "energy_kcal"),
    ("Average Heart Rate", "avg_hr"),
    ("Max Heart Rate", "max_hr"),
]

GPS_META = {
    "Player Display Name": "player_name",
    "Player Height": "height_cm",
    "Player Weight": "weight_kg",
    "Player Primary Position": "position",
    "Session Date": "session_date",
    "Session Title": "session_title",
    "Drill Title": "drill_title",
    "Total Time": "duration",
}


def _to_float(series):
    s = series.astype(str).str.strip()
    s = s.str.replace(".", "", regex=False).where(s.str.count(",") > 0, s)
    s = s.str.replace(",", ".", regex=False)
    return pd.to_numeric(s, errors="coerce")


def _duration_minutes(series):
    def parse(v):
        if pd.isna(v):
            return np.nan
        m = re.match(r"^(\d+):(\d{2}):(\d{2})", str(v).strip())
        if not m:
            return np.nan
        h, mi, se = (int(g) for g in m.groups())
        return h * 60 + mi + se / 60.0
    return series.map(parse)


def _parse_session_date(series):
    # Ihracatta "6.03.2026" bicimi ay.gun.yil olarak gelir; gun.ay.yil
    # yorumu da denenir ve tutarli olan secilir.
    out = pd.to_datetime(series, format="%m.%d.%Y", errors="coerce")
    alt = pd.to_datetime(series, format="%d.%m.%Y", errors="coerce")
    return out.fillna(alt)


def read_statsports_csv(source, filename=""):
    """StatSports oturum ihracatini okur ve secili alanlara indirger."""
    if hasattr(source, "read"):
        raw = source.read()
        if isinstance(raw, bytes):
            source = io.BytesIO(raw)
        else:
            source = io.StringIO(raw)
    df = pd.read_csv(source, sep=";", encoding="cp1254", dtype=str,
                     on_bad_lines="skip")
    df.columns = [c.strip() for c in df.columns]
    missing = [c for c, _ in GPS_FIELDS if c not in df.columns]
    if len(missing) > len(GPS_FIELDS) // 2:
        raise ValueError(
            "Dosya StatSports oturum ihracati olarak taninmadi: {}".format(filename))

    out = pd.DataFrame()
    for src, dst in GPS_META.items():
        out[dst] = df[src] if src in df.columns else np.nan
    for src, dst in GPS_FIELDS:
        out[dst] = _to_float(df[src]) if src in df.columns else np.nan

    out["duration_min"] = _duration_minutes(out.pop("duration"))
    out["session_date"] = _parse_session_date(out["session_date"])
    out["height_cm"] = _to_float(out["height_cm"])
    out["weight_kg"] = _to_float(out["weight_kg"])
    out["player_name"] = out["player_name"].astype(str).str.strip()
    out = out[out["player_name"].str.len() > 1]

    # Nabiz bandi takilmadiginda cihaz 0 yazar; bunlari bos kabul et.
    for col in ("avg_hr", "max_hr"):
        out.loc[out[col] <= 0, col] = np.nan

    out["source_file"] = filename
    return out


def infer_session_context(path_or_name):
    """Klasor/dosya adindan format (5v5 / 10v10), set ve oyun bilgisi cikarir."""
    text = normalize_label(str(path_or_name).replace("/", " "))
    fmt = None
    if re.search(r"\b10\s*V\s*10\b", text):
        fmt = "10v10"
    elif re.search(r"\b5\s*V\s*5", text):
        fmt = "5v5"
    m_set = re.search(r"(\d+)\s*\.?\s*SET", text)
    m_game = re.search(r"(\d+)\s*\.?\s*OYUN", text)
    combined = bool(re.search(r"\bTUM\b", text))
    m_date = re.search(r"(\d{2})[._](\d{2})[._](\d{4})", str(path_or_name))
    date = None
    if m_date:
        d, mth, y = m_date.groups()
        date = pd.Timestamp(int(y), int(mth), int(d))
    return {
        "format": fmt,
        "set_no": int(m_set.group(1)) if m_set else None,
        "game_no": int(m_game.group(1)) if m_game else None,
        "combined": combined,
        "date": date,
    }


# ---------------------------------------------------------------- saha testleri

_TEST_SHEETS = [
    (re.compile(r"RAST"), "rast"),
    (re.compile(r"505"), "agility_505"),
    (re.compile(r"PRO\s*AGILITY|PRO\s*AG.LITY"), "agility_pro"),
    (re.compile(r"AGILITY|AG.LITY"), "agility_505"),
    (re.compile(r"40\s*M|SURAT"), "sprint40"),
    (re.compile(r"YO\s*-?\s*YO|DAYANIKLILIK"), "yoyo"),
]


def _sheet_kind(sheet_name):
    key = normalize_label(sheet_name)
    for pat, kind in _TEST_SHEETS:
        if pat.search(key):
            return kind
    return None


def _clean_sheet(df):
    """Ilk satiri gercek baslik olan tablolari duzenler."""
    df = df.copy()
    header_row = None
    for i in range(min(4, len(df))):
        row = [normalize_name(v) for v in df.iloc[i].tolist()]
        if "ADI SOYADI" in row or "AD SOYAD" in row:
            header_row = i
            break
    if header_row is None:
        return None
    header = [str(v).strip() if pd.notna(v) else "" for v in df.iloc[header_row]]
    body = df.iloc[header_row + 1:].reset_index(drop=True)
    body.columns = header
    name_col = next((c for c in body.columns
                     if normalize_name(c) in ("ADI SOYADI", "AD SOYAD")), None)
    if name_col is None:
        return None
    body = body.rename(columns={name_col: "player_name"})
    body["player_name"] = body["player_name"].astype(str).str.strip()
    body = body[(body["player_name"].str.len() > 2)
                & (~body["player_name"].str.lower().isin(("nan", "none")))]
    return body


def _num_cols(df, patterns):
    cols = []
    for c in df.columns:
        key = normalize_label(c)
        if any(re.search(p, key) for p in patterns):
            cols.append(c)
    return cols


def read_test_workbook(source, filename=""):
    """Test calisma kitabini okur; her satir bir oyuncu-test sonucudur.

    Donen cerceve: player_name, test_kind, trials (liste), extras (sozluk).
    """
    xls = pd.ExcelFile(source)
    records = []
    for sheet in xls.sheet_names:
        kind = _sheet_kind(sheet)
        if kind is None:
            continue
        body = _clean_sheet(xls.parse(sheet, header=None))
        if body is None or body.empty:
            continue
        if kind == "rast":
            trial_cols = _num_cols(body, [r"RAST\s*\d"])
        elif kind.startswith("agility") or kind == "sprint40":
            trial_cols = _num_cols(body, [r"\d\s*\.?\s*DERECE", r"DENEME"])
        else:
            trial_cols = _num_cols(body, [r"MESAFE"])
        extra_cols = _num_cols(body, [r"MAX\s*HIZ"]) if kind == "sprint40" else []
        for _, row in body.iterrows():
            trials = [pd.to_numeric(row[c], errors="coerce") for c in trial_cols]
            trials = [float(v) for v in trials if pd.notna(v)]
            if not trials:
                continue
            extras = {}
            for c in extra_cols:
                v = pd.to_numeric(row[c], errors="coerce")
                if pd.notna(v):
                    extras["max_speed_kmh"] = float(v)
            records.append({
                "player_name": row["player_name"],
                "test_kind": kind,
                "trials": trials,
                "extras": extras,
                "source_file": filename,
            })
    if not records:
        raise ValueError("Calisma kitabinda taninan test sayfasi yok: {}".format(filename))
    return pd.DataFrame(records)


def read_fvp_csv(source, filename=""):
    """Kuvvet-Hiz Profili ihracatini okur (oyuncu basina cok deneme olabilir)."""
    if hasattr(source, "read"):
        raw = source.read()
        source = io.BytesIO(raw if isinstance(raw, bytes) else raw.encode())
    df = pd.read_csv(source, sep=";", encoding="cp1254", dtype=str)
    df.columns = [c.strip() for c in df.columns]
    if "Player" not in df.columns or "Pmax" not in df.columns:
        raise ValueError("Dosya FVP ihracati olarak taninmadi: {}".format(filename))
    out = pd.DataFrame({
        "player_name": df["Player"].astype(str).str.strip(),
        "max_speed_kmh": _to_float(df.get("Max Speed")),
        "v0": _to_float(df.get("v0")),
        "f0": _to_float(df.get("f0")),
        "sfv": _to_float(df.get("S_fv")),
        "pmax": _to_float(df.get("Pmax")),
    })
    out = out[out["player_name"].str.len() > 1]
    out["source_file"] = filename
    return out


def read_roster_workbook(source, filename=""):
    """Boy-kilo-dogum tarihi tablosunu okur."""
    xls = pd.ExcelFile(source)
    body = _clean_sheet(xls.parse(xls.sheet_names[0], header=None))
    if body is None:
        raise ValueError("Kadro tablosu okunamadi: {}".format(filename))
    height_col = next((c for c in body.columns if normalize_name(c) == "BOY"), None)
    weight_col = next((c for c in body.columns if normalize_name(c) == "KILO"), None)
    dob_col = next((c for c in body.columns
                    if "DOGUM" in normalize_name(c)), None)
    out = pd.DataFrame({
        "player_name": body["player_name"],
        "height_cm": pd.to_numeric(body[height_col], errors="coerce") if height_col else np.nan,
        "weight_kg": pd.to_numeric(body[weight_col], errors="coerce") if weight_col else np.nan,
    })
    out["birth_date"] = (pd.to_datetime(body[dob_col], errors="coerce")
                         if dob_col else pd.NaT)
    out["source_file"] = filename
    return out
