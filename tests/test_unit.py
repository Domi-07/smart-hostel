"""Database-free tests for validation and session guards."""

import os
from datetime import date
from decimal import Decimal
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.requests import Request


PROJECT_ROOT = Path(__file__).resolve().parents[1]
os.chdir(PROJECT_ROOT)
sys.path.insert(0, str(PROJECT_ROOT))
os.environ["DATABASE_URL"] = "postgresql+psycopg2://unit:unit@127.0.0.1:1/smart_hostel"
os.environ["APP_ENV"] = "test"
os.environ["PAYMENT_PROVIDER"] = "sandbox"
os.environ["SMART_HOSTEL_SECRET_KEY"] = "unit-test-secret-that-is-long-enough"
os.environ["COOKIE_SECURE"] = "false"

import main  # noqa: E402
from app.payments.providers.base import Card  # noqa: E402
from app.payments.providers.sandbox import SandboxProvider, luhn_valid, validate_card  # noqa: E402


def _request(path: str, cookie: str = "") -> Request:
    headers = [(b"cookie", cookie.encode("ascii"))] if cookie else []
    return Request({
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    })


def _valid_card(number: str = "4242424242424242") -> Card:
    next_month = date.today().replace(day=1)
    if next_month.month == 12:
        year, month = next_month.year + 1, 1
    else:
        year, month = next_month.year, next_month.month + 1
    return Card(number, "A Student", f"{month:02d}/{year % 100:02d}", "123")


class FakeResult:
    def __init__(self, rows=None, scalar=None, rowcount=0):
        self.rows = rows or []
        self.scalar = scalar
        self.rowcount = rowcount

    def mappings(self):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def one(self):
        if not self.rows:
            raise AssertionError("Expected one row")
        return self.rows[0]

    def all(self):
        return self.rows

    def scalar_one(self):
        return self.scalar

    def scalar_one_or_none(self):
        return self.scalar


class FakeDatabase:
    def __init__(self):
        self.students = [{"id": 5, "user_id": 7, "room_id": None}]
        self.rooms = {3: {
            "id": 3, "room_number": "101", "floor": 1, "capacity": 2,
            "status": "available", "price": Decimal("45000"),
        }}
        self.applications = []
        self.bookings = []
        self.payments = []
        self.receipt_row = None
        self.next_application_id = 1
        self.next_booking_id = 1
        self.next_payment_id = 1

    def _student(self, user_id):
        return next((student for student in self.students if student["user_id"] == user_id), None)

    def execute(self, statement, params=None):
        params = params or {}
        sql = " ".join(str(statement).split()).lower()

        if "from payments join students" in sql and "users.id as user_id" in sql:
            return FakeResult([self.receipt_row] if self.receipt_row else [])
        if "from payments where idempotency_key" in sql:
            rows = [payment for payment in self.payments if payment.get("idempotency_key") == params.get("key")]
            return FakeResult(rows)
        if sql.startswith("select id from students where user_id"):
            student = self._student(params.get("user_id"))
            return FakeResult(scalar=student["id"] if student else None)
        if "from bookings join students on" in sql and "join rooms on" in sql:
            student = self._student(params.get("user_id"))
            booking = next((item for item in self.bookings if item["id"] == params.get("booking_id")), None)
            room = self.rooms.get(booking["room_id"]) if booking else None
            if student and booking and room and booking["student_id"] == student["id"]:
                return FakeResult([{
                    **booking, "price": room["price"], "room_number": room["room_number"],
                    "user_id": student["user_id"],
                }])
            return FakeResult()
        if "from payments where booking_id" in sql and "status = 'paid'" in sql:
            rows = [payment for payment in self.payments if payment["booking_id"] == params.get("booking_id") and payment["status"] == "paid"]
            return FakeResult(rows)
        if sql.startswith("select status from applications where student_id"):
            application = next((item for item in reversed(self.applications) if item["student_id"] == params.get("student_id")), None)
            return FakeResult(scalar=application["status"] if application else None)
        if sql.startswith("insert into payments"):
            payment = {
                "id": self.next_payment_id, "student_id": params["student_id"],
                "booking_id": params["booking_id"], "amount": params["amount"],
                "status": "pending", "idempotency_key": params["key"],
                "receipt_number": None, "card_brand": None, "card_last4": None,
            }
            self.next_payment_id += 1
            self.payments.append(payment)
            return FakeResult(scalar=payment["id"])
        if sql.startswith("update payments set status"):
            payment = next(item for item in self.payments if item["id"] == params["payment_id"])
            payment.update({
                "status": params["status"], "card_brand": params["brand"],
                "card_last4": params["last4"], "receipt_number": params["receipt_number"],
            })
            return FakeResult(rowcount=1)
        if sql.startswith("select applications.id, applications.student_id"):
            application = next((item for item in self.applications if item["id"] == params.get("application_id")), None)
            if application:
                student = next(item for item in self.students if item["id"] == application["student_id"])
                return FakeResult([{**application, "room_id": student["room_id"], "user_id": student["user_id"]}])
            return FakeResult()
        if sql.startswith("select applications.id, applications.status"):
            student = self._student(params.get("user_id"))
            application = next((item for item in reversed(self.applications) if student and item["student_id"] == student["id"] and item["status"] in {"pending", "approved"}), None)
            return FakeResult([application] if application else [])
        if sql.startswith("select id, room_id from students where user_id"):
            student = self._student(params.get("user_id"))
            return FakeResult([student] if student else [])
        if sql.startswith("select 1 from bookings where student_id"):
            booking = next((item for item in self.bookings if item["student_id"] == params.get("student_id") and item["status"] == "active"), None)
            return FakeResult([booking] if booking else [])
        if sql.startswith("select status, capacity from rooms"):
            room = self.rooms.get(params.get("room_id"))
            return FakeResult([room] if room else [])
        if sql.startswith("select count(*) from students where room_id"):
            count = sum(1 for student in self.students if student["room_id"] == params.get("room_id"))
            return FakeResult(scalar=count)
        if sql.startswith("insert into applications"):
            student = next(item for item in self.students if item["id"] == params["student_id"])
            application = {
                "id": self.next_application_id, "student_id": student["id"],
                "status": "pending", "student_note": params["student_note"],
                "admin_comment": "", "created_at": date.today(), "decided_at": None,
            }
            self.next_application_id += 1
            self.applications.append(application)
            return FakeResult([application])
        if sql.startswith("update applications set status = :status"):
            application = next(item for item in self.applications if item["id"] == params["application_id"])
            application.update({"status": params["status"], "admin_comment": params["comment"], "decided_at": date.today()})
            return FakeResult([application])
        if sql.startswith("insert into bookings"):
            booking = {
                "id": self.next_booking_id, "student_id": params["student_id"],
                "room_id": params["room_id"], "check_in": params["check_in"],
                "check_out": params["check_out"], "status": "active",
            }
            self.next_booking_id += 1
            self.bookings.append(booking)
            return FakeResult([booking])
        if sql.startswith("update students set room_id"):
            student = next(item for item in self.students if item["id"] == params["student_id"])
            student["room_id"] = params["room_id"]
            return FakeResult(rowcount=1)
        if sql.startswith("update applications set status = 'used'"):
            application = next(item for item in self.applications if item["id"] == params["application_id"])
            application["status"] = "used"
            return FakeResult(rowcount=1)
        if sql.startswith("select id, status from rooms"):
            room = self.rooms.get(params.get("room_id"))
            return FakeResult([room] if room else [])
        if sql.startswith("select id from rooms"):
            room = self.rooms.get(params.get("room_id"))
            return FakeResult([room] if room else [])
        if sql.startswith("select id from students where room_id"):
            rows = [student for student in self.students if student["room_id"] == params.get("room_id")]
            return FakeResult(rows[:1])
        if sql.startswith("select count(*) from bookings where room_id"):
            count = sum(1 for booking in self.bookings if booking["room_id"] == params.get("room_id"))
            return FakeResult(scalar=count)
        if sql.startswith("update rooms") or sql.startswith("update applications"):
            return FakeResult(rowcount=1)
        return FakeResult()


class FakeEngine:
    def __init__(self, database):
        self.database = database

    def connect(self):
        return self

    def begin(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        return self.database.execute(statement, params)


def test_apply_page_serves_document_upload_form(monkeypatch):
    monkeypatch.setattr(main, "require_user", lambda request: {"id": 7, "role": "student"})
    response = main.hostel_application_page(_request("/apply"))
    assert Path(response.path).name == "hostel-application.html"


def test_student_and_admin_sessions_use_separate_cookies(monkeypatch):
    users = {
        ("admin-session", "admin"): {"id": 1, "role": "admin"},
        ("student-session", "student"): {"id": 2, "role": "student"},
    }
    monkeypatch.setattr(
        main,
        "_user_from_token",
        lambda token, expected_role=None: users.get((token, expected_role)),
    )
    cookie = "smart_hostel_admin_session=admin-session; smart_hostel_session=student-session"

    assert main.require_user(_request("/admin", cookie)) == users[("admin-session", "admin")]
    assert main.require_user(_request("/student", cookie)) == users[("student-session", "student")]


@pytest.mark.parametrize(
    ("guard", "role"),
    [(main.require_admin, "student"), (main.require_student, "admin")],
)
def test_role_guards_reject_the_other_portal(monkeypatch, guard, role):
    monkeypatch.setattr(main, "require_user", lambda request: {"id": 7, "role": role})
    with pytest.raises(HTTPException) as error:
        guard(_request("/portal"))
    assert error.value.status_code == 403


def test_room_models_enforce_ranges_and_normalize_number():
    room = main.RoomCreate(room_number="  A-12  ", floor=0, capacity=2, price=50000)
    assert room.room_number == "A-12"

    for fields in (
        {"floor": -1, "capacity": 2, "price": 100},
        {"floor": 1, "capacity": 0, "price": 100},
        {"floor": 1, "capacity": 2, "price": 0},
        {"floor": 1, "capacity": 2, "price": 100, "status": "unknown"},
    ):
        with pytest.raises(ValidationError):
            main.RoomCreate(room_number="A-12", **fields)


def test_student_booking_requires_approval_without_writing_data(monkeypatch):
    database = FakeDatabase()
    monkeypatch.setattr(main, "engine", FakeEngine(database))
    student = {"id": 7, "role": "student"}
    main.submit_application(
        main.StudentApplicationCreate(student_note="Need a room"), current_user=student
    )

    with pytest.raises(HTTPException) as error:
        main.create_booking(
            main.BookingCreate(room_id=3, check_in=date.today()), current_user=student
        )
    assert error.value.status_code == 403
    assert not database.bookings
    assert database.applications[0]["status"] == "pending"
    assert database.students[0]["room_id"] is None


def test_payment_uses_room_price_and_rejects_second_paid_charge(monkeypatch):
    database = FakeDatabase()
    database.students[0]["room_id"] = 3
    database.applications = [{"id": 1, "student_id": 5, "status": "used"}]
    database.bookings = [{
        "id": 9, "student_id": 5, "room_id": 3, "status": "active",
        "check_in": date.today(), "check_out": None,
    }]
    monkeypatch.setattr(main, "engine", FakeEngine(database))
    monkeypatch.setenv("PAYMENT_PROVIDER", "sandbox")
    payload = {
        "booking_id": 9, "card_number": "4242424242424242", "holder": "A Student",
        "expiry": _valid_card().expiry, "cvv": "123", "idempotency_key": "request-key-000001",
        "amount": "0.01",
    }
    body = main.PaymentPayRequest(**payload)
    result = main.pay_for_booking(body, _request("/payments/pay"), True, {"id": 7, "role": "student"})

    assert not hasattr(body, "amount")
    assert result["status"] == "paid"
    assert result["amount"] == Decimal("45000")
    with pytest.raises(HTTPException) as error:
        main.pay_for_booking(
            main.PaymentPayRequest(**{**payload, "idempotency_key": "request-key-000002"}),
            _request("/payments/pay"), True, {"id": 7, "role": "student"},
        )
    assert error.value.status_code == 409
    assert len(database.payments) == 1


def test_room_update_rejects_capacity_below_occupancy_and_delete_preserves_history(monkeypatch):
    database = FakeDatabase()
    database.students[0]["room_id"] = 3
    database.students.append({"id": 6, "user_id": 8, "room_id": 3})
    admin = {"id": 1, "role": "admin"}
    monkeypatch.setattr(main, "engine", FakeEngine(database))
    with pytest.raises(HTTPException) as capacity_error:
        main.update_room(
            3,
            main.RoomUpdate(room_number="101", floor=1, capacity=1, price=45000),
            current_user=admin,
        )
    assert capacity_error.value.status_code == 409

    database.students[0]["room_id"] = None
    database.students[1]["room_id"] = None
    database.bookings = [{"id": 15, "room_id": 3, "status": "cancelled"}]
    with pytest.raises(HTTPException) as delete_error:
        main.delete_room(3, current_user=admin)
    assert delete_error.value.status_code == 409
    assert 3 in database.rooms


def test_sandbox_accepts_valid_card_and_declines_documented_card():
    provider = SandboxProvider()
    accepted = provider.charge(Decimal("50000"), "KZT", _valid_card(), "request-1")
    declined_card = _valid_card("4000000000000002")
    declined = provider.charge(Decimal("50000"), "KZT", declined_card, "request-2")

    assert accepted.status == "paid"
    assert accepted.brand == "Visa"
    assert accepted.last4 == "4242"
    assert declined.status == "failed"
    assert declined.last4 == "0002"


def test_card_validation_checks_luhn_expiry_and_cvv():
    valid = _valid_card()
    assert luhn_valid(valid.number)
    assert validate_card(valid) is None
    assert not luhn_valid("4242424242424241")
    assert validate_card(Card(valid.number, valid.holder, "01/20", valid.cvv))
    assert validate_card(Card(valid.number, valid.holder, valid.expiry, "12"))


def test_production_refuses_sandbox_provider():
    env = os.environ.copy()
    env.update({
        "DATABASE_URL": "postgresql+psycopg2://unit:unit@127.0.0.1:1/smart_hostel",
        "APP_ENV": "production",
        "PAYMENT_PROVIDER": "sandbox",
        "SMART_HOSTEL_SECRET_KEY": "unit-test-secret-that-is-long-enough",
    })
    result = subprocess.run(
        [sys.executable, "-c", "import main"],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "disabled in APP_ENV=production" in result.stderr


def test_payment_validation_response_does_not_echo_card_number():
    card_number = "4242424242424242"
    error = RequestValidationError([{
        "type": "string_too_short",
        "loc": ("body", "card_number"),
        "msg": "Input should have at least 20 characters",
        "input": card_number,
    }])
    response = main._payment_validation_error_response()

    assert card_number.encode("ascii") not in response.body
    assert b"card_number" not in response.body


def test_receipt_is_only_available_to_owner_or_admin(monkeypatch):
    database = FakeDatabase()
    monkeypatch.setattr(main, "engine", FakeEngine(database))
    with pytest.raises(HTTPException) as missing_error:
        main._get_receipt_data(1, {"id": 2, "role": "student"})
    assert missing_error.value.status_code == 404

    from datetime import datetime, timezone

    database.receipt_row = {
        "id": 1, "student_id": 5, "booking_id": 9, "amount": Decimal("45000"),
        "payment_date": datetime.now(timezone.utc), "paid_at": datetime.now(timezone.utc),
        "receipt_number": "SH-2026-000001", "card_brand": "Visa", "card_last4": "4242",
        "provider_ref": "SBX-reference", "status": "paid", "user_id": 7,
        "full_name": "Student Name", "email": "student@example.kz", "room_number": "101",
        "floor": 1, "check_in": date.today(), "check_out": None,
    }
    with pytest.raises(HTTPException) as owner_error:
        main._get_receipt_data(1, {"id": 8, "role": "student"})
    assert owner_error.value.status_code == 403
    assert main._get_receipt_data(1, {"id": 1, "role": "admin"})["receipt_number"] == "SH-2026-000001"
