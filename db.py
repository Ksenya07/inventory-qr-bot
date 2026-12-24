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
                d.location,
                e.full_name AS employee_name
            FROM devices d
            JOIN employees e ON e.id = d.employee_id
            ORDER BY d.id
            """
        ).fetchall()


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
        cur = conn.execute(
            f"UPDATE devices SET {field} = ? WHERE UPPER(inv_number) = UPPER(?)",
            (value, inv_number.strip()),
        )
        conn.commit()
        return cur.rowcount > 0
