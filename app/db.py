import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Iterator

from app.config import DATABASE_PATH


def connect() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


@contextmanager
def read_connection() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(path: Path | None = None) -> None:
    global DATABASE_PATH
    if path is not None:
        DATABASE_PATH = path
    with transaction() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS doctors (
                id INTEGER PRIMARY KEY,
                name_en TEXT NOT NULL,
                name_ar TEXT NOT NULL,
                specialty_en TEXT NOT NULL,
                specialty_ar TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS slots (
                id INTEGER PRIMARY KEY,
                doctor_id INTEGER NOT NULL REFERENCES doctors(id),
                starts_at TEXT NOT NULL,
                UNIQUE(doctor_id, starts_at)
            );
            CREATE INDEX IF NOT EXISTS slots_starts_at ON slots(starts_at);
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                uploaded_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY,
                document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                page_number INTEGER,
                content TEXT NOT NULL,
                embedding TEXT
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts
                USING fts5(chunk_id UNINDEXED, content, tokenize='unicode61 remove_diacritics 2');
            CREATE TABLE IF NOT EXISTS booking_proposals (
                id TEXT PRIMARY KEY,
                slot_id INTEGER NOT NULL REFERENCES slots(id),
                reason TEXT NOT NULL DEFAULT '',
                expires_at TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending',
                appointment_id TEXT
            );
            CREATE TABLE IF NOT EXISTS appointments (
                id TEXT PRIMARY KEY,
                slot_id INTEGER NOT NULL UNIQUE REFERENCES slots(id),
                patient_name TEXT NOT NULL,
                patient_phone TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                booked_at TEXT NOT NULL
            );
            """
        )
        connection.executemany(
            """
            INSERT OR IGNORE INTO doctors(id, name_en, name_ar, specialty_en, specialty_ar)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (1, "Dr. Mona Adel", "د. منى عادل", "Dermatology", "الأمراض الجلدية"),
                (2, "Dr. Karim Hassan", "د. كريم حسن", "Pediatrics", "طب الأطفال"),
                (3, "Dr. Salma Nabil", "د. سلمى نبيل", "Dentistry", "طب الأسنان"),
            ],
        )
        today = date.today()
        for day_offset in range(21):
            clinic_day = today + timedelta(days=day_offset)
            for doctor_id in (1, 2, 3):
                for hour in range(9, 17):
                    starts_at = datetime.combine(clinic_day, time(hour)).isoformat(timespec="minutes")
                    connection.execute(
                        "INSERT OR IGNORE INTO slots(doctor_id, starts_at) VALUES (?, ?)",
                        (doctor_id, starts_at),
                    )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def available_slots(limit: int = 60) -> list[dict]:
    with read_connection() as connection:
        rows = connection.execute(
            """
            SELECT s.id, s.starts_at, d.id AS doctor_id, d.name_en, d.name_ar,
                   d.specialty_en, d.specialty_ar
            FROM slots s
            JOIN doctors d ON d.id = s.doctor_id
            LEFT JOIN appointments a ON a.slot_id = s.id
            WHERE a.id IS NULL AND s.starts_at >= ?
            ORDER BY s.starts_at, s.doctor_id
            LIMIT ?
            """,
            (datetime.now().replace(second=0, microsecond=0).isoformat(timespec="minutes"), limit),
        ).fetchall()
    return [dict(row) for row in rows]
