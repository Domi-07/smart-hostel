"""HTTP and authentication regressions found during the portal audit."""
import pytest
from fastapi.testclient import TestClient

from test_unit import FakeResult, _request, main


@pytest.mark.parametrize('path', ['/apply', '/my-applications', '/hostel-application-profile', '/hostel-applications'])
def test_dual_sessions_select_student_in_application_flow(monkeypatch, path):
    monkeypatch.setattr(main, '_user_from_token', lambda token, role=None: {'id': 2 if role == 'student' else 1, 'role': role} if token else None)
    request = _request(path, 'smart_hostel_admin_session=admin; smart_hostel_session=student')
    assert main.require_user(request)['role'] == 'student'


def test_password_change_revokes_old_signed_sessions(monkeypatch):
    class Connection:
        password_hash = 'old-password-hash'
        def connect(self): return self
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, statement, params):
            return FakeResult(rows=[{'id': 7, 'full_name': 'Test', 'email': 'test@example.test', 'role': 'student', 'password_hash': self.password_hash}], scalar=self.password_hash)
    connection = Connection()
    monkeypatch.setattr(main, 'engine', connection)
    token = main._make_session_token(7)
    assert main._user_from_token(token, 'student')['id'] == 7
    assert 'password_hash' not in main._user_from_token(token)
    connection.password_hash = 'changed-password-hash'
    assert main._user_from_token(token, 'student') is None
    assert main._user_from_token(main._make_session_token(7), 'student')['id'] == 7


@pytest.mark.parametrize('path,payload', [
    ('/login', {'email': 'bad', 'password': 'private-password'}),
    ('/admin/login', {'email': 'bad', 'password': 'private-password'}),
    ('/register/verify', {'email': 'bad', 'code': '123456'}),
    ('/password-reset/verify', {'email': 'bad', 'code': '123456', 'new_password': 'private-password'}),
])
def test_validation_never_echoes_secrets(path, payload):
    with TestClient(main.app) as client:
        response = client.post(path, json=payload)
    assert response.status_code == 422
    assert 'private-password' not in response.text
    assert '123456' not in response.text
    assert all('input' not in item for item in response.json()['detail'])


@pytest.mark.parametrize('origin', ['https://evil.example', 'null', 'https://testserver'])
def test_cross_origin_mutations_rejected(origin):
    with TestClient(main.app) as client:
        response = client.post('/logout', headers={'Origin': origin})
    assert response.status_code == 403
    assert 'Set-Cookie' not in response.headers
    assert response.headers['X-Content-Type-Options'] == 'nosniff'


def test_same_origin_logout_and_no_store():
    with TestClient(main.app) as client:
        response = client.post('/logout', headers={'Origin': 'http://testserver'})
    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'


@pytest.mark.parametrize('path', ['/admin', '/admin/rooms', '/admin/students', '/admin/bookings', '/admin/applications', '/admin/payments', '/admin/support', '/student', '/my-applications', '/apply', '/student-profile', '/student/payments', '/student/notifications', '/student/support'])
def test_private_pages_redirect_anonymous_users(path):
    with TestClient(main.app) as client:
        response = client.get(path, follow_redirects=False)
    assert response.status_code == 303


@pytest.mark.parametrize('path', ['/admin-dashboard', '/rooms', '/students', '/bookings', '/applications', '/payments', '/admin/support/data', '/admin/applications/data', '/student-dashboard', '/student-profile-data', '/student/notifications/data', '/support/tickets', '/receipts/1/data'])
def test_private_apis_reject_anonymous_users(path):
    with TestClient(main.app) as client:
        assert client.get(path).status_code == 401


def test_app_can_serve_assets_from_another_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with TestClient(main.app) as client:
        assert client.get('/').status_code == 200
        assert client.get('/login').status_code == 200
        assert client.get('/static/images/qonys-emblem.svg').status_code == 200


@pytest.mark.parametrize('price', [float('inf'), float('nan'), 100000000])
def test_room_prices_fit_database_and_are_finite(price):
    with pytest.raises(ValueError):
        main.RoomCreate(room_number='101', floor=1, capacity=2, price=price)
