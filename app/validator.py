"""Output validator (CP2): schema check + verbatim-quote check (AI-03, AI-04, PR-03).

Nothing the model says reaches the fact store unless its quote is found,
after normalization, inside the stored text of the one document it read.
"""
import re

from .normalize import find_quote
from .schema import ATTRIBUTES, CREDIT_UNITS


class MalformedOutput(Exception):
    """The whole response is unusable (EX-02)."""


def validate(document_text: str, raw: dict) -> tuple[list[dict], list[dict]]:
    if not isinstance(raw, dict) or not isinstance(raw.get("attributes"), list):
        raise MalformedOutput("response has no 'attributes' list")
    valid, rejected = [], []
    for item in raw["attributes"]:
        if not isinstance(item, dict) or "name" not in item:
            raise MalformedOutput("attribute entry without a name")
        name, value, quote, unit = item.get("name"), item.get("value"), item.get("quote"), item.get("unit")
        if name not in ATTRIBUTES:
            rejected.append({"name": name, "reason": "unknown attribute"})
            continue
        if value is None:
            continue  # the model reports absence; the flag engine raises the missing flag
        value = str(value).strip()
        if not quote or not isinstance(quote, str):
            rejected.append({"name": name, "value": value, "reason": "no quote"})
            continue
        offsets = find_quote(document_text, quote)
        if offsets is None:
            rejected.append({"name": name, "value": value, "reason": "quote not found verbatim (AI-04)"})
            continue
        # Numeric values must appear inside their quote (PR-03).
        numbers = re.findall(r"\d+", value)
        if any(num not in quote for num in numbers):
            rejected.append({"name": name, "value": value, "reason": "value digits not in quote"})
            continue
        if name == "credits" and unit not in CREDIT_UNITS:
            rejected.append({"name": name, "value": value, "reason": f"credit unit '{unit}' not recognised"})
            continue
        start, end = offsets
        valid.append({"name": name, "value": value, "unit": unit if name == "credits" else None,
                      "quote": document_text[start:end], "char_start": start, "char_end": end})
    return valid, rejected
