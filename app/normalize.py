"""Text normalization for verbatim-quote matching (PR-03, CH-17) and value comparison (PR-05).

`normalize_with_map` returns the normalized text plus, for every normalized
character, the index of the original character it came from. That lets the
validator report character offsets in the ORIGINAL document (NFR-03).
"""
import re
import unicodedata

LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"}
PUNCT = {
    "‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"', "„": '"',
    "«": '"', "»": '"', "–": "-", "—": "-", "−": "-", " ": " ",
}


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    out: list[str] = []
    idx: list[int] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        # Join words hyphenated across a line break: "secu-\nrity" -> "security".
        if ch == "-" and i > 0 and text[i - 1].isalpha():
            j = i + 1
            while j < n and text[j] in " \t":
                j += 1
            if j < n and text[j] == "\n":
                j += 1
                while j < n and text[j] in " \t":
                    j += 1
                if j < n and text[j].isalpha():
                    i = j
                    continue
        # Combining accent (decomposed "é"): compose with the previous character (NFC).
        if unicodedata.combining(ch) and out:
            out[-1] = unicodedata.normalize("NFC", out[-1] + ch)
            i += 1
            continue
        rep = LIGATURES.get(ch) or PUNCT.get(ch) or unicodedata.normalize("NFC", ch)
        for c in rep:
            if c.isspace():
                if not out or out[-1] == " ":
                    continue
                c = " "
            out.append(c)
            idx.append(i)
        i += 1
    while out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


def normalize(text: str) -> str:
    return normalize_with_map(text)[0]


def find_quote(document_text: str, quote: str) -> tuple[int, int] | None:
    """Offsets (start, end) of `quote` in the original document, or None if not verbatim."""
    norm_doc, mapping = normalize_with_map(document_text)
    norm_quote = normalize(quote).strip()
    if not norm_quote:
        return None
    k = norm_doc.find(norm_quote)
    if k < 0:
        return None
    return mapping[k], mapping[k + len(norm_quote) - 1] + 1


def compare_key(name: str, value: str | None, unit: str | None = None) -> str:
    """Normalized form used to decide whether two values are 'the same' (PR-05)."""
    if value is None:
        return ""
    v = normalize(value)
    if name == "course_code":
        return re.sub(r"\s+", "", v).upper()
    if name in ("credits", "contact_hours"):
        m = re.search(r"\d+(?:[.,]\d+)?", v)
        num = float(m.group().replace(",", ".")) if m else v
        return f"{num:g} {unit or ''}".strip() if isinstance(num, float) else str(num)
    # Text: ignore case, punctuation and whitespace differences (FR-10).
    v = re.sub(r"[^\w\s]", " ", v.casefold())
    return re.sub(r"\s+", " ", v).strip()
