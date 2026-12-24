import csv
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Optional

DEFAULT_EMPLOYEES = [
    ("Иванов Алексей", "ИТ-отдел"),
    ("Петрова Мария", "Бухгалтерия"),
    ("Сидоров Дмитрий", "Склад"),
    ("Козлова Анна", "Администрация"),
]

SEED_DEVICES = [
    ("INV-0001", "Ноутбук", "Lenovo ThinkPad E14", "SN-LNV-88412", "Кабинет 204", "Иванов Алексей"),
    ("INV-0002", "Принтер", "HP LaserJet Pro M404dn", "SN-HPL-33901", "Кабинет 108", "Петрова Мария"),
    ("INV-0003", "Сканер штрихкодов", "Honeywell Voyager 1250g", "SN-HNW-55120", "Склад 1", "Сидоров Дмитрий"),
]

FIELD_LABELS = {
    "location": "Местоположение",
    "employee_id": "Ответственный",
}

def get_connection(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db(db_path: str) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS employees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL UNIQUE,
                department TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                inv_number TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                model TEXT NOT NULL,
                serial_number TEXT NOT NULL,
                location TEXT NOT NULL,
                employee_id INTEGER NOT NULL,
                FOREIGN KEY (employee_id) REFERENCES employees (id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                inv_number TEXT NOT NULL,
                changed_at TEXT NOT NULL,
                field_name TEXT NOT NULL,
                old_value TEXT NOT NULL,
                new_value TEXT NOT NULL
            )
            """
        )

        for full_name, department in DEFAULT_EMPLOYEES:
            conn.execute(
                "INSERT OR IGNORE INTO employees (full_name, department) VALUES (?, ?)",
                (full_name, department),
            )

        count = conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        if count == 0:
            for inv_num, name, model, serial, location, emp_name in SEED_DEVICES:
                emp = conn.execute(
                    "SELECT id FROM employees WHERE full_name = ?",
                    (emp_name,),
                ).fetchone()
                if emp:
                    conn.execute(
                        """
                        INSERT INTO devices
                            (inv_number, name, model, serial_number, location, employee_id)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (inv_num, name, model, serial, location, emp["id"]),
                    )
        conn.commit()

def list_employees(db_path: str) -> list[sqlite3.Row]:
    with get_connection(db_path) as conn:
        return conn.execute(
            "SELECT id, full_name, department FROM employees ORDER BY id"
        ).fetchall()

def generate_next_inv_number(conn: sqlite3.Connection) -> str:
    rows = conn.execute("SELECT inv_number FROM devices").fetchall()
    max_num = 0
    for row in rows:
        value = row["inv_number"]
        if value.startswith("INV-"):
            tail = value.split("-", 1)[1]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"INV-{max_num + 1:04d}"

def add_device(
    db_path: str,
    name: str,
    model: str,
    serial_number: str,
    location: str,
    employee_id: int,
) -> str:
    with get_connection(db_path) as conn:
        inv_number = generate_next_inv_number(conn)
        conn.execute(
            """
            INSERT INTO devices
                (inv_number, name, model, serial_number, location, employee_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (inv_number, name, model, serial_number, location, employee_id),
        )
        conn.commit()
        return inv_number

def get_device(db_path: str, inv_number: str) -> Optional[sqlite3.Row]:
    with get_connection(db_path) as conn:
        return conn.execute(
            """
            SELECT
                d.inv_number,
                d.name,
                d.model,
                d.serial_number,
                d.location,
                d.employee_id,
                e.full_name AS employee_name,
                e.department AS employee_department
            FROM devices d
            JOIN employees e ON e.id = d.employee_id
            WHERE UPPER(d.inv_number) = UPPER(?)
            """,
            (inv_number.strip(),),
        ).fetchone()

def list_devices(db_path: str) -> list[sqlite3.Row]:
    with get_connection(db_path) as conn:
        return conn.execute(
            """
            SELECT
                d.inv_number,
                d.name,
                d.model,
                d.serial_number,
                d.location,
                e.full_name AS employee_name,
                e.department AS employee_department
            FROM devices d
            JOIN employees e ON e.id = d.employee_id
            ORDER BY d.id
            """
        ).fetchall()

def _employee_name(conn: sqlite3.Connection, employee_id: int) -> str:
    row = conn.execute(
        "SELECT full_name FROM employees WHERE id = ?",
        (employee_id,),
    ).fetchone()
    return row["full_name"] if row else str(employee_id)

def update_device_field(
    db_path: str,
    inv_number: str,
    field: str,
    value: str | int,
) -> bool:
    allowed = {"name", "model", "serial_number", "location", "employee_id"}
    if field not in allowed:
        raise ValueError(f"Недопустимое поле: {field}")
    with get_connection(db_path) as conn:
        current = conn.execute(
            "SELECT inv_number, location, employee_id FROM devices WHERE UPPER(inv_number) = UPPER(?)",
            (inv_number.strip(),),
        ).fetchone()
        if not current:
            return False
        cur = conn.execute(
            f"UPDATE devices SET {field} = ? WHERE UPPER(inv_number) = UPPER(?)",
            (value, inv_number.strip()),
        )
        if cur.rowcount > 0 and field in FIELD_LABELS:
            if field == "employee_id":
                old_val = _employee_name(conn, int(current["employee_id"]))
                new_val = _employee_name(conn, int(value))
            else:
                old_val = str(current[field])
                new_val = str(value)
            if old_val != new_val:
                conn.execute(
                    """
                    INSERT INTO history (inv_number, changed_at, field_name, old_value, new_value)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        current["inv_number"],
                        datetime.now().strftime("%Y-%m-%d %H:%M"),
                        FIELD_LABELS[field],
                        old_val,
                        new_val,
                    ),
                )
        conn.commit()
        return cur.rowcount > 0

def get_device_history(db_path: str, inv_number: str) -> list[sqlite3.Row]:
    with get_connection(db_path) as conn:
        return conn.execute(
            """
            SELECT changed_at, field_name, old_value, new_value
            FROM history
            WHERE UPPER(inv_number) = UPPER(?)
            ORDER BY id DESC
            LIMIT 10
            """,
            (inv_number.strip(),),
        ).fetchall()

def export_devices_csv(db_path: str, out_path: str = "inventory_export.csv") -> Path:
    rows = list_devices(db_path)
    target = Path(out_path)
    with open(target, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(
            ["Инв. номер", "Тип", "Модель", "Серийный номер", "Местоположение", "Ответственный", "Отдел"]
        )
        for row in rows:
            writer.writerow(
                [
                    row["inv_number"],
                    row["name"],
                    row["model"],
                    row["serial_number"],
                    row["location"],
                    row["employee_name"],
                    row["employee_department"],
                ]
            )
    return target
