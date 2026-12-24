from __future__ import annotations

import hashlib
import logging
import os
import time
import uuid
from datetime import date

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.auth import get_current_active_user
from app.auth import router as auth_router
from app.db import get_db
from app.logging_config import configure_logging, request_id_var
from app.metrics import (
    APP_HEALTH,
    APP_INFO,
    ASCENTS_COMPLETED,
    HTTP_REQUEST_DURATION,
    HTTP_REQUESTS,
)
from app.models import (
    Ascent,
    Climber,
    Group,
    GroupClimber,
    Mountain,
    Report,
    User,
)
from app.schemas import (
    AscentCreate,
    AscentRead,
    ClimberCreate,
    ClimberRead,
    GroupClimberCreate,
    GroupClimberRead,
    GroupCreate,
    GroupRead,
    MountainCreate,
    MountainRead,
    ReportCreate,
    ReportRead,
)
from app.security import decrypt_data, encrypt_data
from app.ui import router as ui_router

load_dotenv()
configure_logging()

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Alpine Club API",
    version=os.getenv("APP_VERSION", "0.2.0"),
    description="API для учёта альпинистов с шифрованием ПДн и JWT-аутентификацией",
)

APP_INFO.labels(
    version=os.getenv("APP_VERSION", "0.2.0"),
    environment=os.getenv("APP_ENV", "development"),
    git_sha=os.getenv("GIT_SHA", "unknown"),
).set(1)


@app.middleware("http")
async def observe_requests(request, call_next):
    """Logs one structured record per request and records Prometheus metrics.

    Request bodies, cookies and Authorization headers are never logged.
    """
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    token = request_id_var.set(request_id)
    method = request.method
    path = request.url.path
    start = time.perf_counter()
    status = 500
    error: Exception | None = None

    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception as exc:
        error = exc
        raise
    finally:
        duration_ms = (time.perf_counter() - start) * 1000
        route = request.scope.get("route")
        metric_path = getattr(route, "path", path) if route is not None else path

        if metric_path != "/metrics":
            HTTP_REQUESTS.labels(
                method=method, path=metric_path, status=str(status)
            ).inc()
            HTTP_REQUEST_DURATION.labels(method=method, path=metric_path).observe(
                duration_ms / 1000
            )

        result = "ok" if status < 400 else "error"
        extra = {
            "event": "http_request",
            "operation": f"{method} {path}",
            "method": method,
            "path": path,
            "status": status,
            "result": result,
            "duration_ms": round(duration_ms, 2),
        }
        if error is not None:
            logger.error(
                "http_request",
                extra=extra,
                exc_info=(type(error), error, error.__traceback__),
            )
        elif status >= 500:
            logger.error("http_request", extra=extra)
        elif status >= 400:
            logger.warning("http_request", extra=extra)
        else:
            logger.info("http_request", extra=extra)

        request_id_var.reset(token)


# Подключаем раздачу статических файлов (CSS, картинки и т.д.)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Подключаем роутер аутентификации
app.include_router(auth_router)

# Подключаем роутер пользовательского интерфейса (HTML-страницы)
app.include_router(ui_router)

ALLOWED_EXPERIENCE_LEVELS = {"beginner", "intermediate", "advanced", "expert"}
ALLOWED_ROLES = {"member", "leader", "instructor", "medic"}
ALLOWED_REPORT_TYPES = {"final", "incident", "medical"}


def hash_email(email: str) -> str:
    """Создаёт детерминированный хэш email для поиска"""
    return hashlib.sha256(email.encode()).hexdigest()


def climber_to_read_schema(climber: Climber) -> ClimberRead:
    """Преобразует модель Climber в схему с дешифрованными данными"""
    return ClimberRead(
        id=climber.id,
        full_name=decrypt_data(climber.full_name_encrypted),
        email=decrypt_data(climber.email_encrypted),
        birth_date=climber.birth_date,
        experience_level=climber.experience_level,
        medical_clearance=climber.medical_clearance,
    )


@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        APP_HEALTH.set(0)
        logger.exception(
            "health_check",
            extra={
                "event": "health_check",
                "operation": "GET /health",
                "result": "error",
            },
        )
        raise HTTPException(
            status_code=503,
            detail={"status": "error", "database": "unavailable"},
        ) from exc

    APP_HEALTH.set(1)
    logger.info(
        "health_check",
        extra={
            "event": "health_check",
            "operation": "GET /health",
            "result": "ok",
        },
    )
    return {
        "status": "ok",
        "database": "ok",
        "version": os.getenv("APP_VERSION", "0.2.0"),
    }


@app.get("/version")
def version():
    """Версия работающего релиза — для проверки после развёртывания (CD)."""
    return {
        "version": os.getenv("APP_VERSION", "0.2.0"),
        "git_sha": os.getenv("GIT_SHA", "unknown"),
        "environment": os.getenv("APP_ENV", "development"),
    }


@app.get("/metrics", include_in_schema=False)
def metrics():
    """Метрики Prometheus в текстовом формате."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ============================================
# Mountains (не требуют аутентификации для чтения)
# ============================================


@app.get("/api/mountains", response_model=list[MountainRead])
def list_mountains(db: Session = Depends(get_db)):
    return db.query(Mountain).all()


@app.post("/api/mountains", response_model=MountainRead, status_code=201)
def create_mountain(
    payload: MountainCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    mountain = Mountain(**payload.model_dump())
    db.add(mountain)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Mountain with this name already exists"
        )
    db.refresh(mountain)
    return mountain


@app.get("/api/mountains/{mountain_id}", response_model=MountainRead)
def get_mountain(mountain_id: int, db: Session = Depends(get_db)):
    mountain = db.get(Mountain, mountain_id)
    if not mountain:
        raise HTTPException(status_code=404, detail="Mountain not found")
    return mountain


# ============================================
# Climbers (с шифрованием ПДн)
# ============================================


@app.get("/api/climbers", response_model=list[ClimberRead])
def list_climbers(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    climbers = db.query(Climber).all()
    return [climber_to_read_schema(c) for c in climbers]


@app.post("/api/climbers", response_model=ClimberRead, status_code=201)
def create_climber(
    payload: ClimberCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if payload.experience_level not in ALLOWED_EXPERIENCE_LEVELS:
        raise HTTPException(status_code=422, detail="Invalid experience_level")
    if payload.birth_date > date.today():
        raise HTTPException(
            status_code=422, detail="birth_date cannot be in the future"
        )

    # Шифруем ПДн перед сохранением
    full_name_encrypted = encrypt_data(payload.full_name)
    email_encrypted = encrypt_data(payload.email) if payload.email else None
    email_hash = hash_email(payload.email) if payload.email else None

    climber = Climber(
        full_name_encrypted=full_name_encrypted,
        email_encrypted=email_encrypted,
        email_hash=email_hash,
        birth_date=payload.birth_date,
        experience_level=payload.experience_level,
        medical_clearance=payload.medical_clearance,
    )
    db.add(climber)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Climber with this email already exists"
        )
    db.refresh(climber)

    return climber_to_read_schema(climber)


@app.get("/api/climbers/{climber_id}", response_model=ClimberRead)
def get_climber(
    climber_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    climber = db.get(Climber, climber_id)
    if not climber:
        raise HTTPException(status_code=404, detail="Climber not found")
    return climber_to_read_schema(climber)


# ============================================
# Groups
# ============================================


@app.get("/api/groups", response_model=list[GroupRead])
def list_groups(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    return db.query(Group).all()


@app.post("/api/groups", response_model=GroupRead, status_code=201)
def create_group(
    payload: GroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    group = Group(**payload.model_dump())
    db.add(group)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Group with this name already exists"
        )
    db.refresh(group)
    return group


@app.get("/api/groups/{group_id}", response_model=GroupRead)
def get_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    group = db.get(Group, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    return group


@app.post(
    "/api/groups/{group_id}/climbers", response_model=GroupClimberRead, status_code=201
)
def add_climber_to_group(
    group_id: int,
    payload: GroupClimberCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    group = db.get(Group, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    climber = db.get(Climber, payload.climber_id)
    if not climber:
        raise HTTPException(status_code=404, detail="Climber not found")

    if payload.role not in ALLOWED_ROLES:
        raise HTTPException(status_code=422, detail="Invalid role")

    existing = (
        db.query(GroupClimber)
        .filter(
            GroupClimber.group_id == group_id,
            GroupClimber.climber_id == payload.climber_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Climber already in group")

    membership = GroupClimber(
        group_id=group_id,
        climber_id=payload.climber_id,
        role=payload.role,
    )
    db.add(membership)
    db.commit()
    db.refresh(membership)
    return membership


@app.get("/api/groups/{group_id}/climbers", response_model=list[GroupClimberRead])
def list_group_climbers(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    group = db.get(Group, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    return db.query(GroupClimber).filter(GroupClimber.group_id == group_id).all()


# ============================================
# Ascents
# ============================================


@app.get("/api/ascents", response_model=list[AscentRead])
def list_ascents(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    return db.query(Ascent).all()


@app.post("/api/ascents", response_model=AscentRead, status_code=201)
def create_ascent(
    payload: AscentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if payload.end_date < payload.start_date:
        raise HTTPException(
            status_code=422, detail="end_date cannot be earlier than start_date"
        )

    if not db.get(Mountain, payload.mountain_id):
        raise HTTPException(status_code=404, detail="Mountain not found")
    if not db.get(Group, payload.group_id):
        raise HTTPException(status_code=404, detail="Group not found")

    ascent = Ascent(**payload.model_dump(), status="planned")
    db.add(ascent)
    db.commit()
    db.refresh(ascent)
    return ascent


@app.get("/api/ascents/{ascent_id}", response_model=AscentRead)
def get_ascent(
    ascent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ascent = db.get(Ascent, ascent_id)
    if not ascent:
        raise HTTPException(status_code=404, detail="Ascent not found")
    return ascent


@app.post("/api/ascents/{ascent_id}/complete", response_model=AscentRead)
def complete_ascent(
    ascent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ascent = (
        db.query(Ascent)
        .options(joinedload(Ascent.group).joinedload(Group.memberships))
        .filter(Ascent.id == ascent_id)
        .first()
    )
    if not ascent:
        raise HTTPException(status_code=404, detail="Ascent not found")

    if ascent.status == "completed":
        return ascent
    if ascent.status == "cancelled":
        raise HTTPException(status_code=409, detail="Cannot complete cancelled ascent")
    if len(ascent.group.memberships) == 0:
        raise HTTPException(
            status_code=409, detail="Cannot complete ascent without group participants"
        )

    ascent.status = "completed"
    db.commit()
    db.refresh(ascent)
    ASCENTS_COMPLETED.inc()
    return ascent


@app.post("/api/ascents/{ascent_id}/cancel", response_model=AscentRead)
def cancel_ascent(
    ascent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ascent = db.get(Ascent, ascent_id)
    if not ascent:
        raise HTTPException(status_code=404, detail="Ascent not found")
    if ascent.status == "completed":
        raise HTTPException(status_code=409, detail="Cannot cancel completed ascent")
    if ascent.status == "cancelled":
        return ascent

    ascent.status = "cancelled"
    db.commit()
    db.refresh(ascent)
    return ascent


# ============================================
# Reports
# ============================================


@app.get("/api/reports", response_model=list[ReportRead])
def list_reports(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    return db.query(Report).all()


@app.post("/api/reports", response_model=ReportRead, status_code=201)
def create_report(
    payload: ReportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if payload.report_type not in ALLOWED_REPORT_TYPES:
        raise HTTPException(status_code=422, detail="Invalid report_type")

    ascent = db.get(Ascent, payload.ascent_id)
    if not ascent:
        raise HTTPException(status_code=404, detail="Ascent not found")
    if ascent.status != "completed":
        raise HTTPException(
            status_code=409, detail="Report can be created only for completed ascent"
        )

    report = Report(**payload.model_dump())
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


@app.get("/api/reports/{report_id}", response_model=ReportRead)
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    report = db.get(Report, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@app.get("/api/ascents/{ascent_id}/reports", response_model=list[ReportRead])
def list_ascent_reports(
    ascent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if not db.get(Ascent, ascent_id):
        raise HTTPException(status_code=404, detail="Ascent not found")
    return db.query(Report).filter(Report.ascent_id == ascent_id).all()
