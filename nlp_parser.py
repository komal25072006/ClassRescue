"""Natural Language Processing & AI Disruption Parser with rule-based fallback."""

import json
import os
import re
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


def _normalize_hour(h: int) -> int:
    """Convert 12-hour college afternoon numbers (1..5) to 24h (13..17)."""
    if 1 <= h <= 6:
        return h + 12
    return h


def _extract_time_range(text: str) -> Tuple[int, int, bool]:
    """
    Extract (start_hour, end_hour, explicit_time_found) from natural English.
    College day spans 10 (10 AM) to 13 (1 PM).
    """
    lower = text.lower()

    # "between 11 and 1" or "from 10 to 12" or "11-12" or "11 to 1"
    m = re.search(
        r"(?:between|from)?\s*(\d{1,2})(?::00)?\s*(?:am|pm)?\s*(?:and|to|-|–)\s*(\d{1,2})(?::00)?\s*(?:am|pm)?",
        lower,
    )
    if m:
        s = _normalize_hour(int(m.group(1)))
        e = _normalize_hour(int(m.group(2)))
        if 10 <= s < e <= 13:
            return s, e, True

    # "after 11" / "from 11 onwards"
    m = re.search(r"(?:after|from)\s+(\d{1,2})(?::00)?\s*(?:am|pm)?", lower)
    if m:
        s = _normalize_hour(int(m.group(1)))
        if 10 <= s < 13:
            return s, 13, True

    # "before 12" / "until 12" / "till 12"
    m = re.search(r"(?:before|until|till)\s+(\d{1,2})(?::00)?\s*(?:am|pm)?", lower)
    if m:
        e = _normalize_hour(int(m.group(1)))
        if 10 < e <= 13:
            return 10, e, True

    # "at 11" / "for 11"
    m = re.search(r"(?:at|for|during)\s+(\d{1,2})(?::00)?\s*(?:am|pm)?", lower)
    if m:
        s = _normalize_hour(int(m.group(1)))
        if 10 <= s < 13:
            return s, s + 1, True

    # "today", "all day", "whole day", "full day"
    if any(k in lower for k in ("today", "all day", "whole day", "full day")):
        return 10, 13, True

    return 10, 13, False


def _extract_reason(text: str, resource_type: str) -> str:
    """Infer a concise human-readable disruption reason from text."""
    lower = text.lower()
    if any(k in lower for k in ("leave", "absent", "sick", "ill", "emergency", "medical")):
        return "Faculty on leave"
    if any(k in lower for k in ("not working", "broken", "damaged", "fault", "issue", "down", "power", "projector", "computer")):
        return "Equipment / facility failure"
    if any(k in lower for k in ("maintenance", "repair", "cleaning", "renovation")):
        return "Under maintenance"
    if any(k in lower for k in ("meeting", "seminar", "workshop", "event", "exam")):
        return "Occupied by another event"
    if any(k in lower for k in ("unavailable", "busy", "not available", "cancel")):
        return f"{resource_type.capitalize()} unavailable"
    return "Operational disruption"


def _try_ai_api(
    message: str, teachers: List[str], rooms: List[Dict[str, str]]
) -> Optional[Dict[str, Any]]:
    """
    Optionally call OpenAI or Gemini API if an API key is configured in environment.
    Returns parsed dict or None to fall back to rule-based NLP.
    """
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not openai_key:
        return None

    room_names = [r["name"] for r in rooms]
    prompt = (
        "You are a college timetable disruption parser. College hours are 10 to 13 (where 13 is 1 PM).\n"
        f"Known teachers: {teachers}\n"
        f"Known rooms/labs: {room_names}\n"
        f'Coordinator message: "{message}"\n'
        "Return ONLY valid JSON with keys: "
        "needs_clarification (bool), clarification_question (string), "
        "resource_type ('teacher'|'room'|'lab'|''), resource_name (string), "
        "reason (string), start_hour (int 10-12), end_hour (int 11-13)."
    )
    payload = json.dumps(
        {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {openai_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            content = body["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            parsed["parser_mode"] = "AI API (OpenAI)"
            return parsed
    except Exception:
        return None


def parse_disruption_message(
    message: str, teachers: List[str], rooms: List[Dict[str, str]]
) -> Dict[str, Any]:
    """
    Parse a natural-language disruption message into structured fields.
    If the message is unclear or missing key details, returns needs_clarification=True.
    """
    cleaned = (message or "").strip()
    if len(cleaned) < 4:
        return {
            "needs_clarification": True,
            "clarification_question": (
                "Your message is too short. Please specify which teacher, classroom, or lab is "
                "affected and the time window (e.g., 'Patil sir is on leave after 11')."
            ),
            "parser_mode": "Rule-based NLP",
        }

    # Try external AI API first if configured
    ai_result = _try_ai_api(cleaned, teachers, rooms)
    if ai_result is not None:
        return ai_result

    lower = cleaned.lower()

    # Detect mentioned teachers
    matched_teachers = [t for t in teachers if re.search(rf"\b{re.escape(t.lower())}\b", lower)]

    # Detect mentioned rooms/labs
    matched_rooms: List[Dict[str, str]] = []
    for r in rooms:
        r_name = r["name"].lower()
        # Match '302', 'room 302', 'lab 2', 'lab2'
        pattern = rf"\b{re.escape(r_name)}\b"
        alt_pattern = rf"\b{re.escape(r_name.replace(' ', ''))}\b"
        if re.search(pattern, lower) or re.search(alt_pattern, lower):
            matched_rooms.append(r)

    # Ambiguity checks
    if not matched_teachers and not matched_rooms:
        # Check if user mentioned generic words like "sir", "teacher", "room", "lab" without a name
        if any(w in lower for w in ("teacher", "faculty", "sir", "madam", "prof")):
            return {
                "needs_clarification": True,
                "clarification_question": (
                    f"Which faculty member is unavailable? Known teachers: {', '.join(teachers)}."
                ),
                "parser_mode": "Rule-based NLP",
            }
        if any(w in lower for w in ("room", "classroom", "lab", "laboratory")):
            all_rooms = ", ".join(r["name"] for r in rooms)
            return {
                "needs_clarification": True,
                "clarification_question": (
                    f"Which room or laboratory is affected? Known rooms/labs: {all_rooms}."
                ),
                "parser_mode": "Rule-based NLP",
            }
        return {
            "needs_clarification": True,
            "clarification_question": (
                "I could not identify a teacher, classroom, or lab in your message. "
                "Please include the name (e.g., 'Patil', 'Room 302', or 'Lab 2') and the issue."
            ),
            "parser_mode": "Rule-based NLP",
        }

    if len(matched_teachers) + len(matched_rooms) > 1:
        names = matched_teachers + [r["name"] for r in matched_rooms]
        return {
            "needs_clarification": True,
            "clarification_question": (
                f"Multiple resources detected ({', '.join(names)}). "
                "Please report one disruption at a time so each can be resolved accurately."
            ),
            "parser_mode": "Rule-based NLP",
        }

    start_hour, end_hour, explicit_time = _extract_time_range(cleaned)

    # Check for disruption intent keywords
    intent_words = (
        "leave", "unavailable", "not available", "absent", "sick", "busy",
        "not working", "broken", "down", "issue", "fault", "maintenance",
        "repair", "cancel", "unable", "off", "meeting", "problem", "damaged",
    )
    has_intent = any(w in lower for w in intent_words)

    if matched_teachers:
        name = matched_teachers[0]
        if not has_intent and not explicit_time:
            return {
                "needs_clarification": True,
                "clarification_question": (
                    f"What is the issue with {name} and during which hours (10–11, 11–12, or 12–1)?"
                ),
                "parser_mode": "Rule-based NLP",
            }
        reason = _extract_reason(cleaned, "teacher")
        return {
            "needs_clarification": False,
            "resource_type": "teacher",
            "resource_name": name,
            "reason": reason,
            "start_hour": start_hour,
            "end_hour": end_hour,
            "parser_mode": "Rule-based NLP",
        }

    room_obj = matched_rooms[0]
    rtype = "lab" if room_obj["room_type"] == "lab" else "room"
    if not has_intent and not explicit_time:
        return {
            "needs_clarification": True,
            "clarification_question": (
                f"Please clarify what happened to {room_obj['name']} and when it is unavailable."
            ),
            "parser_mode": "Rule-based NLP",
        }

    reason = _extract_reason(cleaned, rtype)
    return {
        "needs_clarification": False,
        "resource_type": rtype,
        "resource_name": room_obj["name"],
        "reason": reason,
        "start_hour": start_hour,
        "end_hour": end_hour,
        "parser_mode": "Rule-based NLP",
    }
