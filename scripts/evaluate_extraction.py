"""Extraction evaluation (A2 Section 8.6): per-attribute precision against hand-labelled values.

    python -m scripts.evaluate_extraction                 # mock extractor (sanity check of the harness)
    EXTRACTOR=claude python -m scripts.evaluate_extraction  # real evaluation, needs ANTHROPIC_API_KEY
    EXTRACTOR=gemini python -m scripts.evaluate_extraction  # real evaluation on the free tier, needs GEMINI_API_KEY

GOLD values are labelled by hand from the synthetic documents in app/demo_data.py.
REVIEW THEM YOURSELF before quoting any number in the report.
"""
from collections import defaultdict

from app import demo_data as D
from app.extraction import get_extractor
from app.normalize import compare_key
from app.schema import ATTRIBUTES
from app.validator import validate

GOLD = {
    "UC3M_CYBER": (D.UC3M_CYBER, {"course_code": "18376", "title": "Ingeniería de la Ciberseguridad",
                                  "credits": "6", "contact_hours": "56", "level": "4º curso de Grado",
                                  "topics": True, "assessment": True, "prerequisites": True}),
    "FAU_CYBER": (D.FAU_CYBER, {"course_code": "CNT 4403", "title": "Foundations of Cybersecurity",
                                "credits": "3", "contact_hours": "45",
                                "level": "Upper-division undergraduate (4000 level)",
                                "topics": True, "assessment": True, "prerequisites": True}),
    "FAU_CYBER_THIN": (D.FAU_CYBER_THIN, {"course_code": "CNT 4403", "title": "Foundations of Cybersecurity",
                                          "credits": "3", "contact_hours": None,
                                          "level": "Upper-division undergraduate (4000 level)",
                                          "topics": True, "assessment": None, "prerequisites": True}),
    "FAU_POETRY": (D.FAU_POETRY, {"course_code": "LIT 3043", "title": "Modern Poetry", "credits": "3",
                                  "contact_hours": "45", "level": "Upper-division undergraduate (3000 level)",
                                  "topics": True, "assessment": True, "prerequisites": True}),
}


def main():
    ex = get_extractor()
    stats = defaultdict(lambda: {"correct": 0, "wrong": 0, "invented": 0, "missed": 0})
    discarded = 0
    for label, (text, gold) in GOLD.items():
        valid, rejected = validate(text, ex.extract(text, "host"))
        discarded += len(rejected)
        got = {v["name"]: v["value"] for v in valid}
        for name in ATTRIBUTES:
            want, have = gold[name], got.get(name)
            s = stats[name]
            if want is None:
                s["invented" if have else "correct"] += 1
            elif have is None:
                s["missed"] += 1
            elif want is True or compare_key(name, have) == compare_key(name, want):
                s["correct"] += 1
            else:
                s["wrong"] += 1
                print(f"  {label}.{name}: expected {want!r}, got {have!r}")
    print(f"\nExtractor: {ex.model_version}   documents: {len(GOLD)}   discarded by validator: {discarded}\n")
    print(f"{'attribute':<15}{'precision':>10}{'correct':>9}{'wrong':>7}{'invented':>10}{'missed':>8}")
    for name in ATTRIBUTES:
        s = stats[name]
        shown = s["correct"] + s["wrong"] + s["invented"]
        prec = s["correct"] / shown if shown else 1.0
        print(f"{name:<15}{prec:>10.0%}{s['correct']:>9}{s['wrong']:>7}{s['invented']:>10}{s['missed']:>8}")


if __name__ == "__main__":
    main()
