"""Opt-in PostgreSQL end-to-end checks. Supply a NEW, EMPTY test_* database."""
import os
import secrets
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import monotonic
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text, event
from sqlalchemy.engine import make_url

from test_unit import main

TEST_URL = os.getenv('SMART_HOSTEL_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not TEST_URL, reason='requires an explicitly supplied empty test database')


@pytest.fixture(scope='module')
def db():
    assert make_url(TEST_URL).database.startswith('test_'), 'Refusing to touch a database without the test_ prefix'
    engine = create_engine(TEST_URL)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public'")).scalar_one() == 0, 'Test database must be empty'
    root = Path(main.__file__).resolve().parent
    with engine.begin() as conn:
        conn.exec_driver_sql((root / 'schema.sql').read_text(encoding='utf-8'))
    for migration in sorted((root / 'migrations').glob('*.sql')):
        with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            conn.exec_driver_sql(migration.read_text(encoding='utf-8'))
    yield engine
    engine.dispose()


@pytest.fixture
def clients(db, monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'engine', db)
    monkeypatch.setattr(main, 'APPLICATION_UPLOADS', tmp_path / 'uploads')
    main._rate_events.clear()
    main._login_failures.clear()
    password = secrets.token_urlsafe(20)
    clients = []
    for role in ['admin', 'student', 'student']:
        email = f'audit-{secrets.token_hex(6)}@gmail.com'
        with db.begin() as conn:
            user_id = conn.execute(text("INSERT INTO users(full_name,email,password_hash,role) VALUES ('Audit User',:email,:hash,:role) RETURNING id"), {'email': email, 'hash': main.pwd_context.hash(password), 'role': role}).scalar_one()
            if role == 'student':
                conn.execute(text("INSERT INTO students(user_id,phone) VALUES (:id,'+77010000000')"), {'id': user_id})
        client = TestClient(main.app)
        endpoint = '/admin/login' if role == 'admin' else '/login'
        assert client.post(endpoint, json={'email': email, 'password': password}).status_code == 200
        clients.append((client, email, password, user_id))
    yield clients
    for client, *_ in clients:
        client.close()


def test_admin_room_crud_and_public_catalog(clients):
    admin, student, _ = [item[0] for item in clients]
    payload = {'room_number': secrets.token_hex(4), 'floor': 1, 'capacity': 2, 'price': 45000}
    assert student.post('/rooms', json=payload).status_code in (401, 403)
    result = admin.post('/rooms', json=payload)
    assert result.status_code == 200
    room_id = result.json()['id']
    assert admin.post('/rooms', json=payload).status_code == 409
    assert admin.put(f'/rooms/{room_id}', json={**payload, 'price': 55000}).status_code == 200
    assert student.get(f'/catalog/rooms/{room_id}').json()['room']['price'] == 55000
    assert admin.delete(f'/rooms/{room_id}').status_code == 200
    assert student.get(f'/catalog/rooms/{room_id}').status_code == 404


def test_document_application_placement_discount_payment_receipt_and_reapplication(clients):
    admin, student, other = [item[0] for item in clients]
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 1, 'capacity': 1, 'price': 45000}).json()
    assert admin.put('/admin/category-discounts', json={'discounts': {'orphan': 25}}).status_code == 200
    assert student.put('/admin/category-discounts', json={'discounts': {'orphan': 100}}).status_code in (401, 403)
    fields = {'iin': '000000000000', 'university': 'Audit University', 'program': 'Testing', 'study_year': '1', 'origin_city': 'Audit City', 'category': 'orphan', 'guardian_submission': 'present', 'consent': 'true'}
    files = {'doc_identity': ('identity.pdf', b'%PDF-1.4\nAudit fixture', 'application/pdf'), 'doc_property': ('property.pdf', b'%PDF-1.4\nAudit fixture', 'application/pdf'), 'doc_orphan': ('category.pdf', b'%PDF-1.4\nSynthetic category fixture', 'application/pdf')}
    invalid = {**files, 'doc_identity': ('bad.pdf', b'<html>bad</html>', 'application/pdf')}
    assert student.post('/hostel-applications', data=fields, files=invalid).status_code == 400
    submitted = student.post('/hostel-applications', data=fields, files=files)
    assert submitted.status_code == 200, submitted.text
    app_id = submitted.json()['application_id']
    listed = admin.get('/admin/applications/data').json()['applications']
    listed_application = next(row for row in listed if row['id'] == app_id)
    assert listed_application['kind'] == 'documents'
    assert sum(row['student_id'] == listed_application['student_id'] for row in listed) == 1
    assert admin.get('/admin-dashboard').json()['operations']['priority_processing'] == 1
    assert student.post('/hostel-applications', data=fields, files=files).status_code == 409
    booking_payload = {'room_id': room['id'], 'check_in': date.today().isoformat()}
    assert student.post('/bookings', json=booking_payload).status_code == 403
    assert admin.get(f'/admin/applications/{app_id}/documents/identity').status_code == 200
    assert other.get(f'/admin/applications/{app_id}/documents/identity').status_code in (401, 403)
    endpoint = f'/admin/applications/{app_id}/status'
    approved = admin.patch(endpoint, json={'status': 'approved', 'comment': 'Audit approval'})
    assert approved.status_code == 200, approved.text
    assert approved.json()['placement'] is None
    assert student.get('/student-dashboard').json()['application_status'] == 'approved'
    assert student.get('/student-dashboard').json()['booking_id'] is None
    student.cookies.update(admin.cookies)
    quote = next(r for r in student.get('/available-rooms').json() if r['id'] == room['id'])
    assert (quote['base_amount'], quote['discount_percent'], quote['amount_due']) == (45000, 25, 33750)
    assert other.post('/bookings', json={**booking_payload, 'student_id': clients[1][3]}).status_code == 403
    booking = student.post('/bookings', json={**booking_payload, 'student_id': clients[2][3], 'amount_due': 1, 'discount_percent': 100})
    assert booking.status_code == 200, booking.text
    booking_id = booking.json()['id']
    assert student.put(f'/bookings/{booking_id}/cancel').status_code == 410
    assert booking.json()['amount_due'] == 33750
    assert student.get('/student-dashboard').json()['price'] == 33750
    assert student.get(f'/payment-details?booking_id={booking_id}').json()['amount'] == 33750
    assert student.get('/student-profile-data').json()['room']['price'] == 33750
    assert admin.put('/admin/category-discounts', json={'discounts': {'orphan': 50}}).status_code == 200
    assert student.get(f'/payment-details?booking_id={booking_id}').json()['amount'] == 33750
    assert admin.patch(endpoint, json={'status': 'approved', **booking_payload}).status_code == 409
    assert next(row for row in admin.get('/admin/applications/data').json()['applications'] if row['id'] == app_id)['status'] == 'used'
    assert student.post('/bookings', json=booking_payload).status_code == 409
    assert student.get('/available-rooms').status_code == 409
    assert admin.put(f"/rooms/{room['id']}", json={'room_number': room['room_number'], 'floor': 1, 'capacity': 1, 'price': 55000}).status_code == 200
    assert student.get(f'/payment-details?booking_id={booking_id}').json()['amount'] == 33750
    assert admin.delete(f"/rooms/{room['id']}").status_code in (400, 409)
    payload = {'booking_id': booking_id, 'card_number': '4000000000000002', 'holder': 'Audit Student', 'expiry': f'12/{(date.today().year+1)%100:02d}', 'cvv': '123', 'idempotency_key': secrets.token_hex(16), 'amount': 1}
    assert other.post('/payments/pay', json=payload).status_code == 404
    declined = student.post('/payments/pay', json=payload)
    assert declined.status_code == 200 and declined.json()['status'] == 'failed'
    assert student.post('/payments/pay', json=payload).json()['payment_id'] == declined.json()['payment_id']
    payload.update(card_number='4242424242424242', idempotency_key=secrets.token_hex(16))
    paid = student.post('/payments/pay', json=payload)
    assert paid.status_code == 200, paid.text
    assert paid.json()['status'] == 'paid' and paid.json()['amount'] == 33750
    payment_id = paid.json()['payment_id']
    assert admin.get(f'/receipts/{payment_id}/data').json()['is_test'] is True
    assert 'Сынақ төлемі' in student.get(f'/receipts/{payment_id}').text
    assert student.post('/payments/pay', json=payload).json()['payment_id'] == payment_id
    payload['idempotency_key'] = secrets.token_hex(16)
    assert student.post('/payments/pay', json=payload).status_code == 409
    assert other.get(f'/receipts/{payment_id}/data').status_code == 403
    assert student.get(f'/receipts/{payment_id}').status_code == 200
    assert admin.get(f'/receipts/{payment_id}/data').status_code == 200
    student_id = next(item['id'] for item in admin.get('/students').json() if item['email'] == clients[1][1])
    assert admin.post(f'/admin/students/{student_id}/evict').status_code == 200
    assert admin.patch(endpoint, json={'status': 'approved'}).status_code == 409
    assert student.post('/hostel-applications', data=fields, files=files).status_code == 200


def test_portal_pages_dual_sessions_support_settings_and_profile(clients):
    admin, student, other = [item[0] for item in clients]
    student.cookies.update(admin.cookies)
    for path in ['/student', '/my-applications', '/apply', '/student-profile', '/student/payments', '/student/notifications', '/student/support', '/admin', '/admin/rooms', '/admin/students', '/admin/bookings', '/admin/applications', '/admin/payments', '/admin/support', '/admin/discounts']:
        assert student.get(path).status_code == 200, path
    assert student.get('/hostel-application-profile').status_code == 200
    assert student.put('/student-profile-data', json={'full_name': 'Updated Audit Student', 'phone': '+77010000001'}).status_code == 200
    assert student.get('/student-profile-data').json()['student']['full_name'] == 'Updated Audit Student'
    assert student.post('/support/tickets', json={'category': 'other', 'message': 'x'*2001}).status_code == 422
    ticket = student.post('/support/tickets', json={'category': 'other', 'message': 'Audit support request'}).json()
    assert other.get('/support/tickets').json()['tickets'] == []
    assert admin.patch(f"/admin/support/tickets/{ticket['id']}/status", json={'status': 'resolved'}).status_code == 200
    assert student.get('/support/tickets').json()['tickets'][0]['status'] == 'resolved'
    announcement = admin.post('/admin/announcements', json={'title': 'Audit notice', 'body': 'Audit announcement body'}).json()['announcement']
    assert any(row['id'] == announcement['id'] for row in student.get('/student/notifications/data').json()['announcements'])
    assert admin.patch(f"/admin/announcements/{announcement['id']}/visibility", json={'published': False}).status_code == 200
    assert not any(row['id'] == announcement['id'] for row in student.get('/student/notifications/data').json()['announcements'])
    assert admin.put('/admin/portal-settings', json={'application_deadline': (date.today() + timedelta(days=30)).isoformat(), 'next_payment_date': '2027-02-01'}).status_code == 200
    assert student.get('/student-dashboard').json()['next_payment_date'] == '2027-02-01'
    assert admin.get('/admin-dashboard').status_code == 200
    assert admin.put('/admin/portal-settings', json={}).status_code == 200


def test_registration_and_password_reset_without_external_email(clients, monkeypatch):
    sent = {}
    monkeypatch.setattr(main, '_email_settings', lambda: {})
    monkeypatch.setattr(main, '_send_registration_email', lambda email, code: sent.update(email=email, code=code))
    monkeypatch.setattr(main, '_send_password_reset_email', lambda email, code: sent.update(email=email, code=code))
    client = clients[2][0]
    email = f'audit-{secrets.token_hex(6)}@gmail.com'
    password = secrets.token_urlsafe(20)
    assert client.post('/register/send-code', json={'full_name': 'New Audit Student', 'email': email, 'phone': '+77010000002', 'password': password}).status_code == 200
    assert client.post('/register/verify', json={'email': email, 'code': sent['code']}).status_code == 200
    old_cookie = client.cookies.get(main.SESSION_COOKIE)
    assert client.post('/password-reset/send-code', json={'email': email}).status_code == 200
    assert client.post('/password-reset/verify', json={'email': email, 'code': sent['code'], 'new_password': secrets.token_urlsafe(20)}).status_code == 200
    assert client.get('/me?area=student').status_code == 401
    assert old_cookie


def test_full_discount_requires_no_card_payment_and_is_frozen(clients):
    admin, student, _ = [item[0] for item in clients]
    assert admin.put('/admin/category-discounts', json={'discounts': {'orphan': 100}}).status_code == 200
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 2, 'capacity': 1, 'price': 50000}).json()
    fields = {'iin': '000000000000', 'university': 'QA University', 'program': 'Testing', 'study_year': '1', 'origin_city': 'QA City', 'category': 'orphan', 'guardian_submission': 'present', 'consent': 'true'}
    files = {f'doc_{key}': (f'{key}.pdf', b'%PDF-1.4\nSynthetic QA file', 'application/pdf') for key in ('identity', 'property', 'orphan')}
    submitted = student.post('/hostel-applications', data=fields, files=files)
    assert submitted.status_code == 200, submitted.text
    app_id = submitted.json()['application_id']
    approved = admin.patch(f'/admin/applications/{app_id}/status', json={'status': 'approved'})
    assert approved.status_code == 200, approved.text
    assert approved.json()['placement'] is None
    booking_id = student.post('/bookings', json={'room_id': room['id'], 'check_in': date.today().isoformat()}).json()['id']
    data = student.get('/student-dashboard').json()
    assert data['payment_complete'] is True and data['price'] == 0
    assert student.get(f'/payment-details?booking_id={booking_id}').json()['payment_complete'] is True
    assert student.get('/student-profile-data').json()['payment_status'] == 'covered'
    assert admin.put('/admin/category-discounts', json={'discounts': {'orphan': 0}}).status_code == 200
    assert student.get('/student-dashboard').json()['price'] == 0


def test_student_selection_checks_capacity_and_preserves_second_approval(clients):
    admin, student, other = [item[0] for item in clients]
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 2, 'capacity': 1, 'price': 45000}).json()
    first = student.post('/applications', json={'student_note': 'First QA request'}).json()['id']
    second = other.post('/applications', json={'student_note': 'Second QA request'}).json()['id']
    assert admin.put(f'/applications/{first}/decide', json={'decision': 'approved'}).status_code == 200
    assert admin.put(f'/applications/{second}/decide', json={'decision': 'approved'}).status_code == 200
    payload = {'room_id': room['id'], 'check_in': date.today().isoformat()}
    assert student.post('/bookings', json=payload).status_code == 200
    result = other.post('/bookings', json=payload)
    assert result.status_code == 409, result.text
    data = other.get('/student-dashboard').json()
    assert data['application_status'] == 'approved' and data['room_id'] is None and data['booking_id'] is None
    assert admin.get(f"/catalog/rooms/{room['id']}").json()['room']['available_places'] == 0


def test_unlinked_legacy_document_applications_remain_visible_to_admin(clients, db):
    admin, student, _ = [item[0] for item in clients]
    application_id = secrets.token_hex(12)
    with db.begin() as connection:
        connection.execute(text("""
            INSERT INTO hostel_applications (id, user_id, full_name, iin, email, phone,
                university, program, study_year, origin_city, category_key, priority_group, documents_json)
            VALUES (:id, NULL, 'Unlinked QA Applicant', '000000000000', 'unlinked@example.test',
                '+77010000000', 'QA University', 'Testing', 1, 'QA City', 'general', 2, '[]')
        """), {'id': application_id})
    listed = admin.get('/admin/applications/data')
    assert listed.status_code == 200
    row = next(row for row in listed.json()['applications'] if row['id'] == application_id)
    assert row['student_id'] is None
    assert admin.patch(f'/admin/applications/{application_id}/status', json={'status': 'approved', 'room_id': 1}).status_code == 409
    assert student.get('/admin/applications/data').status_code in (401, 403)


def test_selection_validation_latest_approval_and_rejection_reason(clients, db):
    admin, student, _ = [item[0] for item in clients]
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 1, 'capacity': 2, 'price': 45000}).json()
    payload = {'room_id': room['id'], 'check_in': date.today().isoformat()}
    app_id = student.post('/applications', json={}).json()['id']
    assert student.get('/available-rooms').status_code == 403
    assert student.post('/bookings', json=payload).status_code == 403
    endpoint = f'/applications/{app_id}/decide'
    assert admin.put(endpoint, json={'decision': 'rejected', 'comment': '  '}).status_code == 422
    assert admin.put(endpoint, json={'decision': 'approved'}).status_code == 200
    for changes in ({'room_id': 0}, {'check_in': (date.today()-timedelta(days=1)).isoformat()},
                    {'check_out': date.today().isoformat()}, {'check_in': 'invalid'}):
        assert student.post('/bookings', json={**payload, **changes}).status_code == 422
    assert student.post('/bookings', json={**payload, 'room_id': 2147483647}).status_code == 404
    with db.begin() as conn:
        conn.execute(text("UPDATE rooms SET status='maintenance' WHERE id=:id"), {'id': room['id']})
    assert student.post('/bookings', json=payload).status_code == 409
    assert not any(r['id'] == room['id'] for r in student.get('/available-rooms').json())
    with db.begin() as conn:
        student_id = conn.execute(text('SELECT id FROM students WHERE user_id=:id'), {'id': clients[1][3]}).scalar_one()
        conn.execute(text("INSERT INTO applications(student_id,status,created_at) SELECT :id,'rejected',created_at FROM applications WHERE id=:app"), {'id': student_id, 'app': app_id})
    assert student.get('/available-rooms').status_code == 403
    assert student.post('/bookings', json=payload).status_code == 403
    assert admin.put(endpoint, json={'decision': 'approved'}).status_code == 409
    assert student.get('/student-dashboard').json()['application_status'] == 'rejected'
    assert student.get('/applications').json()['applications'][0]['status'] == 'rejected'
    assert student.get('/student-dashboard').json()['booking_id'] is None


@pytest.mark.parametrize('same_student', [False, True])
def test_concurrent_selection_cannot_overbook_or_duplicate(clients, db, same_student):
    admin, student, other = [item[0] for item in clients]
    # Spare capacity in the double-click case ensures capacity alone cannot
    # accidentally hide a missing student lock or duplicate active stay.
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 1, 'capacity': 2 if same_student else 1, 'price': 45000}).json()
    for client in (student, other):
        app_id = client.post('/applications', json={}).json()['id']
        assert admin.put(f'/applications/{app_id}/decide', json={'decision': 'approved'}).status_code == 200
    # Separate clients share only the chosen authenticated student's cookie.
    racer = TestClient(main.app)
    racer.cookies.update((student if same_student else other).cookies)
    barrier = Barrier(2)
    def select(client):
        barrier.wait(timeout=10)
        return client.post('/bookings', json={'room_id': room['id'], 'check_in': date.today().isoformat()})
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(select, c) for c in (student, racer)]
            results = [f.result(timeout=20) for f in futures]
        assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
        with db.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM bookings WHERE room_id=:id AND status='active'"), {'id': room['id']}).scalar_one() == 1
            assert conn.execute(text('SELECT COUNT(*) FROM students WHERE room_id=:id'), {'id': room['id']}).scalar_one() == 1
    finally:
        racer.close()


def test_document_rejection_reason_and_core_decision_statuses_stay_synchronized(clients, db):
    admin, student, _ = [item[0] for item in clients]
    fields = {'iin': '000000000000', 'university': 'QA University', 'program': 'Testing', 'study_year': '1', 'origin_city': 'QA City', 'category': 'general', 'guardian_submission': 'present', 'consent': 'true'}
    files = {f'doc_{key}': (f'{key}.pdf', b'%PDF-1.4\nSynthetic QA file', 'application/pdf') for key in ('identity', 'property')}
    submitted = student.post('/hostel-applications', data=fields, files=files)
    assert submitted.status_code == 200, submitted.text
    document_id = submitted.json()['application_id']
    document_endpoint = f'/admin/applications/{document_id}/status'
    assert admin.patch(document_endpoint, json={'status': 'rejected', 'comment': ' \n '}).status_code == 422
    assert student.get('/student-dashboard').json()['application_status'] == 'pending'
    core_id = student.get('/applications?area=student').json()['applications'][0]['id']
    core_endpoint = f'/applications/{core_id}/decide'
    approved = admin.put(core_endpoint, json={'decision': 'approved', 'room_id': 999999})
    assert approved.status_code == 200 and approved.json()['placement'] is None
    with db.connect() as conn:
        assert conn.execute(text('SELECT status FROM hostel_applications WHERE id=:id'), {'id': document_id}).scalar_one() == 'approved'
    assert admin.patch(document_endpoint, json={'status': 'rejected', 'comment': ' Missing document '}).status_code == 200
    dashboard = student.get('/student-dashboard').json()
    assert dashboard['application_status'] == 'rejected'
    assert dashboard['application_comment'] == 'Missing document'
    assert student.get('/available-rooms').status_code == 403
    assert student.post('/bookings', json={'room_id': 1, 'check_in': date.today().isoformat()}).status_code == 403
    assert admin.put(core_endpoint, json={'decision': 'approved'}).status_code == 409
    assert admin.patch(document_endpoint, json={'status': 'approved'}).status_code == 409


def test_post_recalculates_advisory_discount_and_frozen_booking_survives_rate_changes(clients):
    admin, student, _ = [item[0] for item in clients]
    assert admin.put('/admin/category-discounts', json={'discounts': {'orphan': 25}}).status_code == 200
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 2, 'capacity': 2, 'price': 45000}).json()
    fields = {'iin': '000000000000', 'university': 'QA University', 'program': 'Testing', 'study_year': '1', 'origin_city': 'QA City', 'category': 'orphan', 'guardian_submission': 'present', 'consent': 'true'}
    files = {f'doc_{key}': (f'{key}.pdf', b'%PDF-1.4\nSynthetic QA file', 'application/pdf') for key in ('identity', 'property', 'orphan')}
    submitted = student.post('/hostel-applications', data=fields, files=files)
    assert submitted.status_code == 200
    assert admin.patch(f"/admin/applications/{submitted.json()['application_id']}/status", json={'status': 'approved'}).status_code == 200
    quote = next(r for r in student.get('/available-rooms').json() if r['id'] == room['id'])
    assert quote['amount_due'] == 33750
    assert admin.put('/admin/category-discounts', json={'discounts': {'orphan': 50}}).status_code == 200
    booking = student.post('/bookings', json={'room_id': room['id'], 'check_in': date.today().isoformat(), 'check_out': (date.today()+timedelta(days=30)).isoformat(), 'amount_due': 1, 'discount_percent': 100})
    assert booking.status_code == 200, booking.text
    assert (booking.json()['base_amount'], booking.json()['discount_percent'], booking.json()['amount_due']) == (45000, 50, 22500)
    assert admin.put('/admin/category-discounts', json={'discounts': {'orphan': 0}}).status_code == 200
    assert student.get(f"/payment-details?booking_id={booking.json()['id']}").json()['amount'] == 22500


def test_document_resubmission_and_stale_admin_decision_do_not_deadlock(clients, db):
    admin, student, _ = [item[0] for item in clients]
    fields = {'iin': '000000000000', 'university': 'QA University', 'program': 'Testing', 'study_year': '1', 'origin_city': 'QA City', 'category': 'general', 'guardian_submission': 'present', 'consent': 'true'}
    files = {f'doc_{key}': (f'{key}.pdf', b'%PDF-1.4\nSynthetic QA file', 'application/pdf') for key in ('identity', 'property')}
    first = student.post('/hostel-applications', data=fields, files=files)
    assert first.status_code == 200, first.text
    old_id = first.json()['application_id']
    endpoint = f'/admin/applications/{old_id}/status'
    assert admin.patch(endpoint, json={'status': 'rejected', 'comment': 'Please resubmit'}).status_code == 200

    document_locked, resume_submission, admin_started = Event(), Event(), Event()
    admin_pid, database_errors = [], []
    # Instrument actual SQL execution without replacing queries or transactions.
    # Stop only after the resubmission really holds its document row lock.
    def after_query(connection, cursor, statement, parameters, context, executemany):
        sql = ' '.join(statement.split()).lower()
        if sql.startswith('update hostel_applications set id ='):
            document_locked.set()
            assert resume_submission.wait(10), 'Timed out waiting to resume document submission'

    def before_query(connection, cursor, statement, parameters, context, executemany):
        sql = ' '.join(statement.split()).lower()
        if sql.startswith('select id, user_id, category_key from hostel_applications'):
            admin_pid.append(cursor.connection.get_backend_pid())
            admin_started.set()

    def query_error(context):
        database_errors.append(getattr(context.original_exception, 'pgcode', None))

    event.listen(db, 'after_cursor_execute', after_query)
    event.listen(db, 'before_cursor_execute', before_query)
    event.listen(db, 'handle_error', query_error)
    submit_client, admin_client = TestClient(main.app, raise_server_exceptions=False), TestClient(main.app, raise_server_exceptions=False)
    submit_client.cookies.update(student.cookies)
    admin_client.cookies.update(admin.cookies)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            submission = pool.submit(submit_client.post, '/hostel-applications', data=fields, files=files)
            try:
                assert document_locked.wait(10), 'Resubmission did not acquire its document row'
                stale_decision = pool.submit(admin_client.patch, endpoint, json={'status': 'approved'})
                assert admin_started.wait(5), 'Stale admin decision did not start'
                # An observer checks the two live request transactions. Before
                # the fix admin waits on the document while holding core; after
                # the fix it waits on student and cannot acquire core first.
                deadline = monotonic() + 5
                blocked = False
                with db.connect() as observer:
                    while monotonic() < deadline:
                        blocked = observer.execute(text('SELECT cardinality(pg_blocking_pids(:pid)) > 0'), {'pid': admin_pid[0]}).scalar_one()
                        if blocked:
                            break
                        Event().wait(0.01)
                assert blocked, 'Stale admin transaction never reached the controlled lock wait'
            finally:
                resume_submission.set()
            submitted, decided = submission.result(timeout=15), stale_decision.result(timeout=15)
        assert submitted.status_code == 200, f'{submitted.text}; SQLSTATEs={database_errors}'
        assert decided.status_code == 409, f'{decided.text}; SQLSTATEs={database_errors}'
        assert database_errors == []
        assert submitted.json()['application_id'] != old_id
        dashboard = student.get('/student-dashboard').json()
        assert dashboard['application_status'] == 'pending' and dashboard['booking_id'] is None
        with db.connect() as connection:
            row = connection.execute(text('SELECT id, status FROM hostel_applications WHERE user_id=:id'), {'id': clients[1][3]}).mappings().one()
            assert row['id'] == submitted.json()['application_id'] and row['status'] == 'new'
    finally:
        resume_submission.set()
        event.remove(db, 'after_cursor_execute', after_query)
        event.remove(db, 'before_cursor_execute', before_query)
        event.remove(db, 'handle_error', query_error)
        submit_client.close()
        admin_client.close()


def test_concurrent_payment_retries_return_the_same_result(clients, db):
    admin, student, _ = [item[0] for item in clients]
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 1, 'capacity': 1, 'price': 45000}).json()
    application = student.post('/applications', json={}).json()
    assert admin.put(f"/applications/{application['id']}/decide", json={'decision': 'approved'}).status_code == 200
    booking = student.post('/bookings', json={'room_id': room['id']}).json()
    payload = {
        'booking_id': booking['id'], 'card_number': '4242424242424242',
        'holder': 'Audit Student', 'expiry': f'12/{(date.today().year + 1) % 100:02d}',
        'cvv': '123', 'idempotency_key': secrets.token_hex(16),
    }
    racer = TestClient(main.app)
    racer.cookies.update(student.cookies)
    barrier = Barrier(2)

    def synchronize_booking_lock(conn, cursor, statement, parameters, context, executemany):
        if 'FOR UPDATE OF bookings' in statement:
            barrier.wait(timeout=10)

    event.listen(db, 'before_cursor_execute', synchronize_booking_lock)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(client.post, '/payments/pay', json=payload) for client in (student, racer)]
            results = [future.result(timeout=20) for future in futures]
        assert [result.status_code for result in results] == [200, 200], [result.text for result in results]
        assert results[0].json()['payment_id'] == results[1].json()['payment_id']
        assert results[0].json()['status'] == results[1].json()['status'] == 'paid'
        with db.connect() as conn:
            assert conn.execute(text('SELECT COUNT(*) FROM payments WHERE booking_id=:id'), {'id': booking['id']}).scalar_one() == 1
    finally:
        event.remove(db, 'before_cursor_execute', synchronize_booking_lock)
        racer.close()


def test_eviction_clears_current_room_from_profile(clients):
    admin, student, _ = [item[0] for item in clients]
    room = admin.post('/rooms', json={'room_number': secrets.token_hex(4), 'floor': 1, 'capacity': 1, 'price': 45000}).json()
    application = student.post('/applications', json={}).json()
    assert admin.put(f"/applications/{application['id']}/decide", json={'decision': 'approved'}).status_code == 200
    assert student.post('/bookings', json={'room_id': room['id']}).status_code == 200
    student_id = next(row['id'] for row in admin.get('/students').json() if row['email'] == clients[1][1])
    assert admin.post(f'/admin/students/{student_id}/evict').status_code == 200
    assert student.get('/student-profile-data').json()['room'] is None


def test_document_resubmission_preserves_previous_application(clients, db):
    admin, student, _ = [item[0] for item in clients]
    fields = {'iin': '000000000000', 'university': 'QA University', 'program': 'Testing',
              'study_year': '1', 'origin_city': 'QA City', 'category': 'general',
              'guardian_submission': 'present', 'consent': 'true'}
    files = {f'doc_{key}': (f'{key}.pdf', b'%PDF-1.4\nSynthetic QA file', 'application/pdf')
             for key in ('identity', 'property')}
    first = student.post('/hostel-applications', data=fields, files=files)
    assert first.status_code == 200, first.text
    old_id = student.get('/applications?area=student').json()['applications'][0]['id']
    assert admin.patch(f"/admin/applications/{first.json()['application_id']}/status",
                       json={'status': 'rejected', 'comment': 'Please resubmit'}).status_code == 200
    with db.begin() as conn:
        conn.execute(text("UPDATE applications SET created_at = NOW() - INTERVAL '1 month' WHERE id = :id"), {'id': old_id})
    second = student.post('/hostel-applications', data=fields, files=files)
    assert second.status_code == 200, second.text
    history = student.get('/applications?area=student').json()['applications']
    assert len(history) == 2
    assert history[0]['id'] != old_id and history[0]['status'] == 'pending'
    assert history[1]['id'] == old_id and history[1]['status'] == 'rejected'


def test_application_deadline_is_inclusive_for_both_submission_routes(clients):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    admin, student, _ = [item[0] for item in clients]
    today = datetime.now(ZoneInfo('Asia/Qyzylorda')).date()
    previous = admin.get('/admin/support/data').json()['settings']
    fields = {'iin': '000000000000', 'university': 'QA University', 'program': 'Testing',
              'study_year': '1', 'origin_city': 'QA City', 'category': 'general',
              'guardian_submission': 'present', 'consent': 'true'}
    files = {f'doc_{key}': (f'{key}.pdf', b'%PDF-1.4\nSynthetic QA file', 'application/pdf')
             for key in ('identity', 'property')}
    try:
        assert admin.put('/admin/portal-settings', json={'application_deadline': (today - timedelta(days=1)).isoformat()}).status_code == 200
        assert student.post('/applications', json={}).status_code == 409
        assert student.post('/hostel-applications', data=fields, files=files).status_code == 409
        assert admin.put('/admin/portal-settings', json={'application_deadline': today.isoformat()}).status_code == 200
        assert student.post('/applications', json={}).status_code == 200
    finally:
        assert admin.put('/admin/portal-settings', json=previous).status_code == 200
