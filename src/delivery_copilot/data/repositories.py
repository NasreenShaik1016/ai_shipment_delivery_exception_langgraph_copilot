import csv
import re
import sqlite3
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pydantic import ValidationError

from .models import DeliveryLogRow


@contextmanager
def open_readonly(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"Database not found: {path}")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


class CustomerRepository:
    def __init__(self, db_path: Path | str):
        self._db_path = Path(db_path)

    def get(self, customer_id: str, include_name: bool = False) -> dict | None:
        with open_readonly(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM customers WHERE customer_id = ?", (customer_id,)
            ).fetchone()
        if row is None:
            return None
        profile = dict(row)
        if not include_name:
            profile.pop("name", None)
        return profile


class LockerRepository:
    def __init__(self, db_path: Path | str):
        self._db_path = Path(db_path)

    def by_zip(self, zip_code: str) -> list[dict]:
        with open_readonly(self._db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM lockers WHERE zip_code = ?", (zip_code,)
            ).fetchall()
        return [dict(r) for r in rows]


def read_delivery_logs(csv_path: Path | str) -> list[DeliveryLogRow]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Delivery log file not found: {path}")
    rows: list[DeliveryLogRow] = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for line_no, raw in enumerate(csv.DictReader(handle), start=2):
            try:
                rows.append(DeliveryLogRow.model_validate(raw))
            except ValidationError as exc:
                raise ValueError(f"Invalid delivery log at line {line_no}: {exc}") from exc
    return rows


def group_by_shipment(rows: list[DeliveryLogRow]) -> dict[str, list[DeliveryLogRow]]:
    grouped: dict[str, list[DeliveryLogRow]] = defaultdict(list)
    for row in rows:
        grouped[row.shipment_id].append(row)
    return dict(grouped)


def zip_from_address(address: str) -> str | None:
    match = re.search(r"(\d{5})\s*$", address or "")
    return match.group(1) if match else None