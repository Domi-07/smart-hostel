import hashlib
import hmac
import html
import io
import json
import logging
import os
import re
import secrets
import shutil
import smtplib
import ssl
import time
import threading
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from email.message import EmailMessage
from email import policy as email_policy
from email.parser import BytesParser

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, RedirectResponse
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

from database import engine
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from pydantic import BaseModel, Field, field_validator
from passlib.context import CryptContext
from app.payments.providers import get_payment_provider
from app.payments.providers.base import Card, ChargeResult

if os.getenv("APP_ENV", "development").strip().lower() == "production" and os.getenv("PAYMENT_PROVIDER", "sandbox").strip().lower() == "sandbox":
    raise RuntimeError("PAYMENT_PROVIDER=sandbox is disabled in APP_ENV=production; configure a real hosted-card provider before startup.")

ENABLE_DOCS = os.getenv("ENABLE_DOCS", "false").strip().lower() == "true"
PROJECT_DIR = Path(__file__).resolve().parent
app = FastAPI(
    title="QONYS.kz",
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url="/redoc" if ENABLE_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
)


def _payment_validation_error_response() -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": "Карта деректерін тексеріп, қайта көріңіз."},
    )


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(request: Request, error: RequestValidationError):
    if request.url.path == "/payments/pay":
        return _payment_validation_error_response()
    # Pydantic includes rejected input by default, including passwords and OTPs.
    return JSONResponse(status_code=422, content={"detail": [
        {key: item[key] for key in ("type", "loc", "msg") if key in item}
        for item in error.errors()
    ]})


@app.exception_handler(OperationalError)
@app.exception_handler(ProgrammingError)
async def handle_database_unavailable(request: Request, error):
    # Never return SQL, connection URLs, or personal data in database errors.
    logging.getLogger("uvicorn.error").error("Database operation unavailable (%s)", type(error).__name__)
    return JSONResponse(status_code=503, content={
        "detail": "Дерекқор уақытша қолжетімсіз. Кейінірек қайталап көріңіз."
    })

app.mount("/static", StaticFiles(directory=PROJECT_DIR / "static"), name="static")

auth_router = APIRouter(tags=["auth"])
admin_auth_router = APIRouter(tags=["admin-auth"])
rooms_router = APIRouter(tags=["rooms"])
applications_router = APIRouter(tags=["applications"])
bookings_router = APIRouter(tags=["bookings"])
payments_router = APIRouter(tags=["payments"])
receipts_router = APIRouter(tags=["receipts"])
pages_router = APIRouter(tags=["pages"])

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"       
)

SESSION_COOKIE = "smart_hostel_session"
ADMIN_SESSION_COOKIE = "smart_hostel_admin_session"
SESSION_TTL_SECONDS = 8 * 60 * 60
MAX_APPLICATION_BODY = 22 * 1024 * 1024
MAX_APPLICATION_FILE = 5 * 1024 * 1024
APPLICATION_CATEGORIES = {
    "orphan": "Жетім немесе ата-анасының қамқорлығынсыз қалған студент",
    "disability": "Мүгедектігі бар студент",
    "family_disability": "Мүгедектігі бар баланы тәрбиелеп отырған отбасынан шыққан студент",
    "other_city": "Басқа қаладан келген студент",
    "statutory": "Заңнамада белгіленген өзге әлеуметтік санат",
    "general": "Жалпы санат",
}
PRIORITY_CATEGORIES = {"orphan", "disability", "family_disability", "other_city", "statutory"}
APPLICATION_DOCUMENT_KEYS = {"identity", "property", "orphan", "disability", "residence", "status", "power_of_attorney"}
APPLICATION_UPLOADS = Path(__file__).resolve().parent / "private_uploads" / "applications"
_rate_lock = threading.Lock()
_rate_events: dict[tuple[str, str], list[float]] = {}
_login_failures: dict[tuple[str, str], tuple[int, float]] = {}


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    origin = request.headers.get("origin")
    unsafe = request.method.upper() not in {"GET", "HEAD", "OPTIONS"}
    same_origin = not origin or origin == f"{request.url.scheme}://{request.url.netloc}"
    if unsafe and (not same_origin or request.headers.get("sec-fetch-site") == "cross-site"):
        response = JSONResponse(status_code=403, content={"detail": "Басқа сайттан келген сұрауға рұқсат жоқ"})
    else:
        response = await call_next(request)
    if not request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'",
    )
    if os.getenv("APP_ENV", "development").strip().lower() == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


async def _parse_application_multipart(request: Request) -> tuple[dict[str, str], dict[str, dict]]:
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(status_code=403, detail="Басқа сайттан келген сұрауға рұқсат жоқ")
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(status_code=400, detail="Сұрау көлемі дұрыс емес")
    if content_length <= 0 or content_length > MAX_APPLICATION_BODY:
        raise HTTPException(status_code=413, detail="Құжаттардың жалпы көлемі 20 МБ-тан аспасын")
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise HTTPException(status_code=415, detail="Өтініш пен құжаттарды файл түрінде жіберіңіз")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_APPLICATION_BODY:
            raise HTTPException(status_code=413, detail="Сұрау тым үлкен")
    if len(body) != content_length:
        raise HTTPException(status_code=400, detail="Сұрау көлемі дұрыс емес")
    try:
        mime_header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("ascii")
    except UnicodeEncodeError:
        raise HTTPException(status_code=400, detail="Сұрау пішімі дұрыс емес")
    message = BytesParser(policy=email_policy.default).parsebytes(
        mime_header + bytes(body)
    )
    if not message.is_multipart():
        raise HTTPException(status_code=400, detail="Файлдары бар сұрау пішімі дұрыс емес")
    fields: dict[str, str] = {}
    files: dict[str, dict] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename is None:
            try:
                fields[name] = payload.decode("utf-8").strip()
            except UnicodeDecodeError:
                raise HTTPException(status_code=400, detail="Өтініш мәліметтерінің кодталуы дұрыс емес")
            continue
        key = name.removeprefix("doc_")
        if key not in APPLICATION_DOCUMENT_KEYS or key in files:
            raise HTTPException(status_code=400, detail="Тіркелген құжаттардың тізімі дұрыс емес")
        if not payload or len(payload) > MAX_APPLICATION_FILE:
            raise HTTPException(status_code=413, detail="Әр құжаттың көлемі 5 МБ-тан аспасын")
        safe_name = Path(filename).name[:150]
        extension = Path(safe_name).suffix.lower()
        signatures = {
            ".pdf": payload.startswith(b"%PDF-"),
            ".jpg": payload.startswith(b"\xff\xd8\xff"),
            ".jpeg": payload.startswith(b"\xff\xd8\xff"),
            ".png": payload.startswith(b"\x89PNG\r\n\x1a\n"),
        }
        if extension not in signatures or not signatures[extension]:
            raise HTTPException(status_code=400, detail="Құжат PDF, JPG немесе PNG форматында болуы керек")
        files[key] = {"name": safe_name, "extension": extension, "content": payload}
    return fields, files


class ApplicationStatusUpdate(BaseModel):
    status: str = Field(min_length=3, max_length=24)
    comment: str = Field(default="", max_length=2000)
    reason_code: Literal["additional_documents", "invalid_document", "missing_document", "category_unconfirmed", "other"] | None = None
    language: Literal["kk", "ru", "en"] = "kk"
    room_id: int | None = Field(default=None, gt=0)
    check_in: date = Field(default_factory=date.today)
    check_out: date | None = None


class CategoryDiscountsUpdate(BaseModel):
    discounts: dict[str, Decimal]

    @field_validator("discounts")
    @classmethod
    def validate_discounts(cls, values):
        if not values or set(values) - PRIORITY_CATEGORIES:
            raise ValueError("Басымдық санатын дұрыс таңдаңыз")
        for percent in values.values():
            if not percent.is_finite() or not 0 <= percent <= 100 or percent != percent.quantize(Decimal("0.01")):
                raise ValueError("Жеңілдік 0 мен 100 аралығында, екі ондық таңбадан аспауы керек")
        return values


class SupportTicketCreate(BaseModel):
    category: str = Field(min_length=3, max_length=24)
    message: str = Field(min_length=10, max_length=2000)


class SupportTicketStatusUpdate(BaseModel):
    status: str = Field(min_length=3, max_length=24)


class AnnouncementCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    body: str = Field(min_length=5, max_length=3000)
    importance: str = Field(default="info", min_length=4, max_length=16)


class AnnouncementVisibilityUpdate(BaseModel):
    published: bool


class PortalSettingsUpdate(BaseModel):
    application_deadline: date | None = None
    next_payment_date: date | None = None


def _session_secret() -> str:
    secret = os.getenv("SMART_HOSTEL_SECRET_KEY")
    if not secret or len(secret) < 32:
        raise HTTPException(
            status_code=503,
            detail="SMART_HOSTEL_SECRET_KEY must be set to a random value of at least 32 characters",
        )
    return secret


def _make_session_token(user_id: int) -> str:
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    payload = f"{user_id}.{expires_at}"
    with engine.connect() as connection:
        password_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id = :user_id"), {"user_id": user_id}
        ).scalar_one()
    signature = hmac.new(
        _session_secret().encode("utf-8"),
        f"{payload}.{password_hash}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}.{signature}"


def _set_session_cookie(response: Response, user_id: int, *, admin: bool = False) -> None:
    response.set_cookie(
        key=ADMIN_SESSION_COOKIE if admin else SESSION_COOKIE,
        value=_make_session_token(user_id),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=(os.getenv("COOKIE_SECURE", "true").strip().lower() == "true"
                or os.getenv("APP_ENV", "development").strip().lower() == "production"),
        samesite="lax",
        path="/",
    )


def _user_from_token(token: str | None, expected_role: str | None = None) -> dict | None:
    if not token or len(token) > 128:
        return None

    try:
        token_user_id, expires_at, signature = token.split(".", 2)
        payload = f"{token_user_id}.{expires_at}"
        authenticated_user_id = int(token_user_id)
        if not 0 < authenticated_user_id <= 2147483647 or not re.fullmatch(r"[a-f0-9]{64}", signature):
            return None
        if int(expires_at) <= int(time.time()):
            raise ValueError("Expired session")
    except (ValueError, TypeError):
        return None

    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT id, full_name, email, role, password_hash FROM users WHERE id = :user_id"),
            {"user_id": authenticated_user_id},
        )
        user = result.mappings().first()

    if user is None or (expected_role is not None and user["role"] != expected_role):
        return None
    expected = hmac.new(
        _session_secret().encode("utf-8"),
        f"{payload}.{user['password_hash']}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    return {key: user[key] for key in ("id", "full_name", "email", "role")}


def require_user(request: Request, user_id: int | None = None):
    path = request.url.path
    method = request.method.upper()
    admin_area = (
        path.startswith("/admin")
        or path == "/admin-dashboard"
        or path == "/rooms" and method in {"POST", "PUT", "DELETE"}
        or path.startswith("/rooms/")
        or path == "/students" and method in {"GET", "DELETE"}
        or path.startswith("/students/") and method == "DELETE"
        or path == "/bookings" and method == "GET"
        or path == "/payments" and method == "GET" and bool(request.cookies.get(ADMIN_SESSION_COOKIE))
        or path.startswith("/admin/")
    )
    student_area = (
        path.startswith("/student")
        or path in {"/apply", "/my-applications", "/hostel-application-profile", "/hostel-applications"}
        or path.startswith("/payment")
        or path == "/available-rooms"
        or path == "/bookings" and method == "POST"
        or path == "/payments/pay"
        or path == "/support/tickets"
        or path == "/applications" and method == "POST"
    )
    if admin_area:
        user = _user_from_token(request.cookies.get(ADMIN_SESSION_COOKIE), "admin")
    elif student_area:
        user = _user_from_token(request.cookies.get(SESSION_COOKIE), "student")
    else:
        user = _user_from_token(request.cookies.get(ADMIN_SESSION_COOKIE), "admin")
        if user is None:
            user = _user_from_token(request.cookies.get(SESSION_COOKIE), "student")
    if user is None:
        raise HTTPException(status_code=401, detail="Алдымен жүйеге кіріңіз")
    # Any legacy user_id query value is deliberately ignored. The cookie is authoritative.
    return user


def require_admin(request: Request) -> dict:
    current_user = require_user(request)
    if current_user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Бұл бөлім тек әкімшіге арналған")
    return current_user


def require_student(request: Request) -> dict:
    current_user = require_user(request)
    if current_user["role"] != "student":
        raise HTTPException(status_code=403, detail="Бұл әрекетті тек студент аккаунты орындай алады")
    return current_user


def require_any_user(request: Request):
    user = _user_from_token(request.cookies.get(ADMIN_SESSION_COOKIE), "admin")
    if user is None:
        user = _user_from_token(request.cookies.get(SESSION_COOKIE), "student")
    if user is None:
        raise HTTPException(status_code=401, detail="Алдымен жүйеге кіріңіз")
    return user


def _rate_limit(bucket: str, key: str, *, limit: int, window_seconds: int) -> None:
    now = time.time()
    compound = (bucket, key)
    with _rate_lock:
        recent = [stamp for stamp in _rate_events.get(compound, []) if stamp > now - window_seconds]
        if len(recent) >= limit:
            _rate_events[compound] = recent
            raise HTTPException(status_code=429, detail="Әрекет саны тым көп. Біраздан кейін қайталаңыз.")
        recent.append(now)
        _rate_events[compound] = recent


def _login_failure_blocked(ip: str, email: str) -> bool:
    with _rate_lock:
        failed, blocked_until = _login_failures.get((ip, email), (0, 0))
        return blocked_until > time.time()


def _record_login_failure(ip: str, email: str) -> None:
    with _rate_lock:
        failed, blocked_until = _login_failures.get((ip, email), (0, 0))
        failed += 1
        if failed >= 5:
            blocked_until = time.time() + 15 * 60
            failed = 0
        _login_failures[(ip, email)] = (failed, blocked_until)


def _clear_login_failures(ip: str, email: str) -> None:
    with _rate_lock:
        _login_failures.pop((ip, email), None)


def _request_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@auth_router.get("/me")
def get_current_user(request: Request, area: Literal["student", "admin"] | None = None):
    if area == "admin":
        user = _user_from_token(request.cookies.get(ADMIN_SESSION_COOKIE), "admin")
    elif area == "student":
        user = _user_from_token(request.cookies.get(SESSION_COOKIE), "student")
    else:
        user = require_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Алдымен жүйеге кіріңіз")
    return user


def _login_redirect(request: Request) -> RedirectResponse:
    destination = request.url.path
    if request.url.query:
        query_values = [(key, value) for key, value in request.query_params.multi_items() if key != "user_id"]
        if query_values:
            from urllib.parse import urlencode
            destination += "?" + urlencode(query_values)
    next_path = quote(destination, safe="/")
    login_path = "/admin/login" if request.url.path.startswith("/admin") or request.url.path == "/admin-dashboard" else "/login"
    return RedirectResponse(url=f"{login_path}?next={next_path}", status_code=303)


# =========================================
# HOME
# =========================================

@auth_router.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(PROJECT_DIR / "templates/home.html")


@auth_router.get("/login", response_class=HTMLResponse)
def login_page():
    return FileResponse(PROJECT_DIR / "templates/login.html")


def _public_room_rows(connection, room_id: int | None = None) -> list[dict]:
    query = """
        SELECT rooms.id, rooms.room_number, rooms.floor, rooms.capacity,
               rooms.price, rooms.status,
               GREATEST(rooms.capacity - COALESCE(occupancy.student_count, 0), 0) AS available_places
        FROM rooms
        LEFT JOIN (
            SELECT room_id, COUNT(*) AS student_count
            FROM students
            WHERE room_id IS NOT NULL
            GROUP BY room_id
        ) AS occupancy ON occupancy.room_id = rooms.id
        WHERE rooms.status IN ('available', 'occupied')
    """
    params = {}
    if room_id is not None:
        query += " AND rooms.id = :room_id"
        params["room_id"] = room_id
    query += " ORDER BY rooms.floor, rooms.room_number"
    return [dict(row) for row in connection.execute(text(query), params).mappings().all()]


@pages_router.get("/catalog/rooms")
def public_room_catalog():
    with engine.connect() as connection:
        rooms = _public_room_rows(connection)
        student_count = connection.execute(text("SELECT COUNT(*) FROM students")).scalar_one()
    return {
        "rooms": rooms,
        "stats": {
            "room_count": len(rooms),
            "available_places": sum(int(room["available_places"] or 0) for room in rooms),
            "student_count": int(student_count or 0),
        },
    }


@pages_router.get("/catalog/rooms/{room_id}")
def public_room_detail_data(room_id: int):
    with engine.connect() as connection:
        rooms = _public_room_rows(connection, room_id)
    if not rooms:
        raise HTTPException(status_code=404, detail="Бөлме табылмады немесе жария каталогта жоқ")
    return {"room": rooms[0]}


@pages_router.get("/public/payment-mode")
def public_payment_mode():
    provider = os.getenv("PAYMENT_PROVIDER", "sandbox").strip().lower()
    return {"provider": provider, "is_demo": provider == "sandbox"}


@pages_router.get("/dormitories", response_class=HTMLResponse)
def dormitories_page():
    return FileResponse(PROJECT_DIR / "templates/catalog.html")


@pages_router.get("/dormitories/{room_id}", response_class=HTMLResponse)
def dormitory_detail_page(room_id: int):
    return FileResponse(PROJECT_DIR / "templates/room-detail.html")


@pages_router.get("/health")
def health():
    return {
        "message": "QONYS.kz сервері жұмыс істеп тұр!"
    }


@pages_router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(
        PROJECT_DIR / "static/images/qonys-emblem.svg",
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@pages_router.get("/apply", response_class=HTMLResponse)
def hostel_application_page(request: Request):
    try:
        current_user = require_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return RedirectResponse(url="/login?next=/apply", status_code=303)
        raise
    if current_user["role"] != "student":
        if current_user["role"] == "admin":
            return RedirectResponse(url="/admin", status_code=303)
        raise HTTPException(status_code=403, detail="Өтінішті тек студент аккаунты жібере алады")
    return FileResponse(PROJECT_DIR / "templates/hostel-application.html")


@applications_router.get("/hostel-application-profile")
def hostel_application_profile(current_user: dict = Depends(require_user)):
    if current_user["role"] != "student":
        raise HTTPException(status_code=403, detail="Өтінішті тек студент аккаунты жібере алады")
    with engine.connect() as connection:
        profile = connection.execute(text("""
            SELECT users.id AS user_id, users.full_name, users.email, students.phone,
                   students.room_id,
                   EXISTS (SELECT 1 FROM bookings
                           JOIN students AS booking_students ON booking_students.id = bookings.student_id
                           WHERE booking_students.user_id = users.id AND bookings.status = 'active') AS has_active_booking,
                   (SELECT status FROM applications
                    JOIN students AS application_students ON application_students.id = applications.student_id
                    WHERE application_students.user_id = users.id
                    ORDER BY applications.created_at DESC, applications.id DESC LIMIT 1) AS core_application_status,
                   COALESCE(
                       (SELECT status FROM hostel_applications
                        WHERE hostel_applications.user_id = users.id
                        ORDER BY created_at DESC, id DESC LIMIT 1),
                       (SELECT CASE applications.status
                               WHEN 'pending' THEN 'new'
                               WHEN 'approved' THEN 'approved'
                               WHEN 'rejected' THEN 'rejected'
                               ELSE NULL END
                        FROM applications JOIN students ON students.id = applications.student_id
                        WHERE students.user_id = users.id
                        ORDER BY applications.created_at DESC, applications.id DESC LIMIT 1)
                   ) AS application_status,
                   EXISTS (SELECT 1 FROM hostel_applications
                           WHERE hostel_applications.user_id = users.id) AS application_exists
            FROM users
            JOIN students ON students.user_id = users.id
            WHERE users.id = :user_id
        """), {"user_id": current_user["id"]}).mappings().first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Студент профилі табылмады")
    return dict(profile)


def _check_application_deadline(connection) -> None:
    deadline = connection.execute(text("""
        SELECT setting_value FROM hostel_portal_settings
        WHERE setting_key = 'application_deadline'
    """)).scalar_one_or_none()
    if deadline is None:
        return
    try:
        last_day = date.fromisoformat(deadline)
    except ValueError as error:
        raise HTTPException(status_code=503, detail="Өтініш қабылдау мерзімі дұрыс бапталмаған") from error
    if datetime.now(ZoneInfo("Asia/Qyzylorda")).date() > last_day:
        raise HTTPException(status_code=409, detail="Өтініш қабылдау мерзімі аяқталды")


@applications_router.post("/hostel-applications")
async def create_hostel_application(request: Request, current_user: dict = Depends(require_user)):
    if current_user["role"] != "student":
        raise HTTPException(status_code=403, detail="Өтінішті тек студент аккаунты жібере алады")
    fields, files = await _parse_application_multipart(request)
    if fields.get("consent") != "true":
        raise HTTPException(status_code=400, detail="Жеке деректерді өңдеуге келісім беріңіз")

    required_fields = ("iin", "university", "program", "study_year", "origin_city", "category", "guardian_submission")
    values = {key: fields.get(key, "").strip() for key in required_fields}
    if any(not values[key] for key in required_fields):
        raise HTTPException(status_code=400, detail="Міндетті жолдардың барлығын толтырыңыз")
    with engine.connect() as connection:
        profile = connection.execute(text("""
            SELECT students.id AS student_id, students.room_id,
                   users.full_name, users.email, students.phone
            FROM users JOIN students ON students.user_id = users.id
            WHERE users.id = :user_id
        """), {"user_id": current_user["id"]}).mappings().first()
        existing_application = connection.execute(text("""
            SELECT id, status FROM hostel_applications
            WHERE user_id = :user_id ORDER BY created_at DESC, id DESC LIMIT 1
        """), {"user_id": current_user["id"]}).mappings().first()
        core_application = connection.execute(text("""
            SELECT applications.status
            FROM applications JOIN students ON students.id = applications.student_id
            WHERE students.user_id = :user_id
            ORDER BY applications.created_at DESC, applications.id DESC LIMIT 1
        """), {"user_id": current_user["id"]}).mappings().first()
        active_booking = connection.execute(text("""
            SELECT 1 FROM bookings
            JOIN students ON students.id = bookings.student_id
            WHERE students.user_id = :user_id AND bookings.status = 'active'
            LIMIT 1
        """), {"user_id": current_user["id"]}).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Студент профилі табылмады")
    if profile["room_id"] is not None or active_booking is not None:
        raise HTTPException(status_code=409, detail="Белсенді бөлме бекітілген кезде жаңа өтініш жіберу мүмкін емес")
    can_resubmit_after_stay = (
        existing_application is not None
        and existing_application["status"] == "approved"
        and core_application is not None
        and core_application["status"] == "used"
    )
    if existing_application and existing_application["status"] != "rejected" and not can_resubmit_after_stay:
        raise HTTPException(status_code=409, detail="Өтінішіңіз қаралуда немесе қабылданған. Жеке кабинеттен мәртебесін көріңіз.")
    if core_application and core_application["status"] in {"pending", "approved"}:
        raise HTTPException(status_code=409, detail="Өтінішіңіз қаралуда немесе мақұлданған. Жеке кабинетті жаңартыңыз.")
    values.update({
        "full_name": profile["full_name"],
        "email": profile["email"],
        "phone": profile["phone"],
    })
    if len(values["full_name"]) < 2 or len(values["full_name"]) > 120:
        raise HTTPException(status_code=400, detail="Аты-жөнін дұрыс енгізіңіз")
    if not re.fullmatch(r"\d{12}", values["iin"]):
        raise HTTPException(status_code=400, detail="ЖСН 12 саннан тұруы керек")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", values["email"]) or len(values["email"]) > 254:
        raise HTTPException(status_code=400, detail="Email мекенжайын дұрыс енгізіңіз")
    if len(values["university"]) > 180 or len(values["program"]) > 140 or len(values["origin_city"]) > 100:
        raise HTTPException(status_code=400, detail="Енгізілген мәтін тым ұзын")
    phone = _normalize_kz_phone(values["phone"])
    try:
        study_year = int(values["study_year"])
    except ValueError:
        study_year = 0
    if study_year not in range(1, 9):
        raise HTTPException(status_code=400, detail="Оқу курсын таңдаңыз")
    category = values["category"]
    if category not in APPLICATION_CATEGORIES:
        raise HTTPException(status_code=400, detail="Өтініш санатын таңдаңыз")
    if values["guardian_submission"] not in {"present", "remote"}:
        raise HTTPException(status_code=400, detail="Ата-анаңыздың немесе заңды өкілдің қатысу жағдайын таңдаңыз")

    category_document = {
        "orphan": "orphan",
        "disability": "disability",
        "family_disability": "disability",
        "other_city": "residence",
        "statutory": "status",
    }.get(category)
    required_documents = {"identity", "property"}
    if category_document:
        required_documents.add(category_document)
    if values["guardian_submission"] == "remote":
        required_documents.add("power_of_attorney")
    if required_documents - files.keys():
        if "power_of_attorney" in required_documents - files.keys():
            raise HTTPException(status_code=400, detail="Ата-ана/заңды өкіл басқа елді мекенде болса, нотариалды сенімхатты тіркеңіз")
        raise HTTPException(status_code=400, detail="Таңдалған санатқа қажет құжаттарды тіркеңіз")
    application_id = secrets.token_hex(12)
    previous_application_id = existing_application["id"] if existing_application else None
    upload_dir = APPLICATION_UPLOADS / application_id
    content_types = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
    documents = []
    upload_dir.mkdir(parents=True, exist_ok=True)
    try:
        for key, uploaded in files.items():
            stored_name = f"{key}{uploaded['extension']}"
            (upload_dir / stored_name).write_bytes(uploaded["content"])
            documents.append({
                "key": key,
                "name": uploaded["name"],
                "stored_name": stored_name,
                "content_type": content_types[uploaded["extension"]],
                "size": len(uploaded["content"]),
            })
        with engine.begin() as connection:
            # Submission, decisions and placement all serialize on the student.
            # Pre-upload reads are advisory: eligibility may change while files
            # are validated/written or while this transaction waits for a lock.
            locked_student = connection.execute(text("""
                SELECT id, room_id FROM students WHERE user_id = :user_id FOR UPDATE
            """), {"user_id": current_user["id"]}).mappings().first()
            _check_application_deadline(connection)
            if locked_student is None:
                raise HTTPException(status_code=404, detail="Студент профилі табылмады")
            active_booking = connection.execute(text("""
                SELECT 1 FROM bookings WHERE student_id = :student_id AND status = 'active' LIMIT 1
            """), {"student_id": locked_student["id"]}).first()
            if locked_student["room_id"] is not None or active_booking is not None:
                raise HTTPException(status_code=409, detail="Белсенді бөлме бекітілген кезде жаңа өтініш жіберу мүмкін емес")
            core_application = connection.execute(text("""
                SELECT id, status FROM applications WHERE student_id = :student_id
                ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE
            """), {"student_id": locked_student["id"]}).mappings().first()
            existing_application = connection.execute(text("""
                SELECT id, status FROM hostel_applications WHERE user_id = :user_id
                ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE
            """), {"user_id": current_user["id"]}).mappings().first()
            can_resubmit_after_stay = (
                existing_application is not None and existing_application["status"] == "approved"
                and core_application is not None and core_application["status"] == "used"
            )
            if existing_application and existing_application["status"] != "rejected" and not can_resubmit_after_stay:
                raise HTTPException(status_code=409, detail="Өтінішіңіз қаралуда немесе қабылданған. Жеке кабинеттен мәртебесін көріңіз.")
            if core_application and core_application["status"] in {"pending", "approved"}:
                raise HTTPException(status_code=409, detail="Өтінішіңіз қаралуда немесе мақұлданған.")
            previous_application_id = existing_application["id"] if existing_application else None
            application_values = {
                "id": application_id,
                "user_id": current_user["id"],
                "student_id": locked_student["id"],
                "previous_application_id": previous_application_id,
                "full_name": values["full_name"],
                "iin": values["iin"],
                "email": values["email"].lower(),
                "phone": phone,
                "university": values["university"],
                "program": values["program"],
                "study_year": study_year,
                "origin_city": values["origin_city"],
                "category_key": category,
                "priority_group": 1 if category in PRIORITY_CATEGORIES else 2,
                "guardian_submission": values["guardian_submission"],
                "documents_json": json.dumps(documents, ensure_ascii=False),
            }
            if existing_application:
                updated = connection.execute(text("""
                    UPDATE hostel_applications
                    SET id = :id, full_name = :full_name, iin = :iin, email = :email,
                        phone = :phone, university = :university, program = :program,
                        study_year = :study_year, origin_city = :origin_city,
                        category_key = :category_key, priority_group = :priority_group,
                        guardian_submission = :guardian_submission,
                        documents_json = CAST(:documents_json AS JSONB),
                        status = 'new', created_at = NOW()
                    WHERE id = :previous_application_id AND user_id = :user_id
                        AND status IN ('rejected', 'approved')
                """), application_values)
                if updated.rowcount != 1:
                    raise HTTPException(status_code=409, detail="Өтініш мәртебесі өзгерді. Жеке кабинетті жаңартып көріңіз.")
            else:
                connection.execute(text("""
                    INSERT INTO hostel_applications
                        (id, user_id, full_name, iin, email, phone, university, program, study_year,
                         origin_city, category_key, priority_group, guardian_submission, documents_json, status)
                    VALUES
                        (:id, :user_id, :full_name, :iin, :email, :phone, :university, :program, :study_year,
                         :origin_city, :category_key, :priority_group, :guardian_submission,
                         CAST(:documents_json AS JSONB), 'new')
                """), application_values)

            # Each submission gets its own dated record for monthly reports.
            connection.execute(text("""
                INSERT INTO applications (student_id, status, student_note)
                VALUES (:student_id, 'pending', '')
            """), {"student_id": locked_student["id"]})
        if previous_application_id:
            shutil.rmtree(APPLICATION_UPLOADS / previous_application_id, ignore_errors=True)
    except IntegrityError as error:
        shutil.rmtree(upload_dir, ignore_errors=True)
        raise HTTPException(status_code=409, detail="Бұл аккаунттан өтініш бұрын жіберілген.") from error
    except Exception:
        shutil.rmtree(upload_dir, ignore_errors=True)
        raise

    return {
        "message": "Өтініш өңдеуге жіберілді",
        "application_id": application_id,
        "user_id": current_user["id"],
        "priority": category in PRIORITY_CATEGORIES,
    }

# REGISTRATION
class RegistrationCodeRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=100)
    phone: str = Field(min_length=7, max_length=24)
    password: str = Field(min_length=8, max_length=72)


class RegistrationVerifyRequest(BaseModel):
    email: str = Field(min_length=5, max_length=100)
    code: str = Field(min_length=6, max_length=6)


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class PasswordResetVerifyRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=8, max_length=72)


@auth_router.get("/register", response_class=HTMLResponse)
def register_page():
    return FileResponse(PROJECT_DIR / "templates/register.html")


@auth_router.get("/password-reset", response_class=HTMLResponse)
def password_reset_page():
    return FileResponse(PROJECT_DIR / "templates/password-reset.html")


def _normalize_kz_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if len(digits) == 10:
        digits = "7" + digits
    elif len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) != 11 or not digits.startswith("7"):
        raise HTTPException(status_code=422, detail="Қазақстан нөмірін +7 700 000 00 00 форматында енгізіңіз")
    return "+" + digits


def _email_settings() -> dict:
    email_provider = os.getenv("EMAIL_PROVIDER", "smtp").strip().lower()

    if email_provider == "resend":
        api_key = os.getenv("RESEND_API_KEY", "").strip()
        sender = os.getenv("RESEND_FROM", "").strip()
        missing = []
        if not api_key:
            missing.append("RESEND_API_KEY")
        if not sender:
            missing.append("RESEND_FROM")
        if missing:
            raise HTTPException(
                status_code=503,
                detail="Resend баптауы толық емес. .env файлына мына мәндерді енгізіңіз: " + ", ".join(missing) + ".",
            )
        return {
            "host": "smtp.resend.com",
            "port": 465,
            "username": "resend",
            "password": api_key,
            "sender": sender,
            "use_ssl": True,
            "use_tls": False,
        }

    if email_provider != "smtp":
        raise HTTPException(
            status_code=503,
            detail="EMAIL_PROVIDER мәні smtp немесе resend болуы керек.",
        )

    username = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()
    sender = os.getenv("SMTP_FROM", "").strip() or username
    domain = username.rsplit("@", 1)[-1].lower() if "@" in username else ""
    defaults = {
        "gmail.com": {"host": "smtp.gmail.com", "port": 587, "use_ssl": False, "use_tls": True},
        "mail.ru": {"host": "smtp.mail.ru", "port": 465, "use_ssl": True, "use_tls": False},
    }
    provider = defaults.get(domain, {})
    host = os.getenv("SMTP_HOST", "").strip() or provider.get("host", "")
    port_value = os.getenv("SMTP_PORT", "").strip() or str(provider.get("port", 0))
    try:
        port = int(port_value)
    except ValueError:
        port = 0

    missing = []
    if not username:
        missing.append("SMTP_USER")
    if not password:
        missing.append("SMTP_PASSWORD")
    if not sender:
        missing.append("SMTP_FROM")
    if missing:
        raise HTTPException(
            status_code=503,
            detail=".env файлына мына SMTP мәндерін енгізіңіз: " + ", ".join(missing) + ". Gmail/Mail.ru сервері автоматты таңдалады.",
        )
    if not host or not 1 <= port <= 65535:
        raise HTTPException(
            status_code=503,
            detail="SMTP_HOST және SMTP_PORT мәндерін .env файлына енгізіңіз.",
        )

    use_ssl_value = os.getenv("SMTP_USE_SSL", "").strip().lower()
    use_tls_value = os.getenv("SMTP_USE_TLS", "").strip().lower()
    use_ssl = use_ssl_value == "true" if use_ssl_value else provider.get("use_ssl", False)
    use_tls = use_tls_value == "true" if use_tls_value else provider.get("use_tls", not use_ssl)
    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "sender": sender,
        "use_ssl": use_ssl,
        "use_tls": use_tls,
    }



def _send_registration_email(email: str, code: str) -> None:
    settings = _email_settings()
    message = EmailMessage()
    message["Subject"] = "QONYS.kz — email растау коды"
    message["From"] = settings["sender"]
    message["To"] = email
    message.set_content(
        f"QONYS.kz тіркелу коды: {code}\n\n"
        "Код 5 минут жарамды. Егер тіркелуді өзіңіз бастамасаңыз, бұл хатты елемеңіз."
    )
    try:
        if settings["use_ssl"]:
            smtp = smtplib.SMTP_SSL(
                settings["host"], settings["port"], timeout=15,
                context=ssl.create_default_context(),
            )
        else:
            smtp = smtplib.SMTP(settings["host"], settings["port"], timeout=15)
        with smtp:
            smtp.ehlo()
            if settings["use_tls"] and not settings["use_ssl"]:
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            smtp.login(settings["username"], settings["password"])
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ssl.SSLError):
        raise HTTPException(status_code=502, detail="Email растау коды жіберілмеді. Email провайдерінің баптауын және Resend доменінің расталғанын тексеріңіз.")


def _registration_code_hash(email: str, code: str) -> str:
    return hmac.new(
        _session_secret().encode("utf-8"),
        f"registration-email:{email}:{code}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _password_reset_code_hash(email: str, code: str) -> str:
    return hmac.new(
        _session_secret().encode("utf-8"),
        f"password-reset:{email}:{code}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _send_password_reset_email(email: str, code: str) -> None:
    settings = _email_settings()
    message = EmailMessage()
    message["Subject"] = "QONYS.kz — Құпиясөзді қалпына келтіру коды"
    message["From"] = settings["sender"]
    message["To"] = email
    message.set_content(
        f"QONYS.kz құпиясөзді қалпына келтіру коды: {code}\n\n"
        "Код 5 минут жарамды. Егер бұл әрекетті өзіңіз бастамасаңыз, хатты елемеңіз."
    )
    try:
        if settings["use_ssl"]:
            smtp = smtplib.SMTP_SSL(settings["host"], settings["port"], timeout=15, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(settings["host"], settings["port"], timeout=15)
        with smtp:
            smtp.ehlo()
            if settings["use_tls"] and not settings["use_ssl"]:
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            smtp.login(settings["username"], settings["password"])
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ssl.SSLError):
        raise HTTPException(status_code=502, detail="Қалпына келтіру коды жіберілмеді. Email серверінің баптауын тексеріңіз.")


@auth_router.post("/password-reset/send-code")
def send_password_reset_code(request: Request, body: PasswordResetRequest):
    email = body.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Email мекенжайын дұрыс енгізіңіз")
    _rate_limit("password-reset-send", _request_ip(request), limit=5, window_seconds=3600)
    with engine.connect() as connection:
        matching_users = connection.execute(text("SELECT id FROM users WHERE lower(email) = :email ORDER BY id LIMIT 2"), {"email": email}).scalars().all()
    if len(matching_users) != 1:
        return {"message": "Егер бұл email аккаунтқа тіркелген болса, қалпына келтіру коды жіберіледі."}
    code = f"{secrets.randbelow(1_000_000):06d}"
    _send_password_reset_email(email, code)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO password_reset_verifications (email, code_hash, expires_at, last_sent_at, attempts)
            VALUES (:email, :code_hash, :expires_at, :last_sent_at, 0)
            ON CONFLICT (email) DO UPDATE SET
                code_hash = EXCLUDED.code_hash,
                expires_at = EXCLUDED.expires_at,
                last_sent_at = EXCLUDED.last_sent_at,
                attempts = 0
        """), {
            "email": email, "code_hash": _password_reset_code_hash(email, code),
            "expires_at": now + timedelta(minutes=5), "last_sent_at": now,
        })
    return {"message": "Егер бұл email аккаунтқа тіркелген болса, қалпына келтіру коды жіберіледі."}


@auth_router.post("/password-reset/verify")
def verify_password_reset(body: PasswordResetVerifyRequest, request: Request):
    email, code = body.email.strip().lower(), body.code.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or not re.fullmatch(r"\d{6}", code):
        raise HTTPException(status_code=422, detail="Email мен 6 таңбалы кодты дұрыс енгізіңіз")
    if len(body.new_password.encode("utf-8")) > 72:
        raise HTTPException(status_code=422, detail="Жаңа құпиясөз 72 байттан аспауы керек")
    _rate_limit("password-reset-verify", _request_ip(request), limit=10, window_seconds=600)
    now = datetime.now(timezone.utc)
    verification_error = None
    with engine.begin() as connection:
        pending = connection.execute(text("""
            SELECT code_hash, expires_at, attempts
            FROM password_reset_verifications WHERE email = :email FOR UPDATE
        """), {"email": email}).mappings().first()
        if pending is None:
            verification_error = (400, "Код жарамсыз немесе мерзімі өткен. Жаңа код сұраңыз.")
        elif pending["expires_at"] <= now:
            connection.execute(text("DELETE FROM password_reset_verifications WHERE email = :email"), {"email": email})
            verification_error = (400, "Кодтың мерзімі өтті. Жаңа код сұраңыз.")
        elif pending["attempts"] >= 5:
            verification_error = (429, "Кодты енгізу әрекеті шектен асты. Жаңа код сұраңыз.")
        elif not hmac.compare_digest(pending["code_hash"], _password_reset_code_hash(email, code)):
            connection.execute(text("UPDATE password_reset_verifications SET attempts = attempts + 1 WHERE email = :email"), {"email": email})
            verification_error = (400, "Код дұрыс емес")
        else:
            matching_users = connection.execute(text("""
                SELECT id FROM users WHERE lower(email) = :email ORDER BY id LIMIT 2 FOR UPDATE
            """), {"email": email}).scalars().all()
            if len(matching_users) != 1:
                verification_error = (400, "Код жарамсыз немесе мерзімі өткен. Жаңа код сұраңыз.")
            else:
                connection.execute(text("""
                    UPDATE users SET password_hash = :password_hash WHERE id = :user_id
                """), {"password_hash": pwd_context.hash(body.new_password), "user_id": matching_users[0]})
            connection.execute(text("DELETE FROM password_reset_verifications WHERE email = :email"), {"email": email})
    if verification_error:
        raise HTTPException(status_code=verification_error[0], detail=verification_error[1])
    return {"message": "Құпиясөз жаңартылды"}


def _mask_email(email: str) -> str:
    local, separator, domain = email.partition("@")
    if not separator:
        return "***"
    return (local[:1] or "*") + "***@" + domain


def _validate_registration_email(email: str) -> None:
    if not re.fullmatch(r"[^@\s]+@(gmail\.com|mail\.ru)", email):
        raise HTTPException(status_code=422, detail="Email тек @gmail.com немесе @mail.ru доменімен аяқталуы керек")


@auth_router.post("/register/send-code")
def send_registration_code(user: RegistrationCodeRequest, request: Request):
    full_name = user.full_name.strip()
    email = user.email.strip().lower()
    phone = _normalize_kz_phone(user.phone)
    if len(user.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=422, detail="Құпиясөз 72 байттан аспауы керек")
    _rate_limit("register-send-code", _request_ip(request), limit=8, window_seconds=60)
    if len(full_name) < 2:
        raise HTTPException(status_code=422, detail="Аты-жөніңізді толық енгізіңіз")
    _validate_registration_email(email)
    _email_settings()
    _session_secret()
    now = datetime.now(timezone.utc)
    with engine.connect() as connection:
        existing_user = connection.execute(
            text("SELECT id FROM users WHERE lower(email) = :email LIMIT 1"),
            {"email": email},
        ).first()
        if existing_user is not None:
            raise HTTPException(status_code=409, detail="Бұл email бұрын тіркелген. Кіру бетіне өтіңіз.")
        existing_code = connection.execute(text("""
            SELECT last_sent_at, window_started_at, send_count
            FROM email_registration_verifications WHERE email = :email
        """), {"email": email}).mappings().first()

    if existing_code is not None:
        seconds_since_send = (now - existing_code["last_sent_at"]).total_seconds()
        if seconds_since_send < 60:
            wait_seconds = max(1, 60 - int(seconds_since_send))
            raise HTTPException(status_code=429, detail=f"Жаңа кодты {wait_seconds} секундтан кейін сұраңыз.")
        if now - existing_code["window_started_at"] < timedelta(hours=1) and existing_code["send_count"] >= 5:
            raise HTTPException(status_code=429, detail="Бұл email-ге бір сағатта 5 код жіберілді. Кейінірек қайталап көріңіз.")

    code = f"{secrets.randbelow(1_000_000):06d}"
    password_hash = pwd_context.hash(user.password)
    _send_registration_email(email, code)

    if existing_code is None or now - existing_code["window_started_at"] >= timedelta(hours=1):
        window_started_at = now
        send_count = 1
    else:
        window_started_at = existing_code["window_started_at"]
        send_count = existing_code["send_count"] + 1

    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO email_registration_verifications
                (email, full_name, phone, password_hash, code_hash, expires_at,
                 last_sent_at, window_started_at, send_count, attempts)
            VALUES
                (:email, :full_name, :phone, :password_hash, :code_hash, :expires_at,
                 :last_sent_at, :window_started_at, :send_count, 0)
            ON CONFLICT (email) DO UPDATE SET
                full_name = EXCLUDED.full_name,
                phone = EXCLUDED.phone,
                password_hash = EXCLUDED.password_hash,
                code_hash = EXCLUDED.code_hash,
                expires_at = EXCLUDED.expires_at,
                last_sent_at = EXCLUDED.last_sent_at,
                window_started_at = EXCLUDED.window_started_at,
                send_count = EXCLUDED.send_count,
                attempts = 0
        """), {
            "email": email,
            "full_name": full_name,
            "phone": phone,
            "password_hash": password_hash,
            "code_hash": _registration_code_hash(email, code),
            "expires_at": now + timedelta(minutes=5),
            "last_sent_at": now,
            "window_started_at": window_started_at,
            "send_count": send_count,
        })

    return {
        "message": "Растау коды email-ге жіберілді",
        "email_hint": _mask_email(email),
        "expires_in": 300,
        "resend_after": 60,
    }


@auth_router.post("/register/verify")
def verify_registration_code(user: RegistrationVerifyRequest, response: Response):
    email = user.email.strip().lower()
    code = user.code.strip()
    _validate_registration_email(email)
    if not re.fullmatch(r"\d{6}", code):
        raise HTTPException(status_code=422, detail="6 таңбалы email кодын енгізіңіз")
    now = datetime.now(timezone.utc)
    invalid = False
    expired = False
    attempts_exhausted = False
    email_taken = False
    new_user = None
    try:
        with engine.begin() as connection:
            pending = connection.execute(text("""
                SELECT full_name, phone, password_hash, code_hash, expires_at, attempts
                FROM email_registration_verifications WHERE email = :email FOR UPDATE
            """), {"email": email}).mappings().first()
            if pending is None:
                invalid = True
            elif pending["expires_at"] <= now:
                connection.execute(text("DELETE FROM email_registration_verifications WHERE email = :email"), {"email": email})
                expired = True
            elif pending["attempts"] >= 5:
                attempts_exhausted = True
            elif not hmac.compare_digest(pending["code_hash"], _registration_code_hash(email, code)):
                connection.execute(text("""
                    UPDATE email_registration_verifications SET attempts = attempts + 1 WHERE email = :email
                """), {"email": email})
                invalid = True
            else:
                duplicate = connection.execute(
                    text("SELECT id FROM users WHERE lower(email) = :email LIMIT 1"),
                    {"email": email},
                ).first()
                if duplicate is not None:
                    connection.execute(text("DELETE FROM email_registration_verifications WHERE email = :email"), {"email": email})
                    email_taken = True
                else:
                    result = connection.execute(text("""
                        INSERT INTO users (full_name, email, password_hash, role)
                        VALUES (:full_name, :email, :password_hash, 'student')
                        RETURNING id, full_name, email, role
                    """), {
                        "full_name": pending["full_name"],
                        "email": email,
                        "password_hash": pending["password_hash"],
                    })
                    new_user = result.mappings().one()
                    connection.execute(text("""
                        INSERT INTO students (user_id, phone, room_id)
                        VALUES (:user_id, :phone, NULL)
                    """), {"user_id": new_user["id"], "phone": pending["phone"]})
                    connection.execute(text("DELETE FROM email_registration_verifications WHERE email = :email"), {"email": email})
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Бұл email бұрын тіркелген. Кіру бетіне өтіңіз.") from error

    if expired:
        raise HTTPException(status_code=400, detail="Кодтың мерзімі өтті. Жаңа код сұраңыз.")
    if attempts_exhausted:
        raise HTTPException(status_code=429, detail="Қате код тым көп енгізілді. Жаңа код сұраңыз.")
    if email_taken:
        raise HTTPException(status_code=409, detail="Бұл email бұрын тіркелген. Кіру бетіне өтіңіз.")
    if invalid or new_user is None:
        raise HTTPException(status_code=400, detail="Email коды қате немесе мерзімі өткен.")

    _set_session_cookie(response, new_user["id"])
    return {
        "user_id": new_user["id"],
        "full_name": new_user["full_name"],
        "email": new_user["email"],
        "role": new_user["role"],
    }

#LOGIN
class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=72)
    

@auth_router.post("/login")
def login(user: LoginRequest, response: Response, request: Request):
    email = user.email.strip().lower()
    ip = _request_ip(request)
    _rate_limit("login-ip", ip, limit=30, window_seconds=60)
    if _login_failure_blocked(ip, email):
        raise HTTPException(status_code=429, detail="Кіру мүмкін болмады. Біраздан кейін қайталаңыз.")
    if len(user.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=401, detail="Email немесе құпиясөз қате. Әкімші болсаңыз, /admin/login бетін қолданыңыз.")

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    id,
                    full_name,
                    email,
                    password_hash,
                    role
                FROM users
                WHERE lower(email) = :email
            """),
            {
                "email": email
            }
        )

        db_user = result.mappings().first()

    if db_user is None or db_user["role"] != "student":
        _record_login_failure(ip, email)
        raise HTTPException(status_code=401, detail="Email немесе құпиясөз қате. Әкімші болсаңыз, /admin/login бетін қолданыңыз.")

    if not db_user["password_hash"] or not pwd_context.verify(user.password, db_user["password_hash"]):
        _record_login_failure(ip, email)
        raise HTTPException(status_code=401, detail="Email немесе құпиясөз қате. Әкімші болсаңыз, /admin/login бетін қолданыңыз.")

    _clear_login_failures(ip, email)
    _set_session_cookie(response, db_user["id"])

    return {
        "message": "Login сәтті орындалды",
        "user_id": db_user["id"],
        "full_name": db_user["full_name"],
        "email": db_user["email"],
        "role": db_user["role"]
    }


@admin_auth_router.get("/admin/login", response_class=HTMLResponse)
def admin_login_page():
    return FileResponse(PROJECT_DIR / "templates/admin-login.html")


@admin_auth_router.post("/admin/login")
def admin_login(user: LoginRequest, response: Response, request: Request):
    email = user.email.strip().lower()
    ip = _request_ip(request)
    _rate_limit("login-ip", ip, limit=30, window_seconds=60)
    if _login_failure_blocked(ip, email):
        raise HTTPException(status_code=429, detail="Кіру мүмкін болмады. Біраздан кейін қайталаңыз.")
    if len(user.password.encode("utf-8")) > 72:
        _record_login_failure(ip, email)
        raise HTTPException(status_code=401, detail="Email немесе құпиясөз қате")
    with engine.connect() as connection:
        db_user = connection.execute(text("""
            SELECT id, full_name, email, password_hash, role
            FROM users WHERE lower(email) = :email
        """), {"email": email}).mappings().first()
    if db_user is None or db_user["role"] != "admin" or not db_user["password_hash"] or not pwd_context.verify(user.password, db_user["password_hash"]):
        _record_login_failure(ip, email)
        raise HTTPException(status_code=401, detail="Email немесе құпиясөз қате")
    _clear_login_failures(ip, email)
    _set_session_cookie(response, db_user["id"], admin=True)
    return {"message": "Әкімші ретінде кірдіңіз", "user_id": db_user["id"], "full_name": db_user["full_name"], "email": db_user["email"], "role": db_user["role"]}


@auth_router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=SESSION_COOKIE, path="/")
    return {"message": "Жүйеден шықтыңыз"}


@admin_auth_router.post("/admin/logout")
def admin_logout(response: Response):
    response.delete_cookie(key=ADMIN_SESSION_COOKIE, path="/")
    return {"message": "Жүйеден шықтыңыз"}
    
# =========================================
# ROOMS
# =========================================

@rooms_router.get("/rooms")
def get_rooms(current_user: dict = Depends(require_any_user)):
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT * FROM rooms")
        )

        rooms = result.mappings().all()

    return rooms


class RoomCreate(BaseModel):
    room_number: str = Field(min_length=1, max_length=20)
    floor: int = Field(ge=0)
    capacity: int = Field(gt=0)
    price: float = Field(gt=0, allow_inf_nan=False, le=99999999.99)
    status: Literal["available", "occupied", "maintenance"] = "available"

    @field_validator("room_number")
    @classmethod
    def clean_room_number(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Бөлме нөмірін енгізіңіз")
        return value


class RoomUpdate(BaseModel):
    room_number: str = Field(min_length=1, max_length=20)
    floor: int = Field(ge=0)
    capacity: int = Field(gt=0)
    price: float = Field(gt=0, allow_inf_nan=False, le=99999999.99)
    status: Literal["available", "occupied", "maintenance"] | None = None

    @field_validator("room_number")
    @classmethod
    def clean_room_number(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Бөлме нөмірін енгізіңіз")
        return value


@rooms_router.post("/rooms")
def create_room(
    room: RoomCreate,
    current_user: dict = Depends(require_admin),
):
    try:
        with engine.begin() as connection:
            result = connection.execute(text("""
                INSERT INTO rooms (room_number, floor, capacity, price, status)
                VALUES (:room_number, :floor, :capacity, :price, :status)
                RETURNING *
            """), {
                "room_number": room.room_number,
                "floor": room.floor,
                "capacity": room.capacity,
                "price": room.price,
                "status": room.status,
            })
            new_room = dict(result.mappings().one())
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Бұл бөлме нөмірі бұрыннан бар") from error
    return new_room

@rooms_router.put("/rooms/{room_id}")
def update_room(
    room_id: int,
    room: RoomUpdate,
    current_user: dict = Depends(require_admin),
):
    try:
        with engine.begin() as connection:
            current_room = connection.execute(text("SELECT id, status FROM rooms WHERE id = :room_id FOR UPDATE"), {"room_id": room_id}).mappings().first()
            if current_room is None:
                raise HTTPException(status_code=404, detail="Бөлме табылмады")
            occupied = connection.execute(text("SELECT COUNT(*) FROM students WHERE room_id = :room_id"), {"room_id": room_id}).scalar_one()
            if room.capacity < occupied:
                raise HTTPException(status_code=409, detail=f"Сыйымдылықты осы бөлмедегі {occupied} студенттен аз етіп қоюға болмайды")
            requested_status = room.status
            if requested_status is None and current_room["status"] == "maintenance":
                requested_status = "maintenance"
            connection.execute(text("""
                UPDATE rooms
                SET room_number = :room_number, floor = :floor, capacity = :capacity, price = :price,
                    status = CASE
                        WHEN :requested_status = 'maintenance' THEN 'maintenance'
                        WHEN :occupied >= :capacity THEN 'occupied'
                        ELSE 'available'
                    END
                WHERE id = :room_id
            """), {
                "room_id": room_id,
                "room_number": room.room_number,
                "floor": room.floor,
                "capacity": room.capacity,
                "price": room.price,
                "requested_status": requested_status,
                "occupied": occupied,
            })
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Бұл бөлме нөмірі бұрыннан бар") from error

    return {
        "message": "Бөлме сәтті өзгертілді",
        "room_id": room_id
    }
    
# ================================
# DELETE ROOM
# ================================

@rooms_router.delete("/rooms/{room_id}")
def delete_room(
    room_id: int,
    current_user: dict = Depends(require_admin),
):

    try:
      with engine.begin() as connection:

        # Бөлме бар ма?
        room_result = connection.execute(
            text("""
                SELECT id
                FROM rooms
                WHERE id = :room_id
                FOR UPDATE
            """),
            {
                "room_id": room_id
            }
        )

        room = room_result.mappings().first()

        if room is None:
            raise HTTPException(
                status_code=404,
                detail="Бөлме табылмады"
            )

        # Бөлмеде студент бар ма?
        student_result = connection.execute(
            text("""
                SELECT id
                FROM students
                WHERE room_id = :room_id
                LIMIT 1
            """),
            {
                "room_id": room_id
            }
        )

        student = student_result.mappings().first()

        if student is not None:
            raise HTTPException(
                status_code=400,
                detail="Бұл бөлмеде студент бар. Алдымен студентті шығарыңыз."
            )

        booking_count = connection.execute(
            text("SELECT COUNT(*) FROM bookings WHERE room_id = :room_id"),
            {"room_id": room_id},
        ).scalar_one()
        if booking_count:
            raise HTTPException(
                status_code=409,
                detail="Бұл бөлмеге тұру тарихы тіркелген. Тарихты сақтау үшін бөлмені өшіру мүмкін емес.",
            )

        # Бөлмені өшіру
        connection.execute(
            text("""
                DELETE FROM rooms
                WHERE id = :room_id
            """),
            {
                "room_id": room_id
            }
        )

    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Бұл бөлмеге тұру тарихы немесе студент байланыстырылған. Бөлмені өшіру мүмкін емес.") from error

    return {
        "message": "Бөлме сәтті өшірілді",
        "room_id": room_id
    }


@rooms_router.get("/available-rooms")
def get_available_rooms(current_user: dict = Depends(require_student)):
    with engine.connect() as connection:
        student = connection.execute(text("SELECT id, room_id FROM students WHERE user_id = :user_id"),
                                     {"user_id": current_user["id"]}).mappings().first()
        _require_selection_approval(connection, student)
        percent = _approved_discount(connection, current_user["id"])
        result = connection.execute(
            text("""
                SELECT rooms.*,
                    rooms.capacity - (
                        SELECT COUNT(*) FROM students
                        WHERE students.room_id = rooms.id
                    ) AS available_places
                FROM rooms
                WHERE status IN ('available', 'occupied')
                AND (
                    SELECT COUNT(*) FROM students
                    WHERE students.room_id = rooms.id
                ) < rooms.capacity
                ORDER BY floor, room_number
            """)
        )

        rooms = result.mappings().all()

    return [{**dict(room), **_placement_quote(room["price"], percent)} for room in rooms]


# =========================================
# STUDENTS - admin creation is intentionally removed.

@pages_router.get("/students")
def get_students(current_user: dict = Depends(require_admin)):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    students.id,
                    users.full_name,
                    users.email,
                    students.phone,
                    students.room_id
                FROM students
                JOIN users
                    ON students.user_id = users.id
            """)
        )

        students = result.mappings().all()

    return students


def _placement_quote(base_amount, discount_percent=0):
    base = Decimal(str(base_amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    percent = Decimal(str(discount_percent))
    amount = (base * (Decimal("100") - percent) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"base_amount": base, "discount_percent": percent, "amount_due": amount}


def _require_selection_approval(connection, student, *, lock=False):
    if student is None:
        raise HTTPException(status_code=404, detail="Студент профилі табылмады")
    if student["room_id"] is not None or connection.execute(text("""
        SELECT 1 FROM bookings WHERE student_id = :student_id AND status = 'active' LIMIT 1
    """), {"student_id": student["id"]}).first():
        raise HTTPException(status_code=409, detail="Студентке бөлме бұрын бекітілген")
    application = connection.execute(text("""
        SELECT id, status FROM applications WHERE student_id = :student_id
        ORDER BY created_at DESC, id DESC LIMIT 1
    """ + (" FOR UPDATE" if lock else "")), {"student_id": student["id"]}).mappings().first()
    if application is None or application["status"] != "approved":
        raise HTTPException(status_code=403, detail="Бөлме таңдау үшін өтініш әкімшілік тарапынан қабылдануы керек")
    return application


def _approved_discount(connection, user_id):
    # Only the latest reviewed document category can earn a discount.
    # Never fall back to an older approval when newer documents were rejected.
    application = connection.execute(text("""
        SELECT category_key, status FROM hostel_applications WHERE user_id = :user_id
        ORDER BY created_at DESC, id DESC LIMIT 1
    """), {"user_id": user_id}).mappings().first()
    if application is None or application["status"] != "approved" or application["category_key"] not in PRIORITY_CATEGORIES:
        return Decimal("0")
    return connection.execute(text("""
        SELECT discount_percent FROM hostel_category_discounts WHERE category_key = :category_key
    """), {"category_key": application["category_key"]}).scalar_one_or_none() or Decimal("0")


def _assign_application_room(connection, *, application_id, student, room_id, check_in, check_out, discount_percent):
    if room_id is None:
        raise HTTPException(status_code=422, detail="Өтінішті мақұлдау үшін бөлмені таңдаңыз")
    if check_in < date.today() or (check_out is not None and check_out <= check_in):
        raise HTTPException(status_code=422, detail="Тұру күндерін дұрыс таңдаңыз")
    if student["room_id"] is not None or connection.execute(text("""
        SELECT 1 FROM bookings WHERE student_id = :student_id AND status = 'active' LIMIT 1
    """), {"student_id": student["id"]}).first():
        raise HTTPException(status_code=409, detail="Студентке бөлме бұрын бекітілген")
    room = connection.execute(text("""
        SELECT id, status, capacity, price FROM rooms WHERE id = :room_id FOR UPDATE
    """), {"room_id": room_id}).mappings().first()
    if room is None:
        raise HTTPException(status_code=404, detail="Бөлме табылмады")
    if room["status"] not in {"available", "occupied"}:
        raise HTTPException(status_code=409, detail="Бұл бөлмеге орналастыру уақытша тоқтатылған")
    occupied = connection.execute(text("SELECT COUNT(*) FROM students WHERE room_id = :room_id"), {"room_id": room_id}).scalar_one()
    if occupied >= room["capacity"]:
        raise HTTPException(status_code=409, detail="Бөлмедегі орын толық")
    quote = _placement_quote(room["price"], discount_percent)
    placement = connection.execute(text("""
        INSERT INTO bookings (student_id, room_id, check_in, check_out, status,
                              application_id, base_amount, discount_percent, amount_due)
        VALUES (:student_id, :room_id, :check_in, :check_out, 'active',
                :application_id, :base_amount, :discount_percent, :amount_due)
        RETURNING id, room_id, check_in, check_out, base_amount, discount_percent, amount_due
    """), {"student_id": student["id"], "room_id": room_id, "check_in": check_in,
           "check_out": check_out, "application_id": application_id, **quote}).mappings().one()
    connection.execute(text("UPDATE students SET room_id = :room_id WHERE id = :student_id"), {"student_id": student["id"], "room_id": room_id})
    connection.execute(text("""
        UPDATE rooms SET status = CASE
            WHEN (SELECT COUNT(*) FROM students WHERE room_id = :room_id) >= capacity THEN 'occupied'
            ELSE 'available' END WHERE id = :room_id
    """), {"room_id": room_id})
    return dict(placement)


@applications_router.get("/admin/category-discounts")
def get_category_discounts(current_user: dict = Depends(require_admin)):
    with engine.connect() as connection:
        stored = dict(connection.execute(text("SELECT category_key, discount_percent FROM hostel_category_discounts")).all())
    return {"categories": [{"key": key, "label": label, "discount_percent": stored.get(key, Decimal("0"))}
                           for key, label in APPLICATION_CATEGORIES.items() if key in PRIORITY_CATEGORIES]}


@applications_router.put("/admin/category-discounts")
def update_category_discounts(body: CategoryDiscountsUpdate, current_user: dict = Depends(require_admin)):
    with engine.begin() as connection:
        for key, percent in body.discounts.items():
            connection.execute(text("""
                INSERT INTO hostel_category_discounts (category_key, discount_percent, updated_by)
                VALUES (:key, :percent, :admin_id)
                ON CONFLICT (category_key) DO UPDATE SET discount_percent = EXCLUDED.discount_percent,
                    updated_by = EXCLUDED.updated_by, updated_at = NOW()
            """), {"key": key, "percent": percent, "admin_id": current_user["id"]})
    return {"message": "Санаттардың жеңілдіктері сақталды"}


@pages_router.get("/admin/discounts", response_class=HTMLResponse)
def admin_discounts_page(request: Request):
    return _admin_html("admin-discounts.html", request)


class StudentApplicationCreate(BaseModel):
    student_note: str = Field(default="", max_length=2000)


class ApplicationDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=2000)
    reason_code: Literal["additional_documents", "invalid_document", "missing_document", "category_unconfirmed", "other"] | None = None
    language: Literal["kk", "ru", "en"] = "kk"
    room_id: int | None = Field(default=None, gt=0)
    check_in: date = Field(default_factory=date.today)
    check_out: date | None = None


APPLICATION_REJECTION_MESSAGES = {
    "additional_documents": {
        "kk": "Қосымша құжат қажет. Өтінішті толықтыру үшін сұралған құжаттарды тіркеп, қайта жіберіңіз.",
        "ru": "Нужны дополнительные документы. Приложите запрошенные документы и отправьте заявление повторно.",
        "en": "Additional documents are required. Attach the requested documents and resubmit your application.",
    },
    "invalid_document": {
        "kk": "Жүктелген құжат дұрыс емес немесе оқылмайды. Құжаттың анық көшірмесін қайта жүктеңіз.",
        "ru": "Загруженный документ некорректен или не читается. Загрузите его чёткую копию повторно.",
        "en": "The uploaded document is invalid or unreadable. Upload a clear copy of the document.",
    },
    "missing_document": {
        "kk": "Қажетті құжат тіркелмеген. Құжатты қосып, өтінішті қайта жіберіңіз.",
        "ru": "Не приложен обязательный документ. Добавьте его и отправьте заявление повторно.",
        "en": "A required document is missing. Attach it and resubmit your application.",
    },
    "category_unconfirmed": {
        "kk": "Өтініштегі санатты растайтын құжат сәйкес келмейді. Дұрыс құжатты тіркеңіз немесе санатты түзетіңіз.",
        "ru": "Документ не подтверждает указанную категорию. Приложите подходящий документ или исправьте категорию.",
        "en": "The document does not verify the selected category. Attach the correct document or update the category.",
    },
}


def _application_rejection_message(reason_code: str | None, comment: str, language: str) -> str:
    code = reason_code or "other"
    if code == "other":
        return comment.strip()
    message = APPLICATION_REJECTION_MESSAGES[code][language]
    detail = comment.strip()
    if detail:
        prefix = (
            "Қосымша түсіндірме: " if language == "kk"
            else "Additional note: " if language == "en"
            else "Комментарий администратора: "
        )
        message = f"{message}\n\n{prefix}{detail}"
    return message


def _notify_application_rejection(connection, user_id: int, application_id: str | int, message: str, language: str):
    title = (
        "Өтініш қабылданбады" if language == "kk"
        else "Application rejected" if language == "en"
        else "Заявление отклонено"
    )
    connection.execute(text("""
        INSERT INTO hostel_notifications (user_id, category, title, message, link)
        VALUES (:user_id, 'application', :title, :message, '/student/notifications')
    """), {"user_id": user_id, "title": title,
           "message": f"Өтініш №{application_id}: {message}" if language == "kk"
                      else f"Application #{application_id}: {message}" if language == "en"
                      else f"Заявление №{application_id}: {message}"})


@applications_router.post("/applications")
def submit_application(
    body: StudentApplicationCreate,
    current_user: dict = Depends(require_student),
):
    note = body.student_note.strip()
    with engine.begin() as connection:
        _check_application_deadline(connection)
        student = connection.execute(text("""
            SELECT id, room_id FROM students WHERE user_id = :user_id FOR UPDATE
        """), {"user_id": current_user["id"]}).mappings().first()
        if student is None:
            raise HTTPException(status_code=404, detail="Студент профилі табылмады")
        if student["room_id"] is not None or connection.execute(text("""
            SELECT 1 FROM bookings WHERE student_id = :student_id AND status = 'active' LIMIT 1
        """), {"student_id": student["id"]}).first():
            raise HTTPException(status_code=409, detail="Бөлме бекітілген кезде жаңа өтініш жіберу мүмкін емес")
        try:
            row = connection.execute(text("""
                INSERT INTO applications (student_id, student_note)
                VALUES (:student_id, :student_note)
                RETURNING id, student_id, status, student_note, admin_comment, created_at, decided_at
            """), {"student_id": student["id"], "student_note": note}).mappings().one()
        except IntegrityError as error:
            raise HTTPException(status_code=409, detail="Өтінішіңіз қаралуда немесе мақұлданған") from error
    return dict(row)


@applications_router.get("/applications")
def list_applications(request: Request, status: str | None = None, area: Literal["student", "admin"] | None = None, current_user: dict = Depends(require_user)):
    if area == "student":
        current_user = _user_from_token(request.cookies.get(SESSION_COOKIE), "student")
    elif area == "admin":
        current_user = _user_from_token(request.cookies.get(ADMIN_SESSION_COOKIE), "admin")
    if current_user is None:
        raise HTTPException(status_code=401, detail="Алдымен жүйеге кіріңіз")
    if status is not None and status not in {"pending", "approved", "rejected", "used"}:
        raise HTTPException(status_code=422, detail="Өтініш мәртебесі дұрыс емес")
    with engine.connect() as connection:
        if current_user["role"] == "admin":
            query = """
                SELECT applications.id, applications.student_id, applications.status,
                       applications.student_note, applications.admin_comment, applications.created_at,
                       applications.decided_at, users.full_name, users.email, students.phone,
                       rooms.room_number
                FROM applications
                JOIN students ON students.id = applications.student_id
                JOIN users ON users.id = students.user_id
                LEFT JOIN rooms ON rooms.id = students.room_id
                WHERE (:status IS NULL OR applications.status = :status)
                ORDER BY CASE applications.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                         applications.created_at ASC
            """
            rows = connection.execute(text(query), {"status": status}).mappings().all()
        else:
            rows = connection.execute(text("""
                SELECT applications.id, applications.student_id, applications.status,
                       applications.student_note, applications.admin_comment, applications.created_at,
                       applications.decided_at
                FROM applications JOIN students ON students.id = applications.student_id
                WHERE students.user_id = :user_id
                ORDER BY applications.created_at DESC, applications.id DESC
            """), {"user_id": current_user["id"]}).mappings().all()
    return {"applications": [dict(row) for row in rows]}


@applications_router.put("/applications/{application_id}/decide")
def decide_application(application_id: int, body: ApplicationDecision, current_user: dict = Depends(require_admin)):
    comment = body.comment.strip()
    if body.decision == "rejected":
        reason_code = body.reason_code or "other"
        if reason_code == "other" and not comment:
            raise HTTPException(status_code=422, detail="Бас тарту себебін жазыңыз")
        comment = _application_rejection_message(reason_code, comment, body.language)
    with engine.begin() as connection:
        application = connection.execute(text("""
            SELECT applications.id, applications.student_id, applications.status,
                   students.room_id, students.user_id
            FROM applications JOIN students ON students.id = applications.student_id
            WHERE applications.id = :application_id
        """), {"application_id": application_id}).mappings().first()
        if application is None:
            raise HTTPException(status_code=404, detail="Өтініш табылмады")
        # All decisions and room choices serialize on the student first.
        student = connection.execute(text("SELECT id, room_id FROM students WHERE user_id = :user_id FOR UPDATE"),
                                     {"user_id": application["user_id"]}).mappings().first()
        latest = connection.execute(text("""
            SELECT id, status FROM applications WHERE student_id = :student_id
            ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE
        """), {"student_id": student["id"]}).mappings().first()
        if latest is None or latest["id"] != application_id:
            raise HTTPException(status_code=409, detail="Өтініш мәртебесі өзгерді. Бетті жаңартыңыз.")
        application = {**dict(application), "status": latest["status"], "room_id": student["room_id"]}
        if application["status"] not in {"pending", "approved"}:
            raise HTTPException(status_code=409, detail="Бұл өтініш бойынша шешім қабылданған")
        if application["room_id"] is not None or connection.execute(text("""
            SELECT 1 FROM bookings WHERE student_id = :student_id AND status = 'active' LIMIT 1
        """), {"student_id": student["id"]}).first():
            raise HTTPException(status_code=409, detail="Студентке бөлме бұрын бекітілген")
        status = body.decision
        row = connection.execute(text("""
            UPDATE applications SET status = :status, admin_comment = :comment,
                decided_at = NOW(), decided_by = :admin_id WHERE id = :application_id
            RETURNING id, student_id, status, student_note, admin_comment, created_at, decided_at
        """), {"status": status, "comment": comment, "admin_id": current_user["id"], "application_id": application_id}).mappings().one()
        connection.execute(text("""
            UPDATE hostel_applications SET status = :status WHERE id = (
                SELECT id FROM hostel_applications WHERE user_id = :user_id
                ORDER BY created_at DESC, id DESC LIMIT 1
            )
        """),
                           {"status": body.decision, "user_id": application["user_id"]})
        if body.decision == "rejected":
            _notify_application_rejection(connection, application["user_id"], application_id, comment, body.language)
    return {**dict(row), "placement": None}


class BookingCreate(BaseModel):
    room_id: int = Field(gt=0)
    # The student selects a room and proceeds to payment without choosing stay dates.
    # Keep an optional override for existing API clients; the regular flow defaults server-side.
    check_in: date = Field(default_factory=date.today)
    check_out: date | None = None


@bookings_router.post("/bookings")
def create_booking(booking: BookingCreate, current_user: dict = Depends(require_student)):
    try:
        with engine.begin() as connection:
            student = connection.execute(text("""
                SELECT id, room_id FROM students WHERE user_id = :user_id FOR UPDATE
            """), {"user_id": current_user["id"]}).mappings().first()
            application = _require_selection_approval(connection, student, lock=True)
            placement = _assign_application_room(connection, application_id=application["id"], student=student,
                room_id=booking.room_id, check_in=booking.check_in, check_out=booking.check_out,
                discount_percent=_approved_discount(connection, current_user["id"]))
            connection.execute(text("UPDATE applications SET status = 'used' WHERE id = :application_id"),
                               {"application_id": application["id"]})
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Орналасу деректері өзгерді. Бетті жаңартып, қайта көріңіз.") from error
    return placement


@bookings_router.get("/bookings")
def get_bookings(current_user: dict = Depends(require_user)):
    user_id = current_user["id"]
    with engine.connect() as connection:
        # ADMIN
        if current_user["role"] == "admin":

            result = connection.execute(
                text("""
                    SELECT *
                    FROM bookings
                    ORDER BY id
                """)
            )

        # STUDENT
        else:

            result = connection.execute(
                text("""
                    SELECT bookings.*
                    FROM bookings
                    JOIN students
                        ON bookings.student_id = students.id
                    WHERE students.user_id = :user_id
                    ORDER BY bookings.id
                """),
                {
                    "user_id": user_id
                }
            )

        bookings = result.mappings().all()

    return bookings

@bookings_router.put("/bookings/{booking_id}/cancel", deprecated=True)
def cancel_booking(booking_id: int, current_user: dict = Depends(require_user)):
    raise HTTPException(status_code=410, detail="Бронь жасау өшірілген. Тұруды аяқтау үшін әкімшіге хабарласыңыз.")
    
@bookings_router.get("/students/{student_id}/room")
def get_student_room(
    student_id: int,
    current_user: dict = Depends(require_user),
):

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    students.id AS student_id,
                    users.full_name,
                    users.email,
                    students.phone,
                    rooms.id AS room_id,
                    rooms.room_number,
                    rooms.floor,
                    rooms.capacity,
                    rooms.status
                FROM students
                JOIN users
                    ON students.user_id = users.id
                LEFT JOIN rooms
                    ON students.room_id = rooms.id
                WHERE students.id = :student_id
            """),
            {
                "student_id": student_id
            }
        )

        student_room = result.mappings().first()

    if student_room is None:
        raise HTTPException(status_code=404, detail="Мұндай студент жоқ")

    if current_user["role"] != "admin":
        with engine.connect() as connection:
            owner_id = connection.execute(
                text("SELECT user_id FROM students WHERE id = :student_id"),
                {"student_id": student_id},
            ).scalar_one_or_none()
        if owner_id != current_user["id"]:
            raise HTTPException(status_code=403, detail="Бұл профильді көруге рұқсат жоқ")

    return student_room


@bookings_router.post("/admin/students/{student_id}/evict")
def evict_student(student_id: int, current_user: dict = Depends(require_admin)):
    with engine.begin() as connection:
        student = connection.execute(text("""
            SELECT id, room_id FROM students WHERE id = :student_id FOR UPDATE
        """), {"student_id": student_id}).mappings().first()
        if student is None:
            raise HTTPException(status_code=404, detail="Студент табылмады")
        booking = connection.execute(text("""
            SELECT id, room_id FROM bookings
            WHERE student_id = :student_id AND status = 'active'
            ORDER BY id DESC LIMIT 1 FOR UPDATE
        """), {"student_id": student_id}).mappings().first()
        room_id = booking["room_id"] if booking else student["room_id"]
        if booking is None and room_id is None:
            raise HTTPException(status_code=409, detail="Студентте аяқтайтын белсенді тұру жоқ")
        if room_id is not None:
            connection.execute(text("SELECT id FROM rooms WHERE id = :room_id FOR UPDATE"), {"room_id": room_id}).first()
        if booking is not None:
            connection.execute(text("UPDATE bookings SET status = 'cancelled' WHERE id = :booking_id"), {"booking_id": booking["id"]})
        connection.execute(text("UPDATE students SET room_id = NULL WHERE id = :student_id"), {"student_id": student_id})
        if room_id is not None:
            connection.execute(text("""
                UPDATE rooms SET status = CASE
                    WHEN status = 'maintenance' THEN status
                    WHEN (SELECT COUNT(*) FROM students WHERE room_id = :room_id) >= capacity THEN 'occupied'
                    ELSE 'available'
                END
                WHERE id = :room_id
            """), {"room_id": room_id})
    return {"message": "Студенттің бөлмеде тұруы аяқталды", "student_id": student_id, "booking_id": booking["id"] if booking else None}

class PaymentPayRequest(BaseModel):
    booking_id: int = Field(gt=0)
    card_number: str = Field(min_length=12, max_length=32)
    holder: str = Field(min_length=2, max_length=120)
    expiry: str = Field(min_length=5, max_length=5)
    cvv: str = Field(min_length=3, max_length=4)
    idempotency_key: str = Field(min_length=16, max_length=72)


def _payment_rate_guard(request: Request) -> bool:
    _rate_limit("payment", _request_ip(request), limit=10, window_seconds=60)
    return True


@payments_router.get("/payments")
def get_payments(request: Request, area: Literal["student", "admin"] | None = None, current_user: dict = Depends(require_user)):
    if area == "student":
        current_user = _user_from_token(request.cookies.get(SESSION_COOKIE), "student")
    elif area == "admin":
        current_user = _user_from_token(request.cookies.get(ADMIN_SESSION_COOKIE), "admin")
    if current_user is None:
        raise HTTPException(status_code=401, detail="Алдымен жүйеге кіріңіз")
    with engine.connect() as connection:
        if current_user["role"] == "admin":
            rows = connection.execute(text("""
                SELECT payments.id, payments.student_id, payments.booking_id, payments.amount,
                       payments.payment_date, payments.status, payments.provider, payments.is_test, payments.card_brand,
                       payments.card_last4, payments.receipt_number, payments.paid_at, payments.failure_reason,
                       users.full_name, bookings.room_id, rooms.room_number
                FROM payments
                JOIN students ON students.id = payments.student_id
                JOIN users ON users.id = students.user_id
                LEFT JOIN bookings ON bookings.id = payments.booking_id
                LEFT JOIN rooms ON rooms.id = bookings.room_id
                ORDER BY payments.id DESC
            """)).mappings().all()
        else:
            rows = connection.execute(text("""
                SELECT payments.id, payments.student_id, payments.booking_id, payments.amount,
                       payments.payment_date, payments.status, payments.provider, payments.is_test, payments.card_brand,
                       payments.card_last4, payments.receipt_number, payments.paid_at, payments.failure_reason,
                       bookings.room_id, rooms.room_number
                FROM payments
                JOIN students ON students.id = payments.student_id
                LEFT JOIN bookings ON bookings.id = payments.booking_id
                LEFT JOIN rooms ON rooms.id = bookings.room_id
                WHERE students.user_id = :user_id
                ORDER BY payments.id DESC
            """), {"user_id": current_user["id"]}).mappings().all()
    return [dict(row) for row in rows]


@payments_router.post("/payments/pay")
def pay_for_booking(
    body: PaymentPayRequest,
    request: Request,
    _rate_limited: bool = Depends(_payment_rate_guard),
    current_user: dict = Depends(require_student),
):
    provider_name = os.getenv("PAYMENT_PROVIDER", "sandbox").strip().lower()
    try:
        provider = get_payment_provider(provider_name)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail="Төлем провайдері бапталмаған") from error

    number = re.sub(r"[ -]", "", body.card_number)
    card = Card(number=number, holder=body.holder.strip(), expiry=body.expiry, cvv=body.cvv)
    try:
        with engine.begin() as connection:
            booking = connection.execute(text("""
                SELECT bookings.id, bookings.student_id, bookings.room_id, bookings.status,
                       COALESCE(bookings.amount_due, rooms.price) AS price, rooms.room_number, students.user_id
                FROM bookings
                JOIN students ON students.id = bookings.student_id
                JOIN rooms ON rooms.id = bookings.room_id
                WHERE bookings.id = :booking_id AND students.user_id = :user_id
                FOR UPDATE OF bookings
            """), {"booking_id": body.booking_id, "user_id": current_user["id"]}).mappings().first()
            if booking is None:
                raise HTTPException(status_code=404, detail="Бұл аккаунтқа тиесілі орналасу жазбасы табылмады")
            # Serialize retries on the booking before checking the saved result.
            previous = connection.execute(text("""
                SELECT id, student_id, booking_id, amount, status, receipt_number, card_brand, card_last4
                FROM payments WHERE idempotency_key = :key FOR UPDATE
            """), {"key": body.idempotency_key}).mappings().first()
            if previous is not None:
                if previous["student_id"] != connection.execute(text("SELECT id FROM students WHERE user_id = :user_id"), {"user_id": current_user["id"]}).scalar_one_or_none() or previous["booking_id"] != body.booking_id:
                    raise HTTPException(status_code=409, detail="Төлем сұрауы бұрын қолданылған")
                existing_payment = dict(previous)
                # A repeated request with the same key returns the saved result without charging again.
                return {
                    "status": existing_payment["status"],
                    "amount": existing_payment["amount"],
                    "receipt_number": existing_payment["receipt_number"],
                    "card_brand": existing_payment["card_brand"],
                    "card_last4": existing_payment["card_last4"],
                    "payment_id": existing_payment["id"],
                }

            if booking["status"] != "active":
                raise HTTPException(status_code=409, detail="Тек белсенді тұру кезеңі үшін төлем жасауға болады")
            if Decimal(str(booking["price"])) == 0:
                raise HTTPException(status_code=409, detail="Жеңілдікпен толық өтелді. Төлем қажет емес.")
            if Decimal(str(booking["price"])) < 0:
                raise HTTPException(status_code=409, detail="Бөлме бағасы дұрыс көрсетілмеген")
            paid = connection.execute(text("""
                SELECT id FROM payments WHERE booking_id = :booking_id AND status = 'paid' LIMIT 1
            """), {"booking_id": body.booking_id}).first()
            if paid is not None:
                raise HTTPException(status_code=409, detail="Бұл тұру кезеңі үшін төлем бұрын жасалған")
            application_status = connection.execute(text("""
                SELECT status FROM applications WHERE student_id = :student_id
                ORDER BY created_at DESC, id DESC LIMIT 1
            """), {"student_id": booking["student_id"]}).scalar_one_or_none()
            if application_status != "used":
                raise HTTPException(status_code=403, detail="Төлем жасау үшін өтініш мақұлданып, бөлме бекітілуі керек")

            payment_id = connection.execute(text("""
                INSERT INTO payments (student_id, booking_id, amount, status, provider, provider_order_id, idempotency_key, is_test)
                VALUES (:student_id, :booking_id, :amount, 'pending', :provider, :order_id, :key, :is_test)
                RETURNING id
            """), {
                "student_id": booking["student_id"],
                "booking_id": booking["id"],
                "amount": booking["price"],
                "provider": provider_name[:32],
                "is_test": provider_name == "sandbox",
                "order_id": body.idempotency_key,
                "key": body.idempotency_key,
            }).scalar_one()

            try:
                charge = provider.charge(
                    amount=Decimal(str(booking["price"])),
                    currency="KZT",
                    card=card,
                    reference=body.idempotency_key,
                )
            except Exception:
                # Do not persist or return an adapter exception; it may include request details.
                charge = ChargeResult("failed", None, "Card", number[-4:] if number.isdigit() else "", "Төлем расталмады")
            payment_status = "paid" if charge.status == "paid" else "failed"
            safe_brand = re.sub(r"[^A-Za-z0-9 -]", "", charge.brand or "Card")[:24] or "Card"
            safe_last4 = charge.last4[-4:] if charge.last4 and charge.last4[-4:].isdigit() else ""
            reason = None if payment_status == "paid" else "Төлем расталмады"
            local_now = datetime.now(ZoneInfo("Asia/Qyzylorda"))
            receipt_number = f"QONYS-{local_now.year}-{payment_id:06d}" if payment_status == "paid" else None
            connection.execute(text("""
                UPDATE payments
                SET status = :status, card_brand = :brand, card_last4 = :last4,
                    provider_ref = :provider_ref, provider_payment_id = :provider_ref,
                    failure_reason = :reason, paid_at = CASE WHEN :status = 'paid' THEN NOW() ELSE NULL END,
                    receipt_number = :receipt_number
                WHERE id = :payment_id
            """), {
                "status": payment_status,
                "brand": safe_brand,
                "last4": safe_last4,
                "provider_ref": (charge.provider_ref or "")[:64] or None,
                "reason": reason,
                "receipt_number": receipt_number,
                "payment_id": payment_id,
            })
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Төлем сұрауы бұрын өңделген. Бетті жаңартыңыз.") from error

    result = {
        "status": payment_status,
        "amount": booking["price"],
        "receipt_number": receipt_number,
        "card_brand": safe_brand,
        "card_last4": safe_last4,
        "payment_id": payment_id,
    }
    if payment_status == "failed":
        result["detail"] = "Төлем өтпеді. Карта деректерін тексеріп, қайта көріңіз."
    return result

@payments_router.get("/payment", response_class=HTMLResponse)
def payment_page(request: Request, booking_id: int):
    try:
        current_user = require_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return _login_redirect(request)
        raise
    if current_user["role"] != "student":
        raise HTTPException(status_code=403, detail="Бұл төлем бетіне қол жеткізуге рұқсат жоқ")
    with engine.connect() as connection:
        booking = connection.execute(text("""
            SELECT bookings.id, bookings.status
            FROM bookings
            JOIN students ON students.id = bookings.student_id
            WHERE bookings.id = :booking_id AND students.user_id = :user_id
        """), {"booking_id": booking_id, "user_id": current_user["id"]}).mappings().first()
    if booking is None:
        raise HTTPException(status_code=404, detail="Бұл аккаунтқа тиесілі орналасу жазбасы табылмады")
    if booking["status"] != "active":
        raise HTTPException(status_code=409, detail="Тек белсенді тұру кезеңі үшін төлем жасауға болады")
    file_path = (PROJECT_DIR / "templates/payment.html")
    return file_path.read_text(encoding="utf-8")


@payments_router.get("/payment-details")
def payment_details(booking_id: int, current_user: dict = Depends(require_student)):
    user_id = current_user["id"]
    with engine.connect() as connection:
        booking = connection.execute(text("""
            SELECT bookings.id, bookings.room_id, bookings.status, COALESCE(bookings.amount_due, rooms.price) AS price,
                   COALESCE(bookings.base_amount, rooms.price) AS base_amount, COALESCE(bookings.discount_percent, 0) AS discount_percent, rooms.room_number,
                   rooms.floor, bookings.check_in, bookings.check_out
            FROM bookings
            JOIN students ON students.id = bookings.student_id
            JOIN rooms ON rooms.id = bookings.room_id
            WHERE bookings.id = :booking_id AND students.user_id = :user_id
        """), {"booking_id": booking_id, "user_id": user_id}).mappings().first()
    if booking is None:
        raise HTTPException(status_code=404, detail="Бұл аккаунтқа тиесілі орналасу жазбасы табылмады")
    if booking["status"] != "active":
        raise HTTPException(status_code=409, detail="Тек белсенді тұру кезеңі үшін төлем жасауға болады")
    with engine.connect() as connection:
        payment = connection.execute(text("""
            SELECT id, status, receipt_number FROM payments
            WHERE booking_id = :booking_id
            ORDER BY id DESC LIMIT 1
        """), {"booking_id": booking_id}).mappings().first()
    return {
        "booking_id": booking["id"],
        "amount": booking["price"],
        "base_amount": booking["base_amount"],
        "discount_percent": booking["discount_percent"],
        "room_number": booking["room_number"],
        "floor": booking["floor"],
        "check_in": booking["check_in"],
        "check_out": booking["check_out"],
        "payment_complete": bool(payment and payment["status"] == "paid") or booking["price"] == 0,
        "payment_id": payment["id"] if payment else None,
        "receipt_number": payment["receipt_number"] if payment else None,
    }

@pages_router.get("/student-dashboard")
def student_dashboard(current_user: dict = Depends(require_student)):
    user_id = current_user["id"]
    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    users.full_name,
                    users.email,
                    students.id AS student_id,
                    students.phone,
                    rooms.id AS room_id,
                    rooms.room_number,
                    rooms.floor,
                    rooms.capacity,
                    rooms.status,
                    COALESCE(bookings.amount_due, rooms.price) AS price,
                    COALESCE(bookings.base_amount, rooms.price) AS base_amount,
                    COALESCE(bookings.discount_percent, 0) AS discount_percent,
                    bookings.id AS booking_id,
                    bookings.check_in,
                    bookings.check_out,
                    bookings.status AS booking_status,
                    applications.id AS application_id,
                    applications.student_note AS application_note,
                    applications.admin_comment AS application_comment,
                    applications.created_at AS application_created_at,
                    applications.status AS application_status,
                    EXISTS (
                        SELECT 1 FROM payments
                        WHERE payments.booking_id = bookings.id
                          AND payments.status = 'paid'
                    ) OR (bookings.id IS NOT NULL AND COALESCE(bookings.amount_due, rooms.price) = 0) AS payment_complete
                FROM users
                JOIN students
                    ON users.id = students.user_id
                LEFT JOIN LATERAL (
                    SELECT id, status, student_note, admin_comment, created_at
                    FROM applications
                    WHERE applications.student_id = students.id
                    ORDER BY applications.created_at DESC, applications.id DESC
                    LIMIT 1
                ) AS applications ON TRUE
                LEFT JOIN rooms
                    ON students.room_id = rooms.id
                LEFT JOIN bookings
                    ON bookings.student_id = students.id
                    AND bookings.status = 'active'
                WHERE users.id = :user_id
            """),
            {"user_id": user_id}
        )

        dashboard = result.mappings().first()

        can_view_vacancies = dashboard is not None and dashboard["application_status"] in {"approved", "used"}
        room_rows = connection.execute(text("""
            SELECT rooms.room_number, rooms.floor, rooms.capacity, rooms.status,
                   GREATEST(rooms.capacity - COALESCE(occupancy.student_count, 0), 0) AS available_places
            FROM rooms
            LEFT JOIN (
                SELECT room_id, COUNT(*) AS student_count
                FROM students
                WHERE room_id IS NOT NULL
                GROUP BY room_id
            ) AS occupancy ON occupancy.room_id = rooms.id
            ORDER BY rooms.floor, rooms.room_number
        """)).mappings().all() if can_view_vacancies else []
        announcements = connection.execute(text("""
            SELECT id, title, body, importance, created_at
            FROM hostel_announcements
            WHERE published = TRUE
            ORDER BY created_at DESC, id DESC
            LIMIT 5
        """)).mappings().all()
        settings = connection.execute(text("""
            SELECT setting_key, setting_value
            FROM hostel_portal_settings
            WHERE setting_key IN ('application_deadline', 'next_payment_date')
        """)).mappings().all()

    if dashboard is None:
        raise HTTPException(
            status_code=404,
            detail="Студент табылмады"
        )

    room_map = [dict(room) for room in room_rows]
    vacancy_places = sum(
        int(room["available_places"] or 0)
        for room in room_map
        if room["status"] in {"available", "occupied"}
    ) if can_view_vacancies else None
    vacancy_rooms = sum(
        1 for room in room_map
        if room["status"] in {"available", "occupied"} and int(room["available_places"] or 0) > 0
    ) if can_view_vacancies else None
    portal_settings = {row["setting_key"]: row["setting_value"] for row in settings}
    return {
        **dict(dashboard),
        "room_map": room_map,
        "vacancy_places": vacancy_places,
        "vacancy_rooms": vacancy_rooms,
        "announcements": [dict(item) for item in announcements],
        "application_deadline": portal_settings.get("application_deadline"),
        "next_payment_date": portal_settings.get("next_payment_date"),
    }


@pages_router.post("/support/tickets")
def create_support_ticket(
    ticket: SupportTicketCreate,
    current_user: dict = Depends(require_student),
):
    user_id = current_user["id"]
    if ticket.category not in {"plumbing", "furniture", "electrical", "other"}:
        raise HTTPException(status_code=422, detail="Өтінім санатын таңдаңыз")
    message = ticket.message.strip()
    if len(message) < 10:
        raise HTTPException(status_code=422, detail="Мәселені кемінде 10 таңбамен сипаттаңыз")
    with engine.begin() as connection:
        result = connection.execute(text("""
            INSERT INTO hostel_support_tickets (user_id, category, message)
            VALUES (:user_id, :category, :message)
            RETURNING id, status, created_at
        """), {
            "user_id": user_id,
            "category": ticket.category,
            "message": message,
        })
        created = dict(result.mappings().one())
    return {"message": "Өтінім әкімшілікке жіберілді", **created}

def _student_html_page(template_name: str, request: Request):
    try:
        current_user = require_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return _login_redirect(request)
        raise
    if current_user["role"] != "student":
        raise HTTPException(status_code=403, detail="Бұл бөлім тек студенттерге арналған")
    return FileResponse(PROJECT_DIR / "templates" / template_name)


@pages_router.get("/my-applications", response_class=HTMLResponse)
def student_applications_page(request: Request):
    return _student_html_page("applications.html", request)


@pages_router.get("/student/payments", response_class=HTMLResponse)
def student_payments_page(request: Request):
    return _student_html_page("student-payments.html", request)


@pages_router.get("/student/notifications", response_class=HTMLResponse)
def student_notifications_page(request: Request):
    return _student_html_page("student-notifications.html", request)


@pages_router.get("/student/support", response_class=HTMLResponse)
def student_support_page(request: Request):
    return _student_html_page("student-support.html", request)


@pages_router.get("/student/notifications/data")
def student_notifications_data(current_user: dict = Depends(require_student)):
    with engine.connect() as connection:
        notifications = connection.execute(text("""
            SELECT id, category, title, message, link, is_read, created_at
            FROM hostel_notifications
            WHERE user_id = :user_id
            ORDER BY created_at DESC, id DESC
        """), {"user_id": current_user["id"]}).mappings().all()
        announcements = connection.execute(text("""
            SELECT id, title, body, importance, created_at
            FROM hostel_announcements
            WHERE published = TRUE
            ORDER BY created_at DESC, id DESC
        """)).mappings().all()
    items = [dict(row) for row in notifications]
    return {
        "notifications": items,
        "announcements": [dict(row) for row in announcements],
        "unread_count": sum(1 for item in items if not item["is_read"]),
    }


@pages_router.patch("/student/notifications/{notification_id}/read")
def mark_student_notification_read(
    notification_id: int,
    current_user: dict = Depends(require_student),
):
    with engine.begin() as connection:
        result = connection.execute(text("""
            UPDATE hostel_notifications SET is_read = TRUE
            WHERE id = :notification_id AND user_id = :user_id
        """), {"notification_id": notification_id, "user_id": current_user["id"]})
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Хабарлама табылмады")
    return {"message": "Хабарлама оқылды"}


@pages_router.get("/support/tickets")
def list_student_support_tickets(current_user: dict = Depends(require_student)):
    with engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT id, category, message, status, created_at, updated_at, admin_reply, replied_at
            FROM hostel_support_tickets
            WHERE user_id = :user_id
            ORDER BY created_at DESC, id DESC
        """), {"user_id": current_user["id"]}).mappings().all()
    return {"tickets": [dict(row) for row in rows]}


@pages_router.get("/student", response_class=HTMLResponse)
def student_page(request: Request):
    return _student_html_page("student.html", request)

@pages_router.get("/admin-dashboard")
def admin_dashboard(current_user: dict = Depends(require_admin)):
    with engine.connect() as connection:
        rooms_result = connection.execute(
            text("""
                SELECT *
                FROM rooms
                ORDER BY floor, room_number
            """)
        )

        rooms = rooms_result.mappings().all()

        students_result = connection.execute(
            text("""
                SELECT
                    students.id,
                    users.full_name,
                    users.email,
                    users.created_at,
                    students.phone,
                    students.room_id
                FROM students
                JOIN users
                    ON students.user_id = users.id
                WHERE users.role = 'student'
                ORDER BY students.id
            """)
        )

        students = students_result.mappings().all()

        bookings_result = connection.execute(
            text("""
                SELECT *
                FROM bookings
                ORDER BY id DESC
            """)
        )

        bookings = bookings_result.mappings().all()

        payments_result = connection.execute(
            text("""
                SELECT *
                FROM payments
                ORDER BY id DESC
            """)
        )

        payments = payments_result.mappings().all()

        application_summary = connection.execute(text("""
            SELECT
                COUNT(*) FILTER (WHERE applications.status = 'pending') AS processing,
                COUNT(*) FILTER (WHERE applications.status = 'pending' AND EXISTS (
                    SELECT 1 FROM hostel_applications
                    JOIN students ON students.user_id = hostel_applications.user_id
                    WHERE students.id = applications.student_id AND priority_group = 1
                )) AS priority_processing
            FROM applications
        """)).mappings().one()
        vacancy_summary = connection.execute(text("""
            SELECT
                COALESCE(SUM(GREATEST(rooms.capacity - COALESCE(occupancy.student_count, 0), 0)), 0) AS places,
                COUNT(*) FILTER (WHERE GREATEST(rooms.capacity - COALESCE(occupancy.student_count, 0), 0) > 0) AS rooms
            FROM rooms
            LEFT JOIN (
                SELECT room_id, COUNT(*) AS student_count
                FROM students
                WHERE room_id IS NOT NULL
                GROUP BY room_id
            ) AS occupancy ON occupancy.room_id = rooms.id
            WHERE rooms.status IN ('available', 'occupied')
        """)).mappings().one()
        open_ticket_count = connection.execute(text("""
            SELECT COUNT(*) FROM hostel_support_tickets
            WHERE status IN ('new', 'in_progress')
        """)).scalar_one()
        published_announcement_count = connection.execute(text("""
            SELECT COUNT(*) FROM hostel_announcements WHERE published = TRUE
        """)).scalar_one()
        portal_settings = connection.execute(text("""
            SELECT setting_key, setting_value FROM hostel_portal_settings
            WHERE setting_key IN ('application_deadline', 'next_payment_date')
        """)).mappings().all()

    return {
        "rooms": rooms,
        "students": students,
        "bookings": bookings,
        "payments": payments,
        "operations": {
            "applications_processing": application_summary["processing"],
            "priority_processing": application_summary["priority_processing"],
            "vacant_places": vacancy_summary["places"],
            "vacant_rooms": vacancy_summary["rooms"],
            "open_support_tickets": open_ticket_count,
            "published_announcements": published_announcement_count,
            **{row["setting_key"]: row["setting_value"] for row in portal_settings},
        },
    }


def _shift_report_month(month_start: date, offset: int) -> date:
    ordinal = month_start.year * 12 + month_start.month - 1 + offset
    return date(ordinal // 12, ordinal % 12 + 1, 1)


def _admin_report_window(period: Literal["6m", "year"], requested_year: int | None):
    local_zone = ZoneInfo("Asia/Qyzylorda")
    today = datetime.now(local_zone).date()
    current_month = today.replace(day=1)
    if period == "year":
        report_year = requested_year or today.year
        if report_year < 2000 or report_year > today.year:
            raise HTTPException(status_code=422, detail="Есеп жылын дұрыс таңдаңыз")
        months = [date(report_year, month, 1) for month in range(1, 13)]
        end_exclusive = date(report_year + 1, 1, 1)
    else:
        report_year = today.year
        months = [_shift_report_month(current_month, offset) for offset in range(-5, 1)]
        end_exclusive = _shift_report_month(current_month, 1)
    start = months[0]
    start_local = datetime.combine(start, datetime.min.time(), tzinfo=local_zone)
    end_local = datetime.combine(end_exclusive, datetime.min.time(), tzinfo=local_zone)
    return {
        "year": report_year,
        "months": months,
        "start": start,
        "end_exclusive": end_exclusive,
        "start_local": start_local,
        "end_local": end_local,
        "start_utc": start_local.astimezone(timezone.utc),
        "end_utc": end_local.astimezone(timezone.utc),
        "start_utc_naive": start_local.astimezone(timezone.utc).replace(tzinfo=None),
        "end_utc_naive": end_local.astimezone(timezone.utc).replace(tzinfo=None),
    }


def _build_admin_report(period: Literal["6m", "year"], requested_year: int | None):
    window = _admin_report_window(period, requested_year)
    month_keys = [month.strftime("%Y-%m") for month in window["months"]]
    monthly = {
        key: {"month": key, "registrations": 0, "applications": 0,
              "payments_amount": Decimal("0"), "payments_count": 0,
              "real_amount": Decimal("0"), "test_amount": Decimal("0"), "test_count": 0}
        for key in month_keys
    }
    params = {
        "start_utc": window["start_utc"], "end_utc": window["end_utc"],
        "start_utc_naive": window["start_utc_naive"], "end_utc_naive": window["end_utc_naive"],
        "start_local_naive": window["start_local"].replace(tzinfo=None),
        "end_local_naive": window["end_local"].replace(tzinfo=None),
    }
    with engine.connect() as connection:
        registration_rows = connection.execute(text("""
            SELECT to_char(date_trunc('month', (created_at AT TIME ZONE 'UTC')
                         AT TIME ZONE 'Asia/Qyzylorda'), 'YYYY-MM') AS month,
                   COUNT(*) AS total
            FROM users
            WHERE role = 'student' AND created_at >= :start_utc_naive AND created_at < :end_utc_naive
            GROUP BY 1
        """), params).mappings().all()
        application_rows = connection.execute(text("""
            SELECT to_char(date_trunc('month', created_at AT TIME ZONE 'Asia/Qyzylorda'), 'YYYY-MM') AS month,
                   COUNT(*) AS total
            FROM applications
            WHERE created_at >= :start_utc AND created_at < :end_utc
            GROUP BY 1
        """), params).mappings().all()
        payment_rows = connection.execute(text("""
            SELECT to_char(date_trunc('month', CASE
                       WHEN paid_at IS NOT NULL THEN paid_at AT TIME ZONE 'Asia/Qyzylorda'
                       ELSE payment_date END), 'YYYY-MM') AS month,
                   COUNT(*) AS total, COALESCE(SUM(amount), 0) AS amount,
                   COALESCE(SUM(CASE WHEN is_test OR lower(COALESCE(provider, '')) IN ('sandbox', 'test')
                                     THEN amount ELSE 0 END), 0) AS test_amount,
                   COUNT(*) FILTER (WHERE is_test OR lower(COALESCE(provider, '')) IN ('sandbox', 'test')) AS test_count,
                   COALESCE(SUM(CASE WHEN NOT (is_test OR lower(COALESCE(provider, '')) IN ('sandbox', 'test'))
                                     THEN amount ELSE 0 END), 0) AS real_amount
            FROM payments
            WHERE status = 'paid'
              AND ((paid_at IS NOT NULL AND paid_at >= :start_utc AND paid_at < :end_utc)
                   OR (paid_at IS NULL AND payment_date >= :start_local_naive AND payment_date < :end_local_naive))
            GROUP BY 1
        """), params).mappings().all()
        room_rows = connection.execute(text("""
            SELECT COALESCE(rooms.room_number, 'Бөлмесі көрсетілмеген') AS room_number,
                   COUNT(*) AS payments_count, COALESCE(SUM(payments.amount), 0) AS paid_amount,
                   COALESCE(SUM(CASE WHEN payments.is_test OR lower(COALESCE(payments.provider, '')) IN ('sandbox', 'test')
                                     THEN payments.amount ELSE 0 END), 0) AS test_amount
            FROM payments
            LEFT JOIN bookings ON bookings.id = payments.booking_id
                              AND bookings.student_id = payments.student_id
            LEFT JOIN rooms ON rooms.id = bookings.room_id
            WHERE payments.status = 'paid'
              AND ((payments.paid_at IS NOT NULL AND payments.paid_at >= :start_utc AND payments.paid_at < :end_utc)
                   OR (payments.paid_at IS NULL AND payments.payment_date >= :start_local_naive
                       AND payments.payment_date < :end_local_naive))
            GROUP BY rooms.id, rooms.room_number
            ORDER BY paid_amount DESC, room_number
        """), params).mappings().all()

    for row in registration_rows:
        if row["month"] in monthly:
            monthly[row["month"]]["registrations"] = int(row["total"])
    for row in application_rows:
        if row["month"] in monthly:
            monthly[row["month"]]["applications"] = int(row["total"])
    for row in payment_rows:
        if row["month"] in monthly:
            monthly[row["month"]]["payments_count"] = int(row["total"])
            monthly[row["month"]]["payments_amount"] = row["amount"] or Decimal("0")
            monthly[row["month"]]["test_amount"] = row["test_amount"] or Decimal("0")
            monthly[row["month"]]["test_count"] = int(row["test_count"])
            monthly[row["month"]]["real_amount"] = row["real_amount"] or Decimal("0")
    monthly_rows = list(monthly.values())
    return {
        "period": period,
        "year": window["year"],
        "start": window["start"].isoformat(),
        "end": (window["end_exclusive"] - timedelta(days=1)).isoformat(),
        "totals": {
            "registrations": sum(row["registrations"] for row in monthly_rows),
            "applications": sum(row["applications"] for row in monthly_rows),
            "payments_count": sum(row["payments_count"] for row in monthly_rows),
            "payments_amount": sum((row["payments_amount"] for row in monthly_rows), Decimal("0")),
            "test_count": sum(row["test_count"] for row in monthly_rows),
            "test_amount": sum((row["test_amount"] for row in monthly_rows), Decimal("0")),
            "real_amount": sum((row["real_amount"] for row in monthly_rows), Decimal("0")),
        },
        "monthly": monthly_rows,
        "rooms": [dict(row) for row in room_rows],
    }


def _xlsx_column_name(number: int) -> str:
    label = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        label = chr(65 + remainder) + label
    return label


def _xlsx_cell(reference: str, value) -> str:
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return f'<c r="{reference}"><v>{format(value, "f") if isinstance(value, Decimal) else value}</v></c>'
    safe_text = "".join(char for char in str(value if value is not None else "")
                        if ord(char) in (9, 10, 13) or ord(char) >= 32)
    return (f'<c r="{reference}" t="inlineStr"><is><t xml:space="preserve">'
            f'{html.escape(safe_text, quote=False)}</t></is></c>')


def _xlsx_sheet(rows: list[list]) -> str:
    body = []
    for row_number, values in enumerate(rows, 1):
        cells = "".join(_xlsx_cell(f"{_xlsx_column_name(column)}{row_number}", value)
                         for column, value in enumerate(values, 1))
        body.append(f'<row r="{row_number}">{cells}</row>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData>' + "".join(body) + '</sheetData></worksheet>')


def _build_report_xlsx(report, language: Literal["kk", "ru", "en"] = "kk") -> bytes:
    if language == "ru":
        labels = {
            "title": "Отчет QONYS.kz", "period": "Период", "registrations": "Регистрации студентов",
            "applications": "Заявления", "paid_amount": "Оплачено, KZT", "paid_count": "Число платежей",
            "real_amount": "Реальные оплаты, KZT", "test_amount": "Тестовые оплаты, KZT",
            "test_count": "Число тестовых платежей", "month": "Месяц", "room": "Комната", "rooms": "Оплаты по комнатам",
        }
    elif language == "en":
        labels = {
            "title": "QONYS.kz report", "period": "Report period", "registrations": "Student registrations",
            "applications": "Applications", "paid_amount": "Total payments, KZT", "paid_count": "Payment count",
            "real_amount": "Real payments, KZT", "test_amount": "Test payments, KZT",
            "test_count": "Test payment count", "month": "Month", "room": "Room", "rooms": "Payments by room",
        }
    else:
        labels = {
            "title": "QONYS.kz есебі", "period": "Есеп кезеңі", "registrations": "Студент тіркелімі",
            "applications": "Өтініштер", "paid_amount": "Төленген сома, ₸", "paid_count": "Төлем саны",
            "real_amount": "Нақты төлем, ₸", "test_amount": "Сынақ төлемі, ₸",
            "test_count": "Сынақ төлем саны", "month": "Ай", "room": "Бөлме", "rooms": "Бөлмелер бойынша төлем",
        }
    summary = [[labels["title"]], [labels["period"], report["start"], report["end"]],
               [labels["registrations"], report["totals"]["registrations"]],
               [labels["applications"], report["totals"]["applications"]],
               [labels["paid_amount"], report["totals"]["payments_amount"]],
               [labels["real_amount"], report["totals"]["real_amount"]],
               [labels["test_amount"], report["totals"]["test_amount"]],
               [labels["paid_count"], report["totals"]["payments_count"]],
               [labels["test_count"], report["totals"]["test_count"]]]
    monthly = [[labels["month"], labels["registrations"], labels["applications"],
                labels["paid_amount"], labels["real_amount"], labels["test_amount"],
                labels["paid_count"], labels["test_count"]]]
    monthly.extend([[row["month"], row["registrations"], row["applications"],
                     row["payments_amount"], row["real_amount"], row["test_amount"],
                     row["payments_count"], row["test_count"]] for row in report["monthly"]])
    rooms = [[labels["room"], labels["paid_amount"], labels["test_amount"], labels["paid_count"]]]
    rooms.extend([[row["room_number"], row["paid_amount"], row["test_amount"], row["payments_count"]]
                  for row in report["rooms"]])
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                '<sheet name="Summary" sheetId="1" r:id="rId1"/>'
                '<sheet name="Monthly" sheetId="2" r:id="rId2"/>'
                '<sheet name="Rooms" sheetId="3" r:id="rId3"/>'
                '</sheets></workbook>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, 4))
                     + '</Types>')
    root_relationships = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                          '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                          '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                          '</Relationships>')
    workbook_relationships = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                              + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, 4))
                              + '</Relationships>')
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_relationships)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_relationships)
        for index, rows in enumerate((summary, monthly, rooms), 1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _xlsx_sheet(rows))
    return output.getvalue()


@payments_router.get("/admin/reports/data")
def admin_reports_data(
    period: Literal["6m", "year"] = "6m",
    year: int | None = Query(default=None, ge=2000, le=2100),
    current_user: dict = Depends(require_admin),
):
    return _build_admin_report(period, year)


@payments_router.get("/admin/reports/export.xlsx")
def admin_reports_export_xlsx(
    period: Literal["6m", "year"] = "6m",
    year: int | None = Query(default=None, ge=2000, le=2100),
    lang: Literal["kk", "ru", "en"] = "kk",
    current_user: dict = Depends(require_admin),
):
    report = _build_admin_report(period, year)
    filename = f"QONYS_report_{period}_{report['year']}.xlsx"
    return Response(
        content=_build_report_xlsx(report, lang),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
    
def _admin_html(template_name: str, request: Request):
    try:
        current_user = require_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return _login_redirect(request)
        raise
    if current_user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Бұл бөлім тек әкімшіге арналған")
    return FileResponse(PROJECT_DIR / "templates" / template_name)


@pages_router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    return _admin_html("admin.html", request)


@pages_router.get("/admin/rooms", response_class=HTMLResponse)
def admin_rooms_page(request: Request):
    return _admin_html("admin-rooms.html", request)


@pages_router.get("/admin/rooms/new", response_class=HTMLResponse)
def admin_new_room_page(request: Request):
    try:
        current_user = require_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return _login_redirect(request)
        raise
    if current_user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Бұл бөлім тек әкімшіге арналған")
    return RedirectResponse(url="/admin/rooms", status_code=303)


@pages_router.get("/admin/students", response_class=HTMLResponse)
def admin_students_page(request: Request):
    return _admin_html("admin-students.html", request)


@pages_router.get("/admin/bookings", response_class=HTMLResponse)
def admin_bookings_page(request: Request):
    user = _user_from_token(request.cookies.get(ADMIN_SESSION_COOKIE), "admin")
    if user is None:
        return _login_redirect(request)
    return RedirectResponse("/admin/applications", status_code=303)


@pages_router.get("/admin/applications", response_class=HTMLResponse)
def admin_applications_page(request: Request):
    return _admin_html("admin-applications.html", request)


@pages_router.get("/admin/payments", response_class=HTMLResponse)
def admin_payments_page(request: Request):
    return _admin_html("admin-payments.html", request)


@pages_router.get("/admin/reports", response_class=HTMLResponse)
def admin_reports_page(request: Request):
    return _admin_html("admin-reports.html", request)


@pages_router.get("/admin/support", response_class=HTMLResponse)
def admin_support_page(request: Request):
    return _admin_html("admin-support.html", request)


@pages_router.get("/admin/support/data")
def get_support_admin_data(current_user: dict = Depends(require_admin)):
    with engine.connect() as connection:
        tickets = connection.execute(text("""
            SELECT tickets.id, tickets.category, tickets.message, tickets.status,
                   tickets.created_at, users.full_name, users.email, students.phone,
                   rooms.room_number
            FROM hostel_support_tickets AS tickets
            LEFT JOIN users ON users.id = tickets.user_id
            LEFT JOIN students ON students.user_id = users.id
            LEFT JOIN rooms ON rooms.id = students.room_id
            ORDER BY CASE tickets.status WHEN 'new' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END,
                     tickets.created_at DESC
            LIMIT 200
        """)).mappings().all()
        announcements = connection.execute(text("""
            SELECT id, title, body, importance, published, created_at
            FROM hostel_announcements
            ORDER BY created_at DESC, id DESC
            LIMIT 100
        """)).mappings().all()
        settings = connection.execute(text("""
            SELECT setting_key, setting_value
            FROM hostel_portal_settings
            WHERE setting_key IN ('application_deadline', 'next_payment_date')
        """)).mappings().all()
    return {
        "tickets": [dict(ticket) for ticket in tickets],
        "announcements": [dict(item) for item in announcements],
        "settings": {row["setting_key"]: row["setting_value"] for row in settings},
    }


@pages_router.post("/admin/announcements")
def create_hostel_announcement(
    announcement: AnnouncementCreate,
    current_user: dict = Depends(require_admin),
):
    if announcement.importance not in {"info", "important"}:
        raise HTTPException(status_code=422, detail="Хабарландыру түрі дұрыс емес")
    title = announcement.title.strip()
    body = announcement.body.strip()
    if len(title) < 3 or len(body) < 5:
        raise HTTPException(status_code=422, detail="Тақырып пен мәтінді толық толтырыңыз")
    with engine.begin() as connection:
        result = connection.execute(text("""
            INSERT INTO hostel_announcements (title, body, importance)
            VALUES (:title, :body, :importance)
            RETURNING id, title, body, importance, published, created_at
        """), {
            "title": title,
            "body": body,
            "importance": announcement.importance,
        })
        created = dict(result.mappings().one())
    return {"message": "Хабарландыру жарияланды", "announcement": created}


@pages_router.patch("/admin/announcements/{announcement_id}/visibility")
def update_announcement_visibility(
    announcement_id: int,
    update: AnnouncementVisibilityUpdate,
    current_user: dict = Depends(require_admin),
):
    with engine.begin() as connection:
        result = connection.execute(text("""
            UPDATE hostel_announcements
            SET published = :published
            WHERE id = :announcement_id
        """), {"published": update.published, "announcement_id": announcement_id})
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Хабарландыру табылмады")
    return {"message": "Хабарландыру мәртебесі жаңартылды"}


@pages_router.patch("/admin/support/tickets/{ticket_id}/status")
def update_support_ticket_status(
    ticket_id: int,
    update: SupportTicketStatusUpdate,
    current_user: dict = Depends(require_admin),
):
    if update.status not in {"new", "in_progress", "resolved"}:
        raise HTTPException(status_code=422, detail="Өтінім мәртебесі дұрыс емес")
    with engine.begin() as connection:
        result = connection.execute(text("""
            UPDATE hostel_support_tickets
            SET status = :status, updated_at = NOW()
            WHERE id = :ticket_id
        """), {"status": update.status, "ticket_id": ticket_id})
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Қолдау өтінімі табылмады")
    return {"message": "Өтінім мәртебесі жаңартылды"}


@pages_router.put("/admin/portal-settings")
def update_hostel_portal_settings(
    settings: PortalSettingsUpdate,
    current_user: dict = Depends(require_admin),
):
    values = {
        "application_deadline": settings.application_deadline,
        "next_payment_date": settings.next_payment_date,
    }
    with engine.begin() as connection:
        for key, value in values.items():
            if value is None:
                connection.execute(text("""
                    DELETE FROM hostel_portal_settings WHERE setting_key = :setting_key
                """), {"setting_key": key})
            else:
                connection.execute(text("""
                    INSERT INTO hostel_portal_settings (setting_key, setting_value)
                    VALUES (:setting_key, :setting_value)
                    ON CONFLICT (setting_key) DO UPDATE SET
                        setting_value = EXCLUDED.setting_value,
                        updated_at = NOW()
                """), {"setting_key": key, "setting_value": value.isoformat()})
    return {"message": "Мерзімдер сақталды"}


@applications_router.get("/admin/applications/data")
def get_hostel_applications(current_user: dict = Depends(require_admin)):
    with engine.connect() as connection:
        documents = connection.execute(text("""
            SELECT h.id, s.id AS student_id, h.full_name, h.iin, h.email, h.phone,
                   h.university, h.program, h.study_year, h.origin_city, h.category_key,
                   h.priority_group, h.guardian_submission, h.documents_json,
                   CASE WHEN core.status = 'used' THEN 'used' ELSE h.status END AS status,
                   h.created_at, core.admin_comment, core.id AS core_application_id,
                   rooms.room_number,
                   COALESCE(placement.discount_percent, discounts.discount_percent, 0) AS discount_percent
            FROM hostel_applications h
            LEFT JOIN students s ON s.user_id = h.user_id
            LEFT JOIN rooms ON rooms.id = s.room_id
            LEFT JOIN hostel_category_discounts discounts ON discounts.category_key = h.category_key
            LEFT JOIN LATERAL (
                SELECT id, admin_comment, status FROM applications a
                WHERE a.student_id = s.id ORDER BY a.created_at DESC, a.id DESC LIMIT 1
            ) core ON TRUE
            LEFT JOIN bookings placement ON placement.application_id = core.id
            ORDER BY h.priority_group, h.created_at
        """)).mappings().all()
        rows = [{**dict(row), "kind": "documents"} for row in documents]
        represented = {row["core_application_id"] for row in rows if row["core_application_id"] is not None}
        legacy = connection.execute(text("""
            SELECT a.id, a.student_id, a.status, a.student_note, a.admin_comment,
                   a.created_at, a.decided_at, u.full_name, u.email, s.phone, r.room_number,
                   COALESCE(placement.discount_percent, 0) AS discount_percent
            FROM applications a JOIN students s ON s.id = a.student_id
            JOIN users u ON u.id = s.user_id
            LEFT JOIN bookings placement ON placement.application_id = a.id
            LEFT JOIN rooms r ON r.id = placement.room_id
            ORDER BY a.created_at, a.id
        """)).mappings().all()
        rows.extend({**dict(row), "kind": "room", "category_key": "general", "priority_group": 2,
                     "core_application_id": row["id"]}
                    for row in legacy if row["id"] not in represented)
    rows.sort(key=lambda row: (row["status"] not in {"new", "review", "pending"}, row["priority_group"], row["created_at"]))
    return {"applications": rows}


@applications_router.patch("/admin/applications/{application_id}/status")
def update_hostel_application_status(application_id: str, update: ApplicationStatusUpdate, current_user: dict = Depends(require_admin)):
    if not re.fullmatch(r"[a-f0-9]{24}", application_id):
        raise HTTPException(status_code=400, detail="Өтініш нөмірі дұрыс емес")
    if update.status not in {"new", "review", "approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Өтініш мәртебесі дұрыс емес")
    comment = update.comment.strip()
    if update.status == "rejected":
        reason_code = update.reason_code or "other"
        if reason_code == "other" and not comment:
            raise HTTPException(status_code=422, detail="Бас тарту себебін жазыңыз")
        comment = _application_rejection_message(reason_code, comment, update.language)
    with engine.begin() as connection:
        application = connection.execute(text("""
            SELECT id, user_id, category_key FROM hostel_applications
            WHERE id = :application_id
        """), {"application_id": application_id}).mappings().first()
        if application is None:
            raise HTTPException(status_code=404, detail="Өтініш табылмады")
        student = connection.execute(text("SELECT id, room_id FROM students WHERE user_id = :user_id FOR UPDATE"),
                                     {"user_id": application["user_id"]}).mappings().first()
        if student is None:
            raise HTTPException(status_code=409, detail="Өтініш студент аккаунтымен байланыстырылмаған. Алдымен аккаунт деректерін реттеңіз.")
        active = connection.execute(text("SELECT 1 FROM bookings WHERE student_id = :student_id AND status = 'active' LIMIT 1"),
                                    {"student_id": student["id"]}).first()
        if student["room_id"] is not None or active:
            raise HTTPException(status_code=409, detail="Студентке бөлме бекітілген. Алдымен тұруды аяқтаңыз.")
        core = connection.execute(text("""
            SELECT id, status FROM applications WHERE student_id = :student_id
            ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE
        """), {"student_id": student["id"]}).mappings().first()
        latest_document = connection.execute(text("""
            SELECT id, status FROM hostel_applications WHERE user_id = :user_id
            ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE
        """), {"user_id": application["user_id"]}).mappings().first()
        if latest_document is None or latest_document["id"] != application_id:
            raise HTTPException(status_code=409, detail="Өтініш мәртебесі өзгерді. Бетті жаңартыңыз.")
        if latest_document["status"] == "rejected" or (core is not None and core["status"] in {"used", "rejected"}):
            raise HTTPException(status_code=409, detail="Бұл өтініш бойынша шешім қабылданған")
        if core is None:
            core_id = connection.execute(text("""
                INSERT INTO applications (student_id, status) VALUES (:student_id, 'pending') RETURNING id
            """), {"student_id": student["id"]}).scalar_one()
        else:
            core_id = core["id"]
        core_status = update.status if update.status in {"approved", "rejected"} else "pending"
        connection.execute(text("UPDATE hostel_applications SET status = :status WHERE id = :application_id"),
                           {"status": update.status, "application_id": application_id})
        connection.execute(text("""
            UPDATE applications SET status = :status, admin_comment = :comment,
                decided_at = CASE WHEN :status IN ('rejected', 'approved') THEN NOW() ELSE NULL END,
                decided_by = CASE WHEN :status IN ('rejected', 'approved') THEN :admin_id ELSE NULL END
            WHERE id = :application_id
        """), {"status": core_status, "comment": comment, "admin_id": current_user["id"], "application_id": core_id})
        if update.status == "rejected":
            _notify_application_rejection(connection, application["user_id"], application_id, comment, update.language)
    return {"message": "Өтініш мәртебесі жаңартылды", "status": core_status,
            "admin_comment": comment, "placement": None}


@applications_router.get("/admin/applications/{application_id}/documents/{document_key}")
def get_hostel_application_document(
    application_id: str,
    document_key: str,
    current_user: dict = Depends(require_admin),
):
    if not re.fullmatch(r"[a-f0-9]{24}", application_id) or document_key not in APPLICATION_DOCUMENT_KEYS:
        raise HTTPException(status_code=404, detail="Құжат табылмады")
    with engine.connect() as connection:
        row = connection.execute(text("""
            SELECT documents_json FROM hostel_applications WHERE id = :application_id
        """), {"application_id": application_id}).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Өтініш табылмады")
    document = next((item for item in row["documents_json"] if item["key"] == document_key), None)
    if document is None:
        raise HTTPException(status_code=404, detail="Құжат табылмады")
    stored_name = document.get("stored_name", "")
    if Path(stored_name).name != stored_name:
        raise HTTPException(status_code=404, detail="Құжат табылмады")
    file_path = APPLICATION_UPLOADS / application_id / stored_name
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Құжат файлы табылмады")
    return FileResponse(file_path, filename=document["name"], media_type=document["content_type"])

@pages_router.get("/student-profile", response_class=HTMLResponse)
def student_profile(request: Request):
    try:
        current_user = require_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return _login_redirect(request)
        raise
    if current_user["role"] != "student":
        raise HTTPException(status_code=403, detail="Студент профилі қолжетімсіз")
    return FileResponse(PROJECT_DIR / "templates/student-profile.html")
    
@pages_router.get("/student-profile-data")
def student_profile_data(current_user: dict = Depends(require_student)):
    user_id = current_user["id"]
    with engine.connect() as connection:
        row = connection.execute(text("""
            SELECT users.id AS user_id, users.full_name, users.email,
                   students.id AS student_id, students.phone, students.room_id AS assigned_room_id,
                   bookings.id AS booking_id, bookings.room_id AS booking_room_id,
                   bookings.check_in, bookings.check_out, bookings.status AS booking_status,
                   rooms.room_number, rooms.floor, rooms.capacity,
                   COALESCE(bookings.amount_due, rooms.price) AS price, rooms.status AS room_status,
                   applications.status AS application_status,
                   payments.id AS payment_id,
                   CASE WHEN bookings.status = 'active' AND bookings.amount_due = 0 THEN 'covered' ELSE payments.status END AS payment_status,
                   payments.receipt_number,
                   submitted.iin_last4, submitted.university, submitted.program,
                   submitted.study_year, submitted.origin_city
            FROM users
            JOIN students ON students.user_id = users.id
            LEFT JOIN LATERAL (
                SELECT id, room_id, check_in, check_out, status, amount_due
                FROM bookings WHERE bookings.student_id = students.id
                ORDER BY bookings.id DESC LIMIT 1
            ) AS bookings ON TRUE
            LEFT JOIN rooms ON rooms.id = COALESCE(students.room_id,
                CASE WHEN bookings.status = 'active' THEN bookings.room_id END)
            LEFT JOIN LATERAL (
                SELECT status FROM applications WHERE applications.student_id = students.id
                ORDER BY applications.created_at DESC, applications.id DESC LIMIT 1
            ) AS applications ON TRUE
            LEFT JOIN LATERAL (
                SELECT id, status, receipt_number FROM payments WHERE payments.booking_id = bookings.id
                ORDER BY payments.id DESC LIMIT 1
            ) AS payments ON TRUE
            LEFT JOIN LATERAL (
                SELECT RIGHT(iin, 4) AS iin_last4, university, program, study_year, origin_city
                FROM hostel_applications
                WHERE user_id = users.id
                ORDER BY created_at DESC, id DESC LIMIT 1
            ) AS submitted ON TRUE
            WHERE users.id = :user_id
        """), {"user_id": user_id}).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Студент профилі табылмады")
    data = dict(row)
    return {
        "student": {key: data[key] for key in ("user_id", "full_name", "email", "student_id", "phone")},
        "room": {key: data[key] for key in ("room_number", "floor", "capacity", "price", "room_status")} if data["room_number"] is not None else None,
        "booking": {key: data[key] for key in ("booking_id", "check_in", "check_out", "booking_status")} if data["booking_id"] is not None else None,
        "submitted_application": {
            "iin_last4": data["iin_last4"], "university": data["university"],
            "program": data["program"], "study_year": data["study_year"],
            "origin_city": data["origin_city"],
        } if data["university"] is not None else None,
        "application_status": data["application_status"],
        "payment_status": data["payment_status"],
        "receipt_number": data["receipt_number"],
        "payment_id": data["payment_id"],
    }

class StudentProfileUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=7, max_length=24)


class StudentPasswordUpdate(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


@pages_router.put("/student-profile-data")
def update_student_profile(
    update: StudentProfileUpdate,
    current_user: dict = Depends(require_student),
):
    user_id = current_user["id"]

    full_name = update.full_name.strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Аты-жөнін кемінде екі таңбамен енгізіңіз")
    phone = _normalize_kz_phone(update.phone.strip())
    with engine.begin() as connection:
        student = connection.execute(text("""
            SELECT id FROM students WHERE user_id = :user_id
        """), {"user_id": user_id}).first()
        if student is None:
            raise HTTPException(status_code=404, detail="Студент профилі табылмады")
        connection.execute(text("""
            UPDATE users SET full_name = :full_name WHERE id = :user_id
        """), {"full_name": full_name, "user_id": user_id})
        connection.execute(text("""
            UPDATE students SET phone = :phone WHERE user_id = :user_id
        """), {"phone": phone, "user_id": user_id})
        connection.execute(text("""
            UPDATE hostel_applications
            SET full_name = :full_name, phone = :phone
            WHERE user_id = :user_id
        """), {"full_name": full_name, "phone": phone, "user_id": user_id})

    return {"full_name": full_name, "phone": phone}


@pages_router.post("/student-profile-password")
def update_student_password(
    update: StudentPasswordUpdate,
    current_user: dict = Depends(require_student),
):
    if len(update.new_password.encode("utf-8")) > 72:
        raise HTTPException(status_code=422, detail="Жаңа құпиясөз 72 байттан аспауы керек")
    with engine.begin() as connection:
        row = connection.execute(text("""
            SELECT password_hash FROM users WHERE id = :user_id FOR UPDATE
        """), {"user_id": current_user["id"]}).mappings().first()
        if row is None or not row["password_hash"] or not pwd_context.verify(update.current_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="Қазіргі құпиясөз дұрыс емес")
        connection.execute(text("""
            UPDATE users SET password_hash = :password_hash WHERE id = :user_id
        """), {"password_hash": pwd_context.hash(update.new_password), "user_id": current_user["id"]})
    return {"message": "Құпиясөз жаңартылды"}


def _get_receipt_data(payment_id: int, current_user: dict) -> dict:
    with engine.connect() as connection:
        row = connection.execute(text("""
            SELECT payments.id, payments.student_id, payments.booking_id, payments.amount,
                   payments.payment_date, payments.paid_at, payments.receipt_number,
                   payments.card_brand, payments.card_last4, payments.provider_ref,
                   payments.status, payments.provider, payments.is_test,
                   users.id AS user_id, users.full_name, users.email,
                   rooms.room_number, rooms.floor, bookings.check_in, bookings.check_out
            FROM payments
            JOIN students ON students.id = payments.student_id
            JOIN users ON users.id = students.user_id
            JOIN bookings ON bookings.id = payments.booking_id
            JOIN rooms ON rooms.id = bookings.room_id
            WHERE payments.id = :payment_id AND payments.status = 'paid'
        """), {"payment_id": payment_id}).mappings().first()
    if row is None or not row["receipt_number"]:
        raise HTTPException(status_code=404, detail="Төленген чек табылмады")
    if current_user["role"] != "admin" and current_user["id"] != row["user_id"]:
        raise HTTPException(status_code=403, detail="Бұл чекті көруге рұқсат жоқ")
    local_zone = ZoneInfo("Asia/Qyzylorda")
    timestamp = row["paid_at"] or row["payment_date"]
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    local_timestamp = timestamp.astimezone(local_zone)
    return {
        "payment_id": row["id"],
        "receipt_number": row["receipt_number"],
        "date": local_timestamp.isoformat(),
        "date_display": local_timestamp.strftime("%d.%m.%Y %H:%M"),
        "student_name": row["full_name"],
        "email": row["email"],
        "room_number": row["room_number"],
        "floor": row["floor"],
        "check_in": row["check_in"].isoformat() if row["check_in"] else "—",
        "check_out": row["check_out"].isoformat() if row["check_out"] else "—",
        "description": "Жатақхана бөлмесінің ақысы",
        "amount": row["amount"],
        "card_brand": row["card_brand"] or "Card",
        "card_last4": row["card_last4"] or "",
        "status": "Төленді",
        "provider_ref": row["provider_ref"] or "—",
        "is_test": bool(row.get("is_test") or row.get("provider") == "sandbox"),
    }


@receipts_router.get("/receipts/{payment_id}/data")
def get_receipt_json(payment_id: int, request: Request):
    return _get_receipt_data(payment_id, require_any_user(request))


@receipts_router.get("/receipts/{payment_id}", response_class=HTMLResponse)
def get_receipt_page(payment_id: int, request: Request):
    try:
        current_user = require_any_user(request)
    except HTTPException as error:
        if error.status_code == 401:
            return _login_redirect(request)
        raise
    receipt = _get_receipt_data(payment_id, current_user)
    template = (PROJECT_DIR / "templates/receipt.html").read_text(encoding="utf-8")
    replacements = {
        "receipt_number": receipt["receipt_number"],
        "date": receipt["date_display"],
        "student_name": receipt["student_name"],
        "email": receipt["email"],
        "room_number": receipt["room_number"],
        "floor": receipt["floor"],
        "check_in": receipt["check_in"],
        "check_out": receipt["check_out"],
        "amount": f'{receipt["amount"]:,.0f}'.replace(",", " "),
        "card_brand": receipt["card_brand"],
        "card_last4": receipt["card_last4"],
        "provider_ref": receipt["provider_ref"],
        "payment_notice": "Сынақ төлемі: нақты ақша алынған жоқ." if receipt["is_test"] else "Бұл электрондық чек төлем жазбасын растайды.",
    }
    for key, value in replacements.items():
        template = template.replace("{{" + key + "}}", html.escape(str(value)))
    return HTMLResponse(template)


for router in (
    auth_router,
    admin_auth_router,
    rooms_router,
    applications_router,
    bookings_router,
    payments_router,
    receipts_router,
    pages_router,
):
    app.include_router(router)
