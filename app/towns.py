"""Town names for the service-area rule (contract update #8).

Town text is only ever compared as data after normalising it here.
"""

import re
import unicodedata

NOT_COVERED = "We are not here yet. We will get here soon."
MAX_TOWN_CHARS = 80
MAX_TOWNS_PER_PHARMACY = 20
_ALLOWED_PUNCT = set(" -.'")


def normalize_town(value: str) -> str:
    """Trim, Unicode NFKC, case-fold, single spaces."""
    text = unicodedata.normalize("NFKC", value)
    return " ".join(text.split()).casefold()


def clean_display_name(value: str) -> str | None:
    """Admin-entered town name, or None if it breaks the rules.

    Letters (Latin script only, accents allowed), digits, spaces and - . '
    Latin-only stops look-alike names in other scripts (a Cyrillic "о" in
    "Otukpo") from becoming a second, confusable town.
    """
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    if not 2 <= len(text) <= MAX_TOWN_CHARS:
        return None
    for ch in text:
        if ch in _ALLOWED_PUNCT or ch.isdigit() and ch.isascii():
            continue
        if ch.isalpha() and "LATIN" in unicodedata.name(ch, ""):
            continue
        if unicodedata.category(ch) == "Mn":  # combining accent after a Latin letter
            continue
        return None
    if not re.search(r"[^\W\d_]", text):  # at least one letter
        return None
    return text


def search_key(value: str) -> str:
    """Normalised and without accents, for search only ("ibadan" finds "Ìbàdàn")."""
    text = unicodedata.normalize("NFKD", normalize_town(value))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
