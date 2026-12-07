"""Normalization aids matching; names are NEVER entity identifiers."""

import unicodedata


def normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def match_key(value: str) -> str:
    return normalize_name(value.replace("_", " ")).casefold()


def accentless_candidate_key(value: str) -> str:
    """Candidate generation only, never an automatic merge criterion."""
    value = unicodedata.normalize("NFD", match_key(value)).replace("đ", "d")
    return "".join(c for c in value if unicodedata.category(c) != "Mn")
