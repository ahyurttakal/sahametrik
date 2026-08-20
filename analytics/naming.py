"""Oyuncu adi normalizasyonu ve kadro eslestirme yardimcilari.

GPS cihaz ihracatlarinda adlar kisaltilmis ya da ASCII'ye kirpilmis gelir
("T OGUZ", "YAGIZ CETINER"); test tablolarinda ise tam Turkce yazim bulunur
("TUGRA YIGIT OGUZ", "MEHMET YAGIZ CETINER"). Bu modul iki kaynagi ayni
oyuncuda birlestirir.
"""

import re
import unicodedata
from difflib import SequenceMatcher

_TR_MAP = str.maketrans({
    "ı": "i", "İ": "I", "ş": "s", "Ş": "S", "ğ": "g", "Ğ": "G",
    "ü": "u", "Ü": "U", "ö": "o", "Ö": "O", "ç": "c", "Ç": "C",
})


def _ascii_fold(s):
    s = unicodedata.normalize("NFC", str(s)).translate(_TR_MAP)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.encode("ascii", "ignore").decode()


def normalize_name(name):
    """Ad eslestirmesi icin sadelestirir: Turkce karakterler ASCII'ye,
    harf disi karakterler bosluga, buyuk harfe cevrilir."""
    if name is None:
        return ""
    s = _ascii_fold(str(name).strip())
    s = re.sub(r"[^A-Za-z ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip().upper()


def normalize_label(text):
    """Sutun/sayfa etiketleri icin normalizasyon — rakamlari korur."""
    if text is None:
        return ""
    s = _ascii_fold(str(text).strip())
    s = re.sub(r"[^A-Za-z0-9 .]+", " ", s)
    return re.sub(r"\s+", " ", s).strip().upper()


def _tok_sim(a, b):
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def match_score(raw, candidate):
    """Ham ad ile kadro adayi arasinda 0-1 benzerlik puani.

    Cihaz adlari cogunlukla tam adin alt kumesi oldugundan puanlama ham
    tarafin token'larinin adayda karsilik bulma oranina dayanir. Tek harfli
    token'lar bas harf olarak degerlendirilir, yazim sapmalarina bulanik
    karsilastirma ile tolerans gosterilir.
    """
    rt = normalize_name(raw).split()
    ct = normalize_name(candidate).split()
    if not rt or not ct:
        return 0.0
    covered = 0.0
    for t in rt:
        if len(t) == 1:
            covered += 0.9 if any(c.startswith(t) for c in ct) else 0.0
        else:
            best = max(_tok_sim(t, c) for c in ct)
            covered += best if best >= 0.78 else 0.0
    coverage = covered / len(rt)
    ratio = SequenceMatcher(None, normalize_name(raw), normalize_name(candidate)).ratio()
    return 0.8 * coverage + 0.2 * ratio


def build_matcher(roster_names):
    """Kadro listesine karsi ad cozumleyen fonksiyon dondurur.

    Donen fonksiyon ham adi kadrodaki en iyi adaya baglar; guven esiginin
    altinda kalirsa veya iki aday ayirt edilemiyorsa None dondurur.
    """
    canon = list(dict.fromkeys(n for n in roster_names if str(n).strip()))
    exact = {normalize_name(n): n for n in canon}
    cache = {}

    def resolve(raw, threshold=0.70):
        key = normalize_name(raw)
        if not key:
            return None
        if key in cache:
            return cache[key]
        if key in exact:
            cache[key] = exact[key]
            return exact[key]
        scored = sorted(((match_score(raw, c), c) for c in canon), reverse=True)
        result = None
        if scored:
            best_s, best = scored[0]
            second = scored[1][0] if len(scored) > 1 else 0.0
            if best_s >= threshold and (best_s - second) >= 0.05:
                result = best
        if result is None:
            # Ayirt edici token kurali: ham addaki bir token kadroda tek bir
            # oyuncuda birebir geciyorsa o oyuncuya baglanir.
            for t in key.split():
                if len(t) < 4:
                    continue
                hits = [c for c in canon if t in normalize_name(c).split()]
                if len(hits) == 1:
                    result = hits[0]
                    break
        cache[key] = result
        return result

    return resolve
