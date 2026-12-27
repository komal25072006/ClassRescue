import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("CLASSRESCUE_DB_PATH", os.path.join(BASE_DIR, "classrescue.db"))

# Optional external AI API keys for enhanced NLP parsing.
# When unset or unreachable, ClassRescue automatically uses its built-in rule-based NLP engine.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

# Default college day time slots (24-hour integer start -> end)
DEFAULT_TIME_SLOTS = [
    (10, 11),
    (11, 12),
    (12, 13),
]

ALL_CONFIGURABLE_SLOTS = [
    (9, 10),
    (10, 11),
    (11, 12),
    (12, 13),
    (13, 14),
    (14, 15),
    (15, 16),
    (16, 17),
]


def format_hour_short(hour: int) -> str:
    """Format 24h integer hour into short timetable label (e.g. 10 -> '10', 13 -> '1')."""
    if hour == 12:
        return "12"
    if hour > 12:
        return str(hour - 12)
    return str(hour)


def format_hour_12h(hour: int) -> str:
    """Format 24h integer hour into 12-hour clock label (e.g. 11 -> '11:00 AM', 13 -> '1:00 PM')."""
    if hour == 0:
        return "12:00 AM"
    if hour < 12:
        return f"{hour}:00 AM"
    if hour == 12:
        return "12:00 PM"
    return f"{hour - 12}:00 PM"


def format_slot_short(start: int, end: int) -> str:
    return f"{format_hour_short(start)}–{format_hour_short(end)}"


def format_slot_full(start: int, end: int) -> str:
    return f"{format_hour_12h(start)} – {format_hour_12h(end)}"
