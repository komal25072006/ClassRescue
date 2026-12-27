import sys
from pathlib import Path

# Allow importing from project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import apply_changes, generate_options, load_timetable_data, validate_timetable


def test_teacher_leave():
    """Test Case 1: Teacher leave ('Prof. Sharma is on leave')."""
    data = load_timetable_data()
    result = generate_options("Prof. Sharma is on leave", data)

    assert len(result["parsed"]["affected_entry_ids"]) == 3
    assert len(result["options"]) == 3

    best = result["options"][0]
    assert best["clash_free"] is True
    assert best["impact"]["changes_count"] == 3

    # Fairness check: at 09:00-10:00, Prof. Deshmukh has covered_count=0 (lower than Kulkarni's 2)
    first_change = next(c for c in best["changes"] if c["old_slot"] == "09:00-10:00")
    assert first_change["new_teacher"] == "Prof. Deshmukh"

    updated = apply_changes(data, best["changes"])
    errors = validate_timetable(updated["entries"], updated, unavailable_teachers=["Prof. Sharma"])
    assert errors == []


def test_lab_failure():
    """Test Case 2: Lab failure ('Lab 2 computers are down')."""
    data = load_timetable_data()
    result = generate_options("Lab 2 computers are down", data)

    assert len(result["parsed"]["affected_entry_ids"]) == 3
    best = result["options"][0]
    assert best["clash_free"] is True

    # All Lab 2 classes must move to Lab 1 (a lab room, not a regular classroom)
    for c in best["changes"]:
        assert c["new_room"] == "Lab 1"

    updated = apply_changes(data, best["changes"])
    errors = validate_timetable(updated["entries"], updated, unavailable_rooms=["Lab 2"])
    assert errors == []


def test_room_taken():
    """Test Case 3: Room taken ('Room 101 is needed for an event')."""
    data = load_timetable_data()
    result = generate_options("Room 101 is needed for an event", data)

    assert len(result["parsed"]["affected_entry_ids"]) == 4
    best = result["options"][0]
    assert best["clash_free"] is True

    # TY-CS-A has 55 students, so Room 103 (cap 50) must never be selected
    for c in best["changes"]:
        assert c["new_room"] != "Room 103"

    updated = apply_changes(data, best["changes"])
    errors = validate_timetable(updated["entries"], updated, unavailable_rooms=["Room 101"])
    assert errors == []


def test_multi_issue():
    """Bonus Test: Multi-issue ('Sharma on leave and Lab 2 is down') solved together without clashes."""
    data = load_timetable_data()
    result = generate_options("Sharma on leave and Lab 2 is down", data)

    assert len(result["parsed"]["affected_entry_ids"]) == 6
    best = result["options"][0]
    assert best["clash_free"] is True
    assert best["impact"]["changes_count"] == 6

    updated = apply_changes(data, best["changes"])
    errors = validate_timetable(
        updated["entries"],
        updated,
        unavailable_teachers=["Prof. Sharma"],
        unavailable_rooms=["Lab 2"],
    )
    assert errors == []
