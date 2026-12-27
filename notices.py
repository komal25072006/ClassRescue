from typing import Any, Dict, List


def _format_change_en(c: Dict[str, Any]) -> str:
    """Format a single change concisely in English."""
    parts = []
    if c["old_slot"] != c["new_slot"]:
        parts.append(f"time {c['new_slot']}")
    if c["old_room"] != c["new_room"]:
        parts.append(f"room {c['new_room']}")
    if c["old_teacher"] != c["new_teacher"]:
        parts.append(f"by {c['new_teacher']}")
    detail = ", ".join(parts) if parts else "no change"
    return f"{c['class_id']} {c['subject']} ({c['old_slot']}): {detail}"


def _format_change_hi(c: Dict[str, Any]) -> str:
    """Format a single change concisely in Hindi."""
    parts = []
    if c["old_slot"] != c["new_slot"]:
        parts.append(f"समय {c['new_slot']}")
    if c["old_room"] != c["new_room"]:
        parts.append(f"कक्ष {c['new_room']}")
    if c["old_teacher"] != c["new_teacher"]:
        parts.append(f"शिक्षक {c['new_teacher']}")
    detail = ", ".join(parts) if parts else "कोई बदलाव नहीं"
    return f"{c['class_id']} {c['subject']} ({c['old_slot']}): {detail}"


def _format_change_mr(c: Dict[str, Any]) -> str:
    """Format a single change concisely in Marathi."""
    parts = []
    if c["old_slot"] != c["new_slot"]:
        parts.append(f"वेळ {c['new_slot']}")
    if c["old_room"] != c["new_room"]:
        parts.append(f"खोली {c['new_room']}")
    if c["old_teacher"] != c["new_teacher"]:
        parts.append(f"शिक्षक {c['new_teacher']}")
    detail = ", ".join(parts) if parts else "बदल नाही"
    return f"{c['class_id']} {c['subject']} ({c['old_slot']}): {detail}"


def _pack_into_three_lines(header: str, items: List[str], footer: str) -> str:
    """
    Pack header + items + footer into at most 3 lines so student notices
    always obey the maximum-3-lines rule.
    """
    if not items:
        return header
    if len(items) == 1:
        lines = [header, items[0], footer]
    else:
        mid = (len(items) + 1) // 2
        line2 = "; ".join(items[:mid])
        line3 = "; ".join(items[mid:])
        lines = [header, line2, line3]
    return "\n".join(lines[:3])


def generate_notices(changes: List[Dict[str, Any]]) -> Dict[str, str]:
    """
    Generate short (max 3 lines) copyable student notices in:
    - English
    - Hindi
    - Marathi
    - WhatsApp-style
    """
    if not changes:
        return {
            "english": "No timetable changes applied.",
            "hindi": "समय-सारणी में कोई बदलाव नहीं किया गया।",
            "marathi": "वेळापत्रकात कोणताही बदल केलेला नाही.",
            "whatsapp": "*ClassRescue:* No timetable changes right now.",
        }

    en_items = [_format_change_en(c) for c in changes]
    hi_items = [_format_change_hi(c) for c in changes]
    mr_items = [_format_change_mr(c) for c in changes]

    english = _pack_into_three_lines(
        "Timetable Update (Today):",
        en_items,
        "Please reach the updated room/slot on time.",
    )
    hindi = _pack_into_three_lines(
        "आज की कक्षा सूचना (बदलाव):",
        hi_items,
        "कृपया समय पर नए कक्ष में पहुँचें।",
    )
    marathi = _pack_into_three_lines(
        "आजचे वेळापत्रक बदल:",
        mr_items,
        "कृपया वेळेवर नवीन खोलीत हजर राहा.",
    )
    whatsapp = _pack_into_three_lines(
        "📢 *ClassRescue Alert — Today's Update*",
        [f"• {item}" for item in en_items],
        "✅ _Please check your room/teacher before class._",
    )

    return {
        "english": english,
        "hindi": hindi,
        "marathi": marathi,
        "whatsapp": whatsapp,
    }
