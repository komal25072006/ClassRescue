"""Timetable conflict detection, smart replacement ranking, impact analysis, and notice generation."""

import copy
import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from database import TIME_SLOTS, format_slot


def validate_timetable_conflicts(
    entries: List[Dict[str, Any]],
    rooms_meta: Dict[str, Dict[str, Any]],
) -> Tuple[bool, List[str]]:
    """
    Hard backend validation of the 3 core timetable conflict rules + lab constraint:
    1. One teacher cannot teach two classes at the same time.
    2. One class cannot have two lectures at the same time.
    3. One room cannot be assigned to two classes at the same time.
    4. A laboratory session cannot be assigned to an ordinary classroom.
    """
    errors: List[str] = []
    teacher_slots: Dict[Tuple[int, int, str], str] = {}
    class_slots: Dict[Tuple[int, int, str], str] = {}
    room_slots: Dict[Tuple[int, int, str], str] = {}

    for e in entries:
        slot = (e["start_hour"], e["end_hour"])
        slot_lbl = format_slot(*slot)

        t_key = (*slot, e["faculty"])
        if t_key in teacher_slots:
            errors.append(
                f"Teacher conflict: {e['faculty']} is assigned to both "
                f"{teacher_slots[t_key]} and {e['class_name']} at {slot_lbl}."
            )
        else:
            teacher_slots[t_key] = e["class_name"]

        c_key = (*slot, e["class_name"])
        if c_key in class_slots:
            errors.append(
                f"Class conflict: {e['class_name']} has both "
                f"{class_slots[c_key]} and {e['subject']} at {slot_lbl}."
            )
        else:
            class_slots[c_key] = e["subject"]

        r_key = (*slot, e["room"])
        if r_key in room_slots:
            errors.append(
                f"Room conflict: {e['room']} is assigned to both "
                f"{room_slots[r_key]} and {e['class_name']} at {slot_lbl}."
            )
        else:
            room_slots[r_key] = e["class_name"]

        if e["session_type"] == "lab":
            room_info = rooms_meta.get(e["room"])
            if not room_info or room_info["room_type"] != "lab":
                errors.append(
                    f"Lab constraint violated: {e['class_name']} {e['subject']} "
                    f"cannot be assigned to ordinary classroom {e['room']}."
                )

    return len(errors) == 0, errors


def _get_disrupted_windows(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Return all active/resolved disruptions that block resources during specific hours."""
    rows = conn.execute(
        "SELECT resource_type, resource_name, start_hour, end_hour FROM disruptions WHERE status IN ('Active', 'Resolved')"
    ).fetchall()
    return [dict(r) for r in rows]


def _is_resource_disrupted(
    resource_type: str,
    resource_name: str,
    start_hour: int,
    end_hour: int,
    disrupted_windows: List[Dict[str, Any]],
) -> bool:
    """Check whether a teacher/room/lab is unavailable during [start_hour, end_hour]."""
    for d in disrupted_windows:
        d_type = "room" if d["resource_type"] in ("room", "lab") else "teacher"
        r_type = "room" if resource_type in ("room", "lab") else "teacher"
        if d_type == r_type and d["resource_name"] == resource_name:
            if d["start_hour"] < end_hour and d["end_hour"] > start_hour:
                return True
    return False


def _slot_in_list(start_hour: int, end_hour: int, slots: List[List[int]]) -> bool:
    """Check if [start_hour, end_hour] is explicitly listed in declared free slots."""
    return any(s[0] == start_hour and s[1] == end_hour for s in slots)


def is_teacher_available(
    teacher: Dict[str, Any],
    start_hour: int,
    end_hour: int,
    working_timetable: List[Dict[str, Any]],
    original_timetable: List[Dict[str, Any]],
    disrupted_windows: List[Dict[str, Any]],
) -> bool:
    """
    A teacher is available at [start_hour, end_hour] iff:
    1. Not disrupted during that slot.
    2. Not currently scheduled in working_timetable during that slot.
    3. Explicitly free in declared free_slots OR originally scheduled at that slot.
    """
    name = teacher["name"]
    if _is_resource_disrupted("teacher", name, start_hour, end_hour, disrupted_windows):
        return False

    for e in working_timetable:
        if e["faculty"] == name and e["start_hour"] < end_hour and e["end_hour"] > start_hour:
            return False

    declared_free = json.loads(teacher["free_slots"])
    if _slot_in_list(start_hour, end_hour, declared_free):
        return True

    # If the teacher was originally scheduled at this exact slot (e.g. freed by room change),
    # they are available for their own rescheduled/relocated class in that slot.
    for o in original_timetable:
        if o["faculty"] == name and o["start_hour"] == start_hour and o["end_hour"] == end_hour:
            return True

    return False


def is_room_available(
    room: Dict[str, Any],
    start_hour: int,
    end_hour: int,
    working_timetable: List[Dict[str, Any]],
    original_timetable: List[Dict[str, Any]],
    disrupted_windows: List[Dict[str, Any]],
) -> bool:
    """
    A room/lab is available at [start_hour, end_hour] iff:
    1. Not disrupted during that slot.
    2. Not currently occupied in working_timetable during that slot.
    3. Explicitly free in declared free_slots OR originally used at that slot (now freed).
    """
    name = room["name"]
    if _is_resource_disrupted(room["room_type"], name, start_hour, end_hour, disrupted_windows):
        return False

    for e in working_timetable:
        if e["room"] == name and e["start_hour"] < end_hour and e["end_hour"] > start_hour:
            return False

    declared_free = json.loads(room["free_slots"])
    if _slot_in_list(start_hour, end_hour, declared_free):
        return True

    for o in original_timetable:
        if o["room"] == name and o["start_hour"] == start_hour and o["end_hour"] == end_hour:
            return True

    return False


def is_class_available(
    class_name: str,
    start_hour: int,
    end_hour: int,
    working_timetable: List[Dict[str, Any]],
) -> bool:
    """Check that the student batch has no other lecture/lab at [start_hour, end_hour]."""
    for e in working_timetable:
        if e["class_name"] == class_name and e["start_hour"] < end_hour and e["end_hour"] > start_hour:
            return False
    return True


def find_affected_entries(
    timetable: List[Dict[str, Any]],
    resource_type: str,
    resource_name: str,
    start_hour: int,
    end_hour: int,
) -> List[Dict[str, Any]]:
    """Return all timetable entries impacted by the given disruption."""
    affected = []
    for e in timetable:
        overlaps = e["start_hour"] < end_hour and e["end_hour"] > start_hour
        if not overlaps:
            continue
        if resource_type == "teacher" and e["faculty"] == resource_name:
            affected.append(e)
        elif resource_type in ("room", "lab") and e["room"] == resource_name:
            affected.append(e)
    return affected


def compute_impact_analysis(
    affected_entries: List[Dict[str, Any]],
    classes_meta: Dict[str, int],
) -> Dict[str, int]:
    """Compute counts of affected lectures, classes, teachers, rooms, and students."""
    distinct_classes = {e["class_name"] for e in affected_entries}
    distinct_teachers = {e["faculty"] for e in affected_entries}
    distinct_rooms = {e["room"] for e in affected_entries}
    total_students = sum(classes_meta.get(c, 60) for c in distinct_classes)
    return {
        "affected_lectures": len(affected_entries),
        "affected_classes": len(distinct_classes),
        "affected_teachers": len(distinct_teachers),
        "affected_rooms": len(distinct_rooms),
        "affected_students": total_students,
    }


def _generate_candidates_for_entry(
    entry: Dict[str, Any],
    disruption_type: str,
    working_timetable: List[Dict[str, Any]],
    original_timetable: List[Dict[str, Any]],
    teachers: List[Dict[str, Any]],
    rooms: List[Dict[str, Any]],
    rooms_meta: Dict[str, Dict[str, Any]],
    disrupted_windows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Generate and rank all conflict-free replacement candidates for a single affected entry.
    Tries same-slot replacements first (minimal schedule change), then time-slot rescheduling.
    """
    candidates: List[Dict[str, Any]] = []
    # Remove the affected entry itself from working_timetable while evaluating placements
    others = [e for e in working_timetable if e["id"] != entry["id"]]

    def try_candidate(
        new_start: int,
        new_end: int,
        new_faculty: str,
        new_room: str,
        score: int,
        reason: str,
        strategy: str,
    ) -> None:
        proposed = copy.deepcopy(entry)
        proposed["start_hour"] = new_start
        proposed["end_hour"] = new_end
        proposed["faculty"] = new_faculty
        proposed["room"] = new_room
        proposed["status"] = "Modified"
        proposed["is_changed"] = 1

        test_schedule = others + [proposed]
        ok, _ = validate_timetable_conflicts(test_schedule, rooms_meta)
        if ok:
            candidates.append(
                {
                    "entry_id": entry["id"],
                    "class_name": entry["class_name"],
                    "subject": entry["subject"],
                    "session_type": entry["session_type"],
                    "original_time": format_slot(entry["start_hour"], entry["end_hour"]),
                    "original_faculty": entry["faculty"],
                    "original_room": entry["room"],
                    "new_start_hour": new_start,
                    "new_end_hour": new_end,
                    "new_time": format_slot(new_start, new_end),
                    "new_faculty": new_faculty,
                    "new_room": new_room,
                    "score": score,
                    "reason": reason,
                    "strategy": strategy,
                }
            )

    s0, e0 = entry["start_hour"], entry["end_hour"]
    need_lab = entry["session_type"] == "lab"

    # 1. Same-slot replacement (minimal change)
    if disruption_type == "teacher":
        # Keep same time & room if room is not disrupted
        room_obj = rooms_meta.get(entry["room"])
        room_ok = room_obj is not None and not _is_resource_disrupted(
            room_obj["room_type"], entry["room"], s0, e0, disrupted_windows
        )
        if room_ok:
            for t in teachers:
                if t["name"] == entry["faculty"]:
                    continue
                if is_teacher_available(t, s0, e0, others, original_timetable, disrupted_windows):
                    subjects = [sub.strip().lower() for sub in t["subjects"].split(",")]
                    subj_match = entry["subject"].lower() in subjects
                    current_load = sum(1 for e in others if e["faculty"] == t["name"])
                    load_bonus = max(0, 6 - current_load * 3)
                    score = (90 if subj_match else 70) + load_bonus
                    reason = (
                        f"Subject match ({entry['subject']}), free during {format_slot(s0, e0)}, "
                        f"preserves {entry['room']} and original timing (current load: {current_load})."
                        if subj_match
                        else f"Available during {format_slot(s0, e0)}, preserves {entry['room']} and timing (backup faculty)."
                    )
                    try_candidate(s0, e0, t["name"], entry["room"], score, reason, "Same-Slot Faculty Swap")

    else:
        # Room/Lab disruption: keep same time & faculty if faculty is not disrupted
        faculty_ok = not _is_resource_disrupted("teacher", entry["faculty"], s0, e0, disrupted_windows)
        if faculty_ok:
            for r in rooms:
                if r["name"] == entry["room"]:
                    continue
                if need_lab and r["room_type"] != "lab":
                    continue
                if not need_lab and r["room_type"] == "lab":
                    continue
                if is_room_available(r, s0, e0, others, original_timetable, disrupted_windows):
                    score = 95
                    reason = (
                        f"{r['name']} ({r['room_type']}) is free during {format_slot(s0, e0)}; "
                        f"keeps original faculty ({entry['faculty']}) and timing."
                    )
                    try_candidate(s0, e0, entry["faculty"], r["name"], score, reason, "Same-Slot Room Swap")

    # 2. Time-slot rescheduling (when same-slot isn't possible or as lower-ranked alternatives)
    for ns, ne, lbl in TIME_SLOTS:
        if ns == s0 and ne == e0:
            continue
        if not is_class_available(entry["class_name"], ns, ne, others):
            continue

        # Candidate rooms in this new slot
        valid_rooms = []
        for r in rooms:
            if need_lab and r["room_type"] != "lab":
                continue
            if not need_lab and r["room_type"] == "lab":
                continue
            if is_room_available(r, ns, ne, others, original_timetable, disrupted_windows):
                valid_rooms.append(r)

        if not valid_rooms:
            continue

        # Candidate teachers in this new slot (prefer original teacher)
        for r in valid_rooms:
            # Prefer original teacher if available
            orig_t = next((t for t in teachers if t["name"] == entry["faculty"]), None)
            if orig_t and is_teacher_available(orig_t, ns, ne, others, original_timetable, disrupted_windows):
                score = 80
                reason = (
                    f"Rescheduled to {lbl} in {r['name']}; {entry['faculty']} and {entry['class_name']} "
                    f"are both free, preserving original faculty."
                )
                try_candidate(ns, ne, orig_t["name"], r["name"], score, reason, "Time-Slot Reschedule")
                continue

            for t in teachers:
                if t["name"] == entry["faculty"]:
                    continue
                if is_teacher_available(t, ns, ne, others, original_timetable, disrupted_windows):
                    subjects = [sub.strip().lower() for sub in t["subjects"].split(",")]
                    subj_match = entry["subject"].lower() in subjects
                    score = 68 if subj_match else 55
                    reason = (
                        f"Rescheduled to {lbl} in {r['name']} with {t['name']} "
                        f"({'subject match' if subj_match else 'available backup'})."
                    )
                    try_candidate(ns, ne, t["name"], r["name"], score, reason, "Time-Slot + Faculty Reschedule")

    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def build_notice_text(change: Dict[str, Any]) -> str:
    """Generate a student-facing notice for a timetable modification."""
    time_changed = change["original_time"] != change["new_time"]
    faculty_changed = change["original_faculty"] != change["new_faculty"]
    room_changed = change["original_room"] != change["new_room"]

    parts = []
    if time_changed:
        parts.append(f"timing has been changed to {change['new_time']}")
    if room_changed:
        parts.append(f"venue is shifted to {change['new_room']}")
    if faculty_changed:
        parts.append(f"faculty is updated to Prof. {change['new_faculty']}")

    detail = ", ".join(parts) if parts else "schedule has been updated"
    return (
        f"Notice: {change['class_name']} {change['subject']} {detail} "
        f"({change['new_time']}, {change['new_room']}, Prof. {change['new_faculty']}). "
        f"Please follow the updated timetable."
    )


def analyze_disruption(
    conn: sqlite3.Connection,
    resource_type: str,
    resource_name: str,
    start_hour: int,
    end_hour: int,
) -> Dict[str, Any]:
    """
    Analyze a parsed disruption against the latest timetable in SQLite.
    Returns affected entries, impact analysis, ranked replacement options per entry,
    a conflict-free combined plan (or clear no-solution explanation), and generated notices.
    """
    current_tt = [
        dict(r)
        for r in conn.execute("SELECT * FROM timetable ORDER BY start_hour, class_name").fetchall()
    ]
    original_tt = [
        dict(r)
        for r in conn.execute("SELECT * FROM original_timetable ORDER BY start_hour, class_name").fetchall()
    ]
    teachers = [dict(r) for r in conn.execute("SELECT * FROM teachers").fetchall()]
    rooms = [dict(r) for r in conn.execute("SELECT * FROM rooms").fetchall()]
    rooms_meta = {r["name"]: r for r in rooms}
    classes_meta = {
        r["name"]: r["student_count"]
        for r in conn.execute("SELECT name, student_count FROM classes").fetchall()
    }

    disrupted_windows = _get_disrupted_windows(conn)
    # Include the new disruption being analyzed so we don't suggest the disrupted resource
    disrupted_windows.append(
        {
            "resource_type": resource_type,
            "resource_name": resource_name,
            "start_hour": start_hour,
            "end_hour": end_hour,
        }
    )

    affected = find_affected_entries(current_tt, resource_type, resource_name, start_hour, end_hour)
    impact = compute_impact_analysis(affected, classes_meta)

    if not affected:
        return {
            "has_affected": False,
            "affected_entries": [],
            "impact": impact,
            "solutions": [],
            "no_solution": False,
            "no_solution_reason": "",
            "notices": [],
        }

    # Solve sequentially on a working copy so multiple affected entries never conflict with each other
    working_tt = copy.deepcopy(current_tt)
    solutions: List[Dict[str, Any]] = []
    unresolvable: List[str] = []

    for entry in affected:
        candidates = _generate_candidates_for_entry(
            entry=entry,
            disruption_type="teacher" if resource_type == "teacher" else "room",
            working_timetable=working_tt,
            original_timetable=original_tt,
            teachers=teachers,
            rooms=rooms,
            rooms_meta=rooms_meta,
            disrupted_windows=disrupted_windows,
        )
        if not candidates:
            slot_lbl = format_slot(entry["start_hour"], entry["end_hour"])
            if entry["session_type"] == "lab":
                unresolvable.append(
                    f"No available laboratory (e.g., Lab 1 or Lab 2) and conflict-free slot found for "
                    f"{entry['class_name']} {entry['subject']} ({slot_lbl}). Ordinary classrooms cannot be assigned to lab sessions."
                )
            else:
                unresolvable.append(
                    f"No conflict-free replacement teacher or classroom available for "
                    f"{entry['class_name']} {entry['subject']} ({slot_lbl})."
                )
            solutions.append(
                {
                    "entry_id": entry["id"],
                    "entry": entry,
                    "candidates": [],
                    "selected": None,
                }
            )
        else:
            best = candidates[0]
            # Apply best choice to working_tt before solving the next affected entry
            for w in working_tt:
                if w["id"] == entry["id"]:
                    w["start_hour"] = best["new_start_hour"]
                    w["end_hour"] = best["new_end_hour"]
                    w["faculty"] = best["new_faculty"]
                    w["room"] = best["new_room"]
                    w["status"] = "Modified"
                    w["is_changed"] = 1
                    break
            solutions.append(
                {
                    "entry_id": entry["id"],
                    "entry": entry,
                    "candidates": candidates,
                    "selected": best,
                }
            )

    no_solution = len(unresolvable) > 0
    notices = [
        build_notice_text(sol["selected"])
        for sol in solutions
        if sol["selected"] is not None
    ]

    return {
        "has_affected": True,
        "affected_entries": [
            {**e, "time_label": format_slot(e["start_hour"], e["end_hour"])}
            for e in affected
        ],
        "impact": impact,
        "solutions": solutions,
        "no_solution": no_solution,
        "no_solution_reason": " ".join(unresolvable),
        "notices": notices,
        "simulated_timetable": [
            {**w, "time_label": format_slot(w["start_hour"], w["end_hour"])}
            for w in sorted(working_tt, key=lambda x: (x["start_hour"], x["class_name"]))
        ],
    }
