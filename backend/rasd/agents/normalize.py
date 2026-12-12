"""Arabic/English name normalisation for search and candidate matching.

The original text is always stored untouched; these functions only produce comparison keys.
A *skeleton* is a cross-script consonant key so that, e.g., "محمد", "Mohammed" and "Muhammad"
all map to ``mhmd``. Similar skeletons are a reason to *review*, never to merge automatically.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_AR_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_AR_NORMALIZE = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ء": ""})
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_AR_TRANSLIT = {
    "ا": "a", "ب": "b", "ت": "t", "ث": "t", "ج": "j", "ح": "h", "خ": "kh", "د": "d", "ذ": "d", "ر": "r",
    "ز": "z", "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "", "غ": "gh", "ف": "f",
    "ق": "k", "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "w", "ي": "y", " ": " ",
}
_LATIN_DIGRAPHS = [("ph", "f"), ("th", "t"), ("dh", "d"), ("ch", "sh"), ("q", "k"), ("c", "k"), ("x", "ks"),
                   ("ee", "i"), ("oo", "u"), ("ou", "u"), ("v", "f"), ("'", ""), ("`", "")]
_CONNECTORS = {"al", "el", "bin", "bint", "ibn", "bn", "abu", "umm", "and", "co", "llc", "saoc", "saog", "spc",
               "ltd", "est", "trading", "company", "group", "the"}
_AR_CONNECTORS = {"بن", "بنت", "ابن", "ابو", "ام", "شركه", "مؤسسه", "موسسه", "ش.م.م", "للتجاره", "التجاريه"}
_VOWELS = set("aeiouwy")


def is_arabic(text: str) -> bool:
    return any("؀" <= ch <= "ۿ" for ch in text)


def normalize_arabic(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _AR_DIACRITICS.sub("", text).translate(_AR_NORMALIZE).translate(_AR_DIGITS)
    return re.sub(r"\s+", " ", text).strip()


def normalize_latin(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"[^a-z0-9\s\-']", " ", text)
    return re.sub(r"\s+", " ", text.replace("-", " ")).strip()


def normalize_name(text: str) -> str:
    """Search key: language-preserving normalisation (no transliteration)."""
    if not text:
        return ""
    return normalize_arabic(text) if is_arabic(text) else normalize_latin(text)


def _token_skeleton_latin(token: str) -> str:
    for a, b in _LATIN_DIGRAPHS:
        token = token.replace(a, b)
    out = []
    for ch in token:
        if ch in _VOWELS or not ch.isalnum():
            continue
        if out and out[-1] == ch:
            continue
        out.append(ch)
    if len(out) >= 3 and out[-1] == "h" and out[-2] not in ("s", "k", "g"):
        out.pop()  # trailing taa marbuta / final "ah" spelling variants: فاطمة, Fatma, Fatimah
    return "".join(out)


def _arabic_tokens(text: str) -> list[str]:
    text = normalize_arabic(text)
    tokens = []
    for tok in text.split(" "):
        if not tok or tok in _AR_CONNECTORS:
            continue
        if tok.startswith("ال") and len(tok) > 3:
            tok = tok[2:]
        if tok.startswith("عبد") and len(tok) > 3:  # عبدالله -> عبد + الله
            tokens.extend(["عبد", tok[3:].removeprefix("ال")])
            continue
        tokens.append(tok)
    return ["".join(_AR_TRANSLIT.get(ch, "") for ch in tok) for tok in tokens]


def _latin_tokens(text: str) -> list[str]:
    tokens = []
    for tok in normalize_latin(text).split(" "):
        if not tok or tok in _CONNECTORS:
            continue
        for prefix in ("al", "el"):
            if tok.startswith(prefix) and len(tok) > 5 and tok[2] not in _VOWELS:
                tok = tok[2:]
                break
        if tok.startswith("abd") and len(tok) > 4:
            rest = tok[3:]
            for prefix in ("ul", "al", "el", "u", "a"):
                if rest.startswith(prefix):
                    rest = rest[len(prefix):]
                    break
            tokens.extend(["abd", rest])
            continue
        tokens.append(tok)
    return tokens


def skeleton_tokens(text: str) -> list[str]:
    if not text:
        return []
    raw = _arabic_tokens(text) if is_arabic(text) else _latin_tokens(text)
    sk = [_token_skeleton_latin(t) for t in raw]
    return [t for t in sk if t]


def skeleton(text: str) -> str:
    return " ".join(skeleton_tokens(text))


def name_similarity(a: str, b: str, min_token: float = 0.0) -> float:
    """Order-insensitive token similarity of skeletons in [0, 1]. With ``min_token`` every token of the
    shorter name must match a token of the other at least that closely, otherwise 0 is returned."""
    ta, tb = skeleton_tokens(a), skeleton_tokens(b)
    if not ta or not tb:
        return 0.0
    if len(ta) > len(tb):
        ta, tb = tb, ta
    used: set[int] = set()
    total = 0.0
    for t in ta:
        best, best_j = 0.0, -1
        for j, u in enumerate(tb):
            if j in used:
                continue
            r = 1.0 if t == u else SequenceMatcher(None, t, u).ratio()
            if r > best:
                best, best_j = r, j
        if best_j >= 0:
            used.add(best_j)
        if best < min_token:
            return 0.0
        total += best
    coverage = len(ta) / len(tb)
    return round((total / len(ta)) * (0.75 + 0.25 * coverage), 4)
