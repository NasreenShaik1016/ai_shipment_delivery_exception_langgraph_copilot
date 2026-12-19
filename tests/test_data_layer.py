import sqlite3

import pytest

from delivery_copilot.data.repositories import (
    CustomerRepository, LockerRepository, group_by_shipment,
    open_readonly, read_delivery_logs, zip_from_address,
)


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE customers (customer_id TEXT, name TEXT, tier TEXT, "
                 "preferred_channel TEXT, exceptions_last_90d INTEGER, active_credit REAL)")
    conn.execute("INSERT INTO customers VALUES ('CUST-001','Test Person','VIP','EMAIL',5,15.0)")
    conn.execute("CREATE TABLE lockers (locker_id TEXT, address TEXT, zip_code TEXT, "
                 "max_package_size TEXT, capacity_status TEXT, operating_hours TEXT)")
    conn.execute("INSERT INTO lockers VALUES ('L1','1 Test St','10001','LARGE','OPEN','24/7')")
    conn.commit()
    conn.close()
    return path


def test_customer_name_withheld_by_default(db_path):
    repo = CustomerRepository(db_path)
    assert "name" not in repo.get("CUST-001")
    assert repo.get("CUST-001", include_name=True)["name"] == "Test Person"


def test_missing_customer_returns_none(db_path):
    assert CustomerRepository(db_path).get("NOPE") is None


def test_lockers_by_zip(db_path):
    assert len(LockerRepository(db_path).by_zip("10001")) == 1
    assert LockerRepository(db_path).by_zip("99999") == []


def test_connection_is_read_only(db_path):
    with open_readonly(db_path) as conn:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM customers")


def test_read_and_group_logs(tmp_path):
    csv_path = tmp_path / "logs.csv"
    csv_path.write_text(
        "shipment_id,timestamp,status_code,status_description,customer_id,"
        "delivery_address,package_type,package_size,attempt_number,is_duplicate_scan\n"
        "SHP-002,2026-03-05T11:05:00,attempted,No answer,CUST-001,"
        "140 Birch Lane, Westdale, 10003,STANDARD,MEDIUM,1,False\n".replace(
            "140 Birch Lane, Westdale, 10003", '"140 Birch Lane, Westdale, 10003"'),
        encoding="utf-8",
    )
    rows = read_delivery_logs(csv_path)
    assert rows[0].status_code == "ATTEMPTED"
    assert rows[0].is_duplicate_scan is False
    assert list(group_by_shipment(rows)) == ["SHP-002"]


def test_zip_from_address():
    assert zip_from_address("27 Maple Drive, Greenfield, 10001") == "10001"
    assert zip_from_address("no zip here") is None