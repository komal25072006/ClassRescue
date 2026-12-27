import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import DB_PATH


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_db(db_path: Optional[str] = None) -> None:
    """Create database schema and seed initial sample data if empty."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS teachers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                department TEXT NOT NULL DEFAULT 'Computer Engineering',
                expertise_subjects TEXT NOT NULL DEFAULT '[]',
                free_periods TEXT NOT NULL DEFAULT '[]',
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                room_type TEXT NOT NULL CHECK(room_type IN ('Classroom', 'Lab')),
                capacity INTEGER NOT NULL DEFAULT 60,
                free_periods TEXT NOT NULL DEFAULT '[]',
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS classes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                student_count INTEGER NOT NULL DEFAULT 60,
                department TEXT NOT NULL DEFAULT 'Computer Engineering'
            );

            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                subject_type TEXT NOT NULL CHECK(subject_type IN ('Lecture', 'Lab')) DEFAULT 'Lecture',
                requires_lab INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS timetable (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                day_label TEXT NOT NULL DEFAULT 'Today',
                slot_start INTEGER NOT NULL,
                slot_end INTEGER NOT NULL,
                class_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                room_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'Normal',
                original_slot_start INTEGER NOT NULL,
                original_slot_end INTEGER NOT NULL,
                original_teacher_id INTEGER NOT NULL,
                original_room_id INTEGER NOT NULL,
                last_disruption_id INTEGER,
                updated_at TEXT,
                FOREIGN KEY (class_id) REFERENCES classes(id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                FOREIGN KEY (teacher_id) REFERENCES teachers(id),
                FOREIGN KEY (room_id) REFERENCES rooms(id)
            );

            CREATE TABLE IF NOT EXISTS original_timetable (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timetable_id INTEGER NOT NULL UNIQUE,
                slot_start INTEGER NOT NULL,
                slot_end INTEGER NOT NULL,
                class_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                room_id INTEGER NOT NULL,
                FOREIGN KEY (class_id) REFERENCES classes(id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                FOREIGN KEY (teacher_id) REFERENCES teachers(id),
                FOREIGN KEY (room_id) REFERENCES rooms(id)
            );

            CREATE TABLE IF NOT EXISTS disruptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message TEXT NOT NULL,
                resource_type TEXT,
                resource_name TEXT,
                resource_id INTEGER,
                start_hour INTEGER,
                end_hour INTEGER,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'Active',
                affected_count INTEGER NOT NULL DEFAULT 0,
                resolution_summary TEXT,
                created_at TEXT NOT NULL,
                resolved_at TEXT
            );

            CREATE TABLE IF NOT EXISTS timetable_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                disruption_id INTEGER,
                action_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                is_undone INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                disruption_id INTEGER,
                class_name TEXT NOT NULL,
                subject_name TEXT NOT NULL,
                original_schedule TEXT NOT NULL,
                updated_schedule TEXT NOT NULL,
                new_teacher TEXT NOT NULL,
                new_room TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )

        # Seed default settings
        defaults = {
            "college_name": "National Institute of Engineering & Technology",
            "ai_mode": "auto",
            "active_day": "Today",
            "coordinator_name": "Timetable Coordinator",
        }
        for k, v in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v)
            )

        # Seed sample data only if timetable is empty
        count = conn.execute("SELECT COUNT(*) FROM timetable").fetchone()[0]
        if count == 0:
            seed_sample_data(conn)

        conn.commit()
    finally:
        conn.close()


def seed_sample_data(conn: sqlite3.Connection) -> None:
    """
    Seed the exact sample data specified for ClassRescue.

    Timetable:
      10–11 | SY-A | DSA      | Patil    | 301
      11–12 | SY-A | DBMS Lab | Kulkarni | Lab 2
      11–12 | SY-B | DSA      | Patil    | 302
      12–1  | SY-B | Maths    | Joshi    | 302

    Declared free-resource availability (NO other availability assumed):
      Joshi    : 10–12 -> [[10,11],[11,12]]
      Deshmukh : 11–1  -> [[11,12],[12,13]]
      Kulkarni : 12–1  -> [[12,13]]
      Room 303 : 10–1  -> [[10,11],[11,12],[12,13]]
      Lab 1    : 12–1  -> [[12,13]]
    """
    conn.execute("DELETE FROM notifications")
    conn.execute("DELETE FROM timetable_history")
    conn.execute("DELETE FROM disruptions")
    conn.execute("DELETE FROM original_timetable")
    conn.execute("DELETE FROM timetable")
    conn.execute("DELETE FROM subjects")
    conn.execute("DELETE FROM classes")
    conn.execute("DELETE FROM rooms")
    conn.execute("DELETE FROM teachers")

    teachers = [
        ("Patil", "Computer Engineering", json.dumps(["DSA"]), json.dumps([])),
        (
            "Kulkarni",
            "Computer Engineering",
            json.dumps(["DBMS Lab", "DBMS"]),
            json.dumps([[12, 13]]),
        ),
        (
            "Joshi",
            "Applied Sciences",
            json.dumps(["Maths"]),
            json.dumps([[10, 11], [11, 12]]),
        ),
        (
            "Deshmukh",
            "Computer Engineering",
            json.dumps(["DSA", "DBMS Lab", "DBMS"]),
            json.dumps([[11, 12], [12, 13]]),
        ),
    ]
    conn.executemany(
        """
        INSERT INTO teachers (name, department, expertise_subjects, free_periods, active)
        VALUES (?, ?, ?, ?, 1)
        """,
        teachers,
    )

    rooms = [
        ("301", "Classroom", 60, json.dumps([])),
        ("302", "Classroom", 60, json.dumps([])),
        ("303", "Classroom", 60, json.dumps([[10, 11], [11, 12], [12, 13]])),
        ("Lab 1", "Lab", 35, json.dumps([[12, 13]])),
        ("Lab 2", "Lab", 35, json.dumps([])),
    ]
    conn.executemany(
        """
        INSERT INTO rooms (name, room_type, capacity, free_periods, active)
        VALUES (?, ?, ?, ?, 1)
        """,
        rooms,
    )

    classes = [
        ("SY-A", 60, "Computer Engineering"),
        ("SY-B", 58, "Computer Engineering"),
    ]
    conn.executemany(
        "INSERT INTO classes (name, student_count, department) VALUES (?, ?, ?)",
        classes,
    )

    subjects = [
        ("DSA", "Lecture", 0),
        ("DBMS Lab", "Lab", 1),
        ("Maths", "Lecture", 0),
    ]
    conn.executemany(
        "INSERT INTO subjects (name, subject_type, requires_lab) VALUES (?, ?, ?)",
        subjects,
    )

    t_map = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM teachers")}
    r_map = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM rooms")}
    c_map = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM classes")}
    s_map = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM subjects")}

    entries = [
        (10, 11, c_map["SY-A"], s_map["DSA"], t_map["Patil"], r_map["301"]),
        (11, 12, c_map["SY-A"], s_map["DBMS Lab"], t_map["Kulkarni"], r_map["Lab 2"]),
        (11, 12, c_map["SY-B"], s_map["DSA"], t_map["Patil"], r_map["302"]),
        (12, 13, c_map["SY-B"], s_map["Maths"], t_map["Joshi"], r_map["302"]),
    ]

    now = _now_iso()
    for start, end, cid, sid, tid, rid in entries:
        cur = conn.execute(
            """
            INSERT INTO timetable (
                day_label, slot_start, slot_end, class_id, subject_id, teacher_id, room_id,
                status, original_slot_start, original_slot_end, original_teacher_id, original_room_id,
                last_disruption_id, updated_at
            ) VALUES ('Today', ?, ?, ?, ?, ?, ?, 'Normal', ?, ?, ?, ?, NULL, ?)
            """,
            (start, end, cid, sid, tid, rid, start, end, tid, rid, now),
        )
        tt_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO original_timetable (
                timetable_id, slot_start, slot_end, class_id, subject_id, teacher_id, room_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (tt_id, start, end, cid, sid, tid, rid),
        )


def reset_database(db_path: Optional[str] = None) -> None:
    """Reset timetable, disruptions, history, and notifications back to initial seed state."""
    conn = get_connection(db_path)
    try:
        seed_sample_data(conn)
        conn.commit()
    finally:
        conn.close()


def fetch_timetable_rows(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Return enriched timetable entries joined with class, subject, teacher, and room names."""
    rows = conn.execute(
        """
        SELECT
            tt.id,
            tt.day_label,
            tt.slot_start,
            tt.slot_end,
            tt.class_id,
            c.name AS class_name,
            c.student_count,
            tt.subject_id,
            s.name AS subject_name,
            s.subject_type,
            s.requires_lab,
            tt.teacher_id,
            t.name AS teacher_name,
            tt.room_id,
            r.name AS room_name,
            r.room_type,
            tt.status,
            tt.original_slot_start,
            tt.original_slot_end,
            tt.original_teacher_id,
            ot.name AS original_teacher_name,
            tt.original_room_id,
            orr.name AS original_room_name,
            tt.last_disruption_id,
            tt.updated_at
        FROM timetable tt
        JOIN classes c ON tt.class_id = c.id
        JOIN subjects s ON tt.subject_id = s.id
        JOIN teachers t ON tt.teacher_id = t.id
        JOIN rooms r ON tt.room_id = r.id
        JOIN teachers ot ON tt.original_teacher_id = ot.id
        JOIN rooms orr ON tt.original_room_id = orr.id
        ORDER BY tt.slot_start ASC, c.name ASC, s.name ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_original_timetable_rows(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT
            o.timetable_id AS id,
            o.slot_start,
            o.slot_end,
            o.class_id,
            c.name AS class_name,
            o.subject_id,
            s.name AS subject_name,
            s.requires_lab,
            o.teacher_id,
            t.name AS teacher_name,
            o.room_id,
            r.name AS room_name,
            r.room_type
        FROM original_timetable o
        JOIN classes c ON o.class_id = c.id
        JOIN subjects s ON o.subject_id = s.id
        JOIN teachers t ON o.teacher_id = t.id
        JOIN rooms r ON o.room_id = r.id
        ORDER BY o.slot_start ASC, c.name ASC, s.name ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_teachers(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM teachers ORDER BY name ASC").fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["expertise_subjects"] = json.loads(d["expertise_subjects"] or "[]")
        d["free_periods"] = json.loads(d["free_periods"] or "[]")
        result.append(d)
    return result


def fetch_rooms(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM rooms ORDER BY room_type DESC, name ASC").fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["free_periods"] = json.loads(d["free_periods"] or "[]")
        result.append(d)
    return result


def snapshot_timetable(conn: sqlite3.Connection) -> str:
    """Serialize current timetable rows for Undo / history restore."""
    rows = conn.execute(
        """
        SELECT id, slot_start, slot_end, teacher_id, room_id, status, last_disruption_id, updated_at
        FROM timetable
        ORDER BY id ASC
        """
    ).fetchall()
    return json.dumps([dict(r) for r in rows])


def restore_timetable_snapshot(conn: sqlite3.Connection, snapshot_json: str) -> None:
    """Restore timetable rows from a JSON snapshot."""
    items = json.loads(snapshot_json)
    for item in items:
        conn.execute(
            """
            UPDATE timetable
            SET slot_start = ?, slot_end = ?, teacher_id = ?, room_id = ?,
                status = ?, last_disruption_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                item["slot_start"],
                item["slot_end"],
                item["teacher_id"],
                item["room_id"],
                item["status"],
                item["last_disruption_id"],
                item["updated_at"],
                item["id"],
            ),
        )
