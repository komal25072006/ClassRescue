"""SQLite database setup, automatic seeding, and state snapshot management for ClassRescue."""

import json
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "classrescue.db")

TIME_SLOTS = [
    (10, 11, "10–11"),
    (11, 12, "11–12"),
    (12, 13, "12–1"),
]


def format_slot(start_hour: int, end_hour: int) -> str:
    """Format 24h-like college hours (10..13) into display label like '12–1'."""
    s = start_hour if start_hour <= 12 else start_hour - 12
    e = end_hour if end_hour <= 12 else end_hour - 12
    return f"{s}–{e}"


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Return a SQLite connection with row_factory enabled."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str = DB_PATH, force_reset: bool = False) -> None:
    """Create tables if missing and seed exact sample data on first run."""
    conn = get_connection(db_path)
    cur = conn.cursor()

    if force_reset:
        for tbl in (
            "classes",
            "teachers",
            "rooms",
            "timetable",
            "original_timetable",
            "disruptions",
            "history",
            "notices",
        ):
            cur.execute(f"DROP TABLE IF EXISTS {tbl}")

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS classes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            student_count INTEGER NOT NULL DEFAULT 60
        );

        CREATE TABLE IF NOT EXISTS teachers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            subjects TEXT NOT NULL,
            free_slots TEXT NOT NULL DEFAULT '[]'
        );

        CREATE TABLE IF NOT EXISTS rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            room_type TEXT NOT NULL CHECK(room_type IN ('classroom', 'lab')),
            capacity INTEGER NOT NULL DEFAULT 60,
            free_slots TEXT NOT NULL DEFAULT '[]'
        );

        CREATE TABLE IF NOT EXISTS timetable (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_hour INTEGER NOT NULL,
            end_hour INTEGER NOT NULL,
            class_name TEXT NOT NULL,
            subject TEXT NOT NULL,
            faculty TEXT NOT NULL,
            room TEXT NOT NULL,
            session_type TEXT NOT NULL CHECK(session_type IN ('lecture', 'lab')),
            status TEXT NOT NULL DEFAULT 'Scheduled',
            is_changed INTEGER NOT NULL DEFAULT 0,
            change_note TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS original_timetable (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_hour INTEGER NOT NULL,
            end_hour INTEGER NOT NULL,
            class_name TEXT NOT NULL,
            subject TEXT NOT NULL,
            faculty TEXT NOT NULL,
            room TEXT NOT NULL,
            session_type TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS disruptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_message TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            resource_name TEXT NOT NULL,
            reason TEXT NOT NULL,
            start_hour INTEGER NOT NULL,
            end_hour INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Active',
            affected_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            resolved_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            disruption_id INTEGER,
            action_description TEXT NOT NULL,
            snapshot_json TEXT NOT NULL,
            after_snapshot_json TEXT NOT NULL,
            notice_text TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            undone INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            class_name TEXT NOT NULL,
            subject TEXT NOT NULL,
            notice_text TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )

    # Seed only if timetable is empty
    existing = cur.execute("SELECT COUNT(*) FROM original_timetable").fetchone()[0]
    if existing == 0:
        _seed_sample_data(cur)

    conn.commit()
    conn.close()


def _seed_sample_data(cur: sqlite3.Cursor) -> None:
    """Populate exact initial timetable and resource availability from specification."""
    classes = [
        ("SY-A", 60),
        ("SY-B", 60),
    ]
    cur.executemany("INSERT INTO classes (name, student_count) VALUES (?, ?)", classes)

    # Exact availability from specification:
    # Joshi: 10-12, Deshmukh: 11-1, Kulkarni: 12-1, Patil: none
    teachers = [
        ("Patil", "DSA", json.dumps([])),
        ("Kulkarni", "DBMS Lab,DBMS", json.dumps([[12, 13]])),
        ("Joshi", "Maths,DSA", json.dumps([[10, 11], [11, 12]])),
        ("Deshmukh", "DSA,DBMS Lab,Maths", json.dumps([[11, 12], [12, 13]])),
    ]
    cur.executemany(
        "INSERT INTO teachers (name, subjects, free_slots) VALUES (?, ?, ?)", teachers
    )

    # Exact room/lab availability:
    # Room 303: 10-1, Lab 1: 12-1; 301, 302, Lab 2 have no extra free periods
    rooms = [
        ("301", "classroom", 65, json.dumps([])),
        ("302", "classroom", 65, json.dumps([])),
        ("303", "classroom", 65, json.dumps([[10, 11], [11, 12], [12, 13]])),
        ("Lab 1", "lab", 35, json.dumps([[12, 13]])),
        ("Lab 2", "lab", 35, json.dumps([])),
    ]
    cur.executemany(
        "INSERT INTO rooms (name, room_type, capacity, free_slots) VALUES (?, ?, ?, ?)",
        rooms,
    )

    # Exact initial timetable:
    # 10-11 | SY-A | DSA      | Patil    | 301
    # 11-12 | SY-A | DBMS Lab | Kulkarni | Lab 2
    # 11-12 | SY-B | DSA      | Patil    | 302
    # 12-1  | SY-B | Maths    | Joshi    | 302
    initial_entries = [
        (10, 11, "SY-A", "DSA", "Patil", "301", "lecture"),
        (11, 12, "SY-A", "DBMS Lab", "Kulkarni", "Lab 2", "lab"),
        (11, 12, "SY-B", "DSA", "Patil", "302", "lecture"),
        (12, 13, "SY-B", "Maths", "Joshi", "302", "lecture"),
    ]
    cur.executemany(
        """
        INSERT INTO timetable
            (start_hour, end_hour, class_name, subject, faculty, room, session_type, status, is_changed, change_note)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'Scheduled', 0, '')
        """,
        initial_entries,
    )
    cur.executemany(
        """
        INSERT INTO original_timetable
            (start_hour, end_hour, class_name, subject, faculty, room, session_type)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        initial_entries,
    )


def capture_snapshot(conn: sqlite3.Connection) -> str:
    """Serialize current timetable rows and active/resolved disruptions for undo/restore."""
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT id, start_hour, end_hour, class_name, subject, faculty, room, session_type, status, is_changed, change_note FROM timetable ORDER BY start_hour, class_name"
        ).fetchall()
    ]
    disruptions = [
        dict(d)
        for d in conn.execute(
            "SELECT id, status, resolved_at FROM disruptions ORDER BY id"
        ).fetchall()
    ]
    return json.dumps({"timetable": rows, "disruptions": disruptions})


def restore_snapshot(conn: sqlite3.Connection, snapshot_json: str) -> None:
    """Restore timetable and disruption statuses from a saved JSON snapshot."""
    data = json.loads(snapshot_json)
    conn.execute("DELETE FROM timetable")
    for row in data["timetable"]:
        conn.execute(
            """
            INSERT INTO timetable
                (id, start_hour, end_hour, class_name, subject, faculty, room, session_type, status, is_changed, change_note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["start_hour"],
                row["end_hour"],
                row["class_name"],
                row["subject"],
                row["faculty"],
                row["room"],
                row["session_type"],
                row["status"],
                row["is_changed"],
                row["change_note"],
            ),
        )
    for d in data.get("disruptions", []):
        conn.execute(
            "UPDATE disruptions SET status = ?, resolved_at = ? WHERE id = ?",
            (d["status"], d.get("resolved_at", ""), d["id"]),
        )


def now_iso() -> str:
    """Return formatted local timestamp."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
