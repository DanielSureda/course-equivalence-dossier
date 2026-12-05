"""The eight-attribute equivalence schema (A1) and the IF-12 extraction contract."""

# name -> kind. Scalar attributes can carry a conflict flag; text attributes list
# every source passage side by side and never conflict (FR-07, CH-16).
ATTRIBUTES = {
    "course_code": "scalar",
    "title": "text",
    "credits": "scalar",
    "contact_hours": "scalar",
    "level": "scalar",
    "topics": "text",
    "assessment": "text",
    "prerequisites": "text",
}

LABELS = {
    "course_code": "Course code",
    "title": "Title",
    "credits": "Credits",
    "contact_hours": "Contact hours",
    "level": "Level",
    "topics": "Topics",
    "assessment": "Assessment",
    "prerequisites": "Prerequisites",
}

CREDIT_UNITS = {"ECTS", "US credit hours"}

# Document types that are rules, not course descriptions: never sent to extraction.
RULE_TYPES = {"conversion_rule", "level_rule"}
COURSE_DOC_TYPES = {"syllabus", "catalog", "course_guide", "student_copy"}
