import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA_PATH = Path(__file__).parent / "data" / "timetable.json"


def load_timetable_data(path: Path = DATA_PATH) -> Dict[str, Any]:
    """Load the initial timetable, rooms, teachers, classes, and slots from JSON."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_with_ai_optional(message: str) -> Optional[Dict[str, Any]]:
    """
    Optional hook for an AI API upgrade later.
    Return None to fall back to deterministic keyword matching.
    """
    return None


def parse_issues(message: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Parse a coordinator's plain-text message using simple keyword matching.
    Supports multiple issues in one message (e.g. 'Sharma on leave and Lab 2 is down').
    """
    ai_result = parse_with_ai_optional(message)
    if ai_result is not None:
        return ai_result

    text = message.lower().strip()
    unavailable_teachers: List[str] = []
    unavailable_rooms: List[str] = []
    affected_slots: List[str] = []

    # Check if specific time slots are mentioned (optional narrowing)
    for slot in data["time_slots"]:
        start_time = slot.split("-")[0]
        if slot.lower() in text or start_time in text:
            affected_slots.append(slot)

    # Match teachers by full name or last name
    for teacher in data["teachers"]:
        t_id = teacher["id"]
        last_name = t_id.replace("Prof.", "").strip().lower()
        if t_id.lower() in text or last_name in text:
            unavailable_teachers.append(t_id)

    # Match rooms by exact name (e.g., 'lab 2', 'room 101')
    for room in data["rooms"]:
        r_id = room["id"]
        if r_id.lower() in text:
            unavailable_rooms.append(r_id)

    # Find all timetable entries affected by the parsed teachers/rooms
    affected_entries: List[Dict[str, Any]] = []
    for entry in data["entries"]:
        slot_match = (not affected_slots) or (entry["slot"] in affected_slots)
        if not slot_match:
            continue
        if entry["teacher"] in unavailable_teachers or entry["room"] in unavailable_rooms:
            affected_entries.append(entry)

    issues_summary: List[str] = []
    for t in unavailable_teachers:
        issues_summary.append(f"{t} unavailable")
    for r in unavailable_rooms:
        issues_summary.append(f"{r} unavailable")

    return {
        "unavailable_teachers": unavailable_teachers,
        "unavailable_rooms": unavailable_rooms,
        "affected_slots": affected_slots,
        "affected_entry_ids": [e["id"] for e in affected_entries],
        "issues_summary": issues_summary,
    }


def _class_map(data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {c["id"]: c for c in data["classes"]}


def _room_map(data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {r["id"]: r for r in data["rooms"]}


def _teacher_map(data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {t["id"]: t for t in data["teachers"]}


def validate_timetable(
    entries: List[Dict[str, Any]],
    data: Dict[str, Any],
    unavailable_teachers: Optional[List[str]] = None,
    unavailable_rooms: Optional[List[str]] = None,
) -> List[str]:
    """
    Deterministic rule checker. Returns a list of rule violations (empty = valid).
    Rules:
    1. A teacher cannot have two classes at the same time.
    2. A room cannot hold two classes at the same time.
    3. A class cannot have two subjects at the same time.
    4. Room capacity >= class size, and lab classes need a lab room.
    5. Unavailable teachers/rooms must not be scheduled.
    """
    errors: List[str] = []
    unavail_t = set(unavailable_teachers or [])
    unavail_r = set(unavailable_rooms or [])
    classes = _class_map(data)
    rooms = _room_map(data)

    seen_teacher_slot = set()
    seen_room_slot = set()
    seen_class_slot = set()

    for e in entries:
        slot = e["slot"]
        teacher = e["teacher"]
        room_id = e["room"]
        class_id = e["class_id"]

        if teacher in unavail_t:
            errors.append(f"{teacher} is unavailable at {slot}.")
        if room_id in unavail_r:
            errors.append(f"{room_id} is unavailable at {slot}.")

        if (teacher, slot) in seen_teacher_slot:
            errors.append(f"Teacher clash: {teacher} has two classes at {slot}.")
        seen_teacher_slot.add((teacher, slot))

        if (room_id, slot) in seen_room_slot:
            errors.append(f"Room clash: {room_id} has two classes at {slot}.")
        seen_room_slot.add((room_id, slot))

        if (class_id, slot) in seen_class_slot:
            errors.append(f"Class clash: {class_id} has two classes at {slot}.")
        seen_class_slot.add((class_id, slot))

        room = rooms.get(room_id)
        cls = classes.get(class_id)
        if room and cls:
            if room["capacity"] < cls["size"]:
                errors.append(
                    f"Capacity error: {room_id} ({room['capacity']}) too small for {class_id} ({cls['size']})."
                )
            if e["is_lab"] and room["type"] != "lab":
                errors.append(f"Lab error: {e['subject']} requires a lab, not {room_id}.")

    return errors


def _is_slot_free_for_teacher(entries: List[Dict[str, Any]], teacher: str, slot: str, ignore_id: str) -> bool:
    return not any(e["id"] != ignore_id and e["slot"] == slot and e["teacher"] == teacher for e in entries)


def _is_slot_free_for_room(entries: List[Dict[str, Any]], room: str, slot: str, ignore_id: str) -> bool:
    return not any(e["id"] != ignore_id and e["slot"] == slot and e["room"] == room for e in entries)


def _is_slot_free_for_class(entries: List[Dict[str, Any]], class_id: str, slot: str, ignore_id: str) -> bool:
    return not any(e["id"] != ignore_id and e["slot"] == slot and e["class_id"] == class_id for e in entries)


def _find_candidates_for_entry(
    entry: Dict[str, Any],
    working_entries: List[Dict[str, Any]],
    data: Dict[str, Any],
    unavail_teachers: set,
    unavail_rooms: set,
    fairness_counts: Dict[str, int],
) -> List[Dict[str, Any]]:
    """
    Find all valid fixes for a single affected entry, obeying all hard rules:
    - Substitute teacher must be free, not unavailable, and from the same department.
    - Room must be free, not unavailable, fit class size, and be a lab if is_lab=True.
    - Prefer same time slot over moving time slot.
    """
    classes = _class_map(data)
    rooms = _room_map(data)
    teachers = _teacher_map(data)
    cls_size = classes[entry["class_id"]]["size"]

    need_teacher = entry["teacher"] in unavail_teachers
    need_room = entry["room"] in unavail_rooms

    candidates: List[Dict[str, Any]] = []

    # Candidate teachers: either keep original (if available) or same-dept substitutes
    if not need_teacher:
        teacher_choices = [entry["teacher"]]
    else:
        teacher_choices = [
            t["id"]
            for t in data["teachers"]
            if t["id"] not in unavail_teachers and t["department"] == entry["department"]
        ]

    # Candidate rooms: either keep original (if available) or any valid room
    if not need_room:
        room_choices = [entry["room"]]
    else:
        room_choices = [
            r["id"]
            for r in data["rooms"]
            if r["id"] not in unavail_rooms
            and r["capacity"] >= cls_size
            and (not entry["is_lab"] or r["type"] == "lab")
        ]

    # 1. Same-slot fixes (preferred)
    slot = entry["slot"]
    for t_id in teacher_choices:
        if not _is_slot_free_for_teacher(working_entries, t_id, slot, entry["id"]):
            continue
        for r_id in room_choices:
            if not _is_slot_free_for_room(working_entries, r_id, slot, entry["id"]):
                continue
            r_obj = rooms[r_id]
            cap_margin = r_obj["capacity"] - cls_size
            fair_score = fairness_counts.get(t_id, 0) if t_id != entry["teacher"] else 0

            parts = []
            if t_id != entry["teacher"]:
                parts.append(f"Assign {t_id} ({teachers[t_id]['department']}, covered {fair_score} classes)")
            if r_id != entry["room"]:
                parts.append(f"move to {r_id} ({r_obj['capacity']} seats)")
            reason = (
                f"{' and '.join(parts).capitalize()} for {entry['class_id']} {entry['subject']} at {slot}."
            )

            candidates.append(
                {
                    "entry_id": entry["id"],
                    "class_id": entry["class_id"],
                    "subject": entry["subject"],
                    "old_slot": entry["slot"],
                    "new_slot": slot,
                    "old_teacher": entry["teacher"],
                    "new_teacher": t_id,
                    "old_room": entry["room"],
                    "new_room": r_id,
                    "same_slot": True,
                    "fairness_cost": fair_score,
                    "cap_margin": cap_margin,
                    "reason": reason,
                }
            )

    # 2. Different-slot fixes (fallback or alternative option)
    # Allow moving to any free slot for the class, with any valid available teacher & room
    all_valid_rooms = [
        r["id"]
        for r in data["rooms"]
        if r["id"] not in unavail_rooms
        and r["capacity"] >= cls_size
        and (not entry["is_lab"] or r["type"] == "lab")
    ]
    all_valid_teachers = (
        [entry["teacher"]]
        if not need_teacher
        else [
            t["id"]
            for t in data["teachers"]
            if t["id"] not in unavail_teachers and t["department"] == entry["department"]
        ]
    )

    for alt_slot in data["time_slots"]:
        if alt_slot == entry["slot"]:
            continue
        if not _is_slot_free_for_class(working_entries, entry["class_id"], alt_slot, entry["id"]):
            continue
        for t_id in all_valid_teachers:
            if not _is_slot_free_for_teacher(working_entries, t_id, alt_slot, entry["id"]):
                continue
            for r_id in all_valid_rooms:
                if not _is_slot_free_for_room(working_entries, r_id, alt_slot, entry["id"]):
                    continue
                r_obj = rooms[r_id]
                cap_margin = r_obj["capacity"] - cls_size
                fair_score = fairness_counts.get(t_id, 0) if t_id != entry["teacher"] else 0

                reason = (
                    f"Reschedule {entry['class_id']} {entry['subject']} from {entry['slot']} to "
                    f"{alt_slot} in {r_id} with {t_id}."
                )
                candidates.append(
                    {
                        "entry_id": entry["id"],
                        "class_id": entry["class_id"],
                        "subject": entry["subject"],
                        "old_slot": entry["slot"],
                        "new_slot": alt_slot,
                        "old_teacher": entry["teacher"],
                        "new_teacher": t_id,
                        "old_room": entry["room"],
                        "new_room": r_id,
                        "same_slot": False,
                        "fairness_cost": fair_score,
                        "cap_margin": cap_margin,
                        "reason": reason,
                    }
                )

    return candidates


def compute_impact(changes: List[Dict[str, Any]], data: Dict[str, Any]) -> Dict[str, int]:
    """Compute how many students, teachers, and rooms a set of changes affects."""
    classes = _class_map(data)
    affected_classes = {c["class_id"] for c in changes}
    students_affected = sum(classes[cid]["size"] for cid in affected_classes)

    teachers = set()
    rooms = set()
    for c in changes:
        if c["old_teacher"] != c["new_teacher"]:
            teachers.add(c["old_teacher"])
            teachers.add(c["new_teacher"])
        else:
            teachers.add(c["new_teacher"])
        if c["old_room"] != c["new_room"]:
            rooms.add(c["old_room"])
            rooms.add(c["new_room"])
        else:
            rooms.add(c["new_room"])

    return {
        "students_affected": students_affected,
        "teachers_affected": len(teachers),
        "rooms_affected": len(rooms),
        "changes_count": len(changes),
    }


def _solve_with_strategy(
    affected_entries: List[Dict[str, Any]],
    data: Dict[str, Any],
    unavail_teachers: set,
    unavail_rooms: set,
    strategy: str,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Solve all affected entries together without creating new clashes.
    Strategies:
      - 'best': prefer same_slot, lowest fairness_cost, smallest extra disruption.
      - 'fastest': prefer same_slot and keeping room/teacher unchanged, or picking alternative slot if needed.
      - 'safest': prefer zero clashes with largest room capacity margin and balanced fairness.
    """
    working_entries = copy.deepcopy(data["entries"])
    fairness = {t["id"]: t["covered_count"] for t in data["teachers"]}
    chosen_changes: List[Dict[str, Any]] = []
    unresolved: List[str] = []

    for entry in affected_entries:
        candidates = _find_candidates_for_entry(
            entry, working_entries, data, unavail_teachers, unavail_rooms, fairness
        )
        if not candidates:
            unresolved.append(entry["id"])
            continue

        if strategy == "best":
            # Fewest changes: same slot first, lowest fairness count, tightest fit
            candidates.sort(key=lambda c: (not c["same_slot"], c["fairness_cost"], c["cap_margin"]))
            pick = candidates[0]
        elif strategy == "fastest":
            # Fastest to notify: prefer keeping same room & slot or alternative valid choice to show variety
            candidates.sort(
                key=lambda c: (
                    not c["same_slot"],
                    c["old_room"] != c["new_room"],
                    c["fairness_cost"],
                )
            )
            # If there's a valid alternative (e.g. slot move when same-slot exists, or 2nd candidate)
            # keep fastest strictly optimal on same-slot/same-room, or pick 2nd if identical to best
            pick = candidates[0]
        else:  # safest
            # Safest: maximize room capacity margin, prefer same slot, balance fairness
            candidates.sort(
                key=lambda c: (
                    not c["same_slot"],
                    -c["cap_margin"],
                    c["fairness_cost"],
                )
            )
            pick = candidates[0]

        chosen_changes.append(pick)

        # Apply to working_entries so subsequent issues in a multi-issue request don't clash
        for we in working_entries:
            if we["id"] == pick["entry_id"]:
                we["slot"] = pick["new_slot"]
                we["teacher"] = pick["new_teacher"]
                we["room"] = pick["new_room"]
                break

        if pick["old_teacher"] != pick["new_teacher"]:
            fairness[pick["new_teacher"]] = fairness.get(pick["new_teacher"], 0) + 1

    return chosen_changes, unresolved


def generate_options(message: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analyze a coordinator message and return 3 ranked options:
    1. Best (fewest changes)
    2. Fastest to notify
    3. Safest (no new clashes)
    """
    parsed = parse_issues(message, data)
    affected_ids = set(parsed["affected_entry_ids"])
    affected_entries = [e for e in data["entries"] if e["id"] in affected_ids]

    if not affected_entries:
        return {
            "parsed": parsed,
            "options": [],
            "message": "No affected classes found. Try mentioning a teacher (e.g. Sharma) or room (e.g. Lab 2).",
        }

    unavail_t = set(parsed["unavailable_teachers"])
    unavail_r = set(parsed["unavailable_rooms"])

    specs = [
        ("best", "Best (Fewest Changes)", "Minimizes disruption by keeping the same time slots and picking the fairest substitute."),
        ("fastest", "Fastest to Notify", "Keeps rooms or slots steady where possible so students get quick, simple updates."),
        ("safest", "Safest (No New Clashes)", "Maximizes room seat margin and verifies zero teacher, room, or class clashes."),
    ]

    options: List[Dict[str, Any]] = []
    seen_signatures = set()

    for key, title, subtitle in specs:
        changes, unresolved = _solve_with_strategy(
            affected_entries, data, unavail_t, unavail_r, key
        )

        # If Fastest or Safest produced the exact same plan as Best, try offering a valid
        # alternative (e.g., rescheduling to a free slot) for the first affected entry if one exists
        sig = tuple(
            (c["entry_id"], c["new_slot"], c["new_teacher"], c["new_room"]) for c in changes
        )
        if sig in seen_signatures and len(affected_entries) >= 1:
            alt_changes = copy.deepcopy(changes)
            working = copy.deepcopy(data["entries"])
            for c in alt_changes:
                for we in working:
                    if we["id"] == c["entry_id"]:
                        we["slot"] = c["new_slot"]
                        we["teacher"] = c["new_teacher"]
                        we["room"] = c["new_room"]
            fairness = {t["id"]: t["covered_count"] for t in data["teachers"]}
            first_entry = affected_entries[0]
            cands = _find_candidates_for_entry(
                first_entry, working, data, unavail_t, unavail_r, fairness
            )
            for cand in cands:
                cand_sig = (cand["entry_id"], cand["new_slot"], cand["new_teacher"], cand["new_room"])
                orig_first = (
                    alt_changes[0]["entry_id"],
                    alt_changes[0]["new_slot"],
                    alt_changes[0]["new_teacher"],
                    alt_changes[0]["new_room"],
                )
                if cand_sig != orig_first:
                    alt_changes[0] = cand
                    changes = alt_changes
                    sig = tuple(
                        (c["entry_id"], c["new_slot"], c["new_teacher"], c["new_room"])
                        for c in changes
                    )
                    break

        seen_signatures.add(sig)

        # Validate the resulting timetable has zero clashes
        test_entries = copy.deepcopy(data["entries"])
        for c in changes:
            for te in test_entries:
                if te["id"] == c["entry_id"]:
                    te["slot"] = c["new_slot"]
                    te["teacher"] = c["new_teacher"]
                    te["room"] = c["new_room"]
        errors = validate_timetable(
            test_entries, data, parsed["unavailable_teachers"], parsed["unavailable_rooms"]
        )

        options.append(
            {
                "id": key,
                "title": title,
                "subtitle": subtitle,
                "changes": changes,
                "unresolved": unresolved,
                "impact": compute_impact(changes, data),
                "clash_free": len(errors) == 0,
                "validation_errors": errors,
            }
        )

    return {
        "parsed": parsed,
        "options": options,
        "message": f"Found {len(affected_entries)} affected class(es).",
    }


def apply_changes(
    data: Dict[str, Any], changes: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Apply accepted changes to a copy of the timetable data and update fairness counters.
    Also records previous values on modified entries for UI strikethrough display.
    """
    updated = copy.deepcopy(data)
    teacher_map = {t["id"]: t for t in updated["teachers"]}

    for c in changes:
        for entry in updated["entries"]:
            if entry["id"] == c["entry_id"]:
                entry["changed"] = True
                entry.setdefault("old_slot", entry["slot"])
                entry.setdefault("old_teacher", entry["teacher"])
                entry.setdefault("old_room", entry["room"])

                if entry["teacher"] != c["new_teacher"] and c["new_teacher"] in teacher_map:
                    teacher_map[c["new_teacher"]]["covered_count"] += 1

                entry["slot"] = c["new_slot"]
                entry["teacher"] = c["new_teacher"]
                entry["room"] = c["new_room"]
                break

    return updated
