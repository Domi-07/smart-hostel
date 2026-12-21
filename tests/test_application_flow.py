from decimal import Decimal
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from test_unit import main, FakeDatabase, FakeEngine, FakeResult


class SelectionDatabase(FakeDatabase):
    """Small database stand-in; PostgreSQL integration covers SQL and locking."""

    def execute(self, statement, params=None):
        params = params or {}
        sql = ' '.join(str(statement).split()).lower()
        if sql.startswith('select id, status from applications where student_id'):
            rows = [a for a in self.applications if a['student_id'] == params['student_id']]
            return FakeResult(sorted(rows, key=lambda a: (a['created_at'], a['id']), reverse=True)[:1])
        if sql.startswith('select discount_percent from hostel_category_discounts'):
            return FakeResult(scalar=Decimal('0'))
        if sql.startswith('select id, status, capacity, price from rooms'):
            room = self.rooms.get(params['room_id'])
            return FakeResult([room] if room else [])
        if sql.startswith('insert into bookings'):
            result = super().execute(statement, params)
            result.rows[0].update({k: params[k] for k in ('base_amount', 'discount_percent', 'amount_due', 'application_id')})
            return result
        return super().execute(statement, params)


def _application(database, status='pending'):
    row = {'id': 11, 'student_id': 5, 'status': status, 'student_note': '',
           'admin_comment': '', 'created_at': date.today(), 'decided_at': None}
    database.applications.append(row)
    return row


def test_admin_approval_leaves_room_choice_to_student(monkeypatch):
    database = SelectionDatabase()
    application = _application(database)
    monkeypatch.setattr(main, 'engine', FakeEngine(database))
    result = main.decide_application(11, main.ApplicationDecision(decision='approved'), {'id': 1, 'role': 'admin'})
    assert result['status'] == 'approved'
    assert result['placement'] is None
    assert application['status'] == 'approved'
    assert database.students[0]['room_id'] is None
    assert database.bookings == []


def test_approved_student_selects_own_room_and_consumes_approval(monkeypatch):
    database = SelectionDatabase()
    application = _application(database, 'approved')
    monkeypatch.setattr(main, 'engine', FakeEngine(database))
    result = main.create_booking(main.BookingCreate(room_id=3, check_in=date.today()), {'id': 7, 'role': 'student'})
    assert result['room_id'] == 3
    assert result['amount_due'] == Decimal('45000.00')
    assert database.bookings[0]['student_id'] == 5
    assert database.students[0]['room_id'] == 3
    assert application['status'] == 'used'


@pytest.mark.parametrize('percent', [-1, 101, '0.001', 'NaN', 'Infinity'])
def test_discount_validation_rejects_invalid_rates(percent):
    with pytest.raises(ValidationError):
        main.CategoryDiscountsUpdate(discounts={'orphan': percent})


def test_general_category_cannot_receive_priority_discount():
    with pytest.raises(ValidationError):
        main.CategoryDiscountsUpdate(discounts={'general': 100})


@pytest.mark.parametrize(('base', 'percent', 'expected'), [('45000', '25', '33750.00'), ('50000', '100', '0.00'), ('0.01', '50', '0.01'), ('45000.01', '0', '45000.01')])
def test_placement_amount_uses_decimal_rounding(base, percent, expected):
    quote = main._placement_quote(base, percent)
    assert quote['amount_due'] == Decimal(expected)


@pytest.mark.parametrize('path', ['/admin/category-discounts', '/admin/applications/data'])
def test_student_session_cannot_read_admin_application_settings(monkeypatch, path):
    monkeypatch.setattr(main, '_user_from_token', lambda token, expected_role=None: {'id': 7, 'role': 'student'} if token == 'student' and expected_role != 'admin' else None)
    with TestClient(main.app) as client:
        client.cookies.set(main.SESSION_COOKIE, 'student')
        assert client.get(path).status_code in (401, 403)


def test_discount_page_redirects_anonymous_users():
    with TestClient(main.app) as client:
        assert client.get('/admin/discounts', follow_redirects=False).status_code == 303
