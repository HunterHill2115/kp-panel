import os
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Form, Depends, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc

from config import get_settings
from database import init_db, get_db, AsyncSessionLocal
from auth import authenticate_user, seed_default_users
from models import (
    PanelUser, Officer, Submission, DutyLog, Mandat,
    Kartoteka, Ticket, PersonnelLog, ScoreLog, Leave, Blacklist, RecruitmentStatus
)
from routers.actions import router as actions_router
from discord_actions import RANK_ORDER, RANK_ROLES

settings = get_settings()
BASE_DIR = Path(__file__).resolve().parent

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as db:
        await seed_default_users(db)
    yield


app = FastAPI(title="Panel KP Szydłów RP", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, max_age=settings.session_max_age)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.include_router(actions_router)


# ---------- Helpers sesji ----------

def get_current_user(request: Request) -> dict | None:
    return request.session.get("user")


def require_login(request: Request) -> dict:
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    return user


# ---------- Auth routes ----------

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse("login.html", {"request": request, "error": None})


@app.post("/login", response_class=HTMLResponse)
async def login_post(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    user = await authenticate_user(db, username.strip().lower(), password)
    if not user:
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "error": "Błędny login lub hasło."},
            status_code=401,
        )
    request.session["user"] = {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "discord_id": user.discord_id,
        "is_admin": user.is_admin,
    }
    return RedirectResponse("/", status_code=303)


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# ---------- Dashboard ----------

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, db: AsyncSession = Depends(get_db)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    # Statystyki
    officers_count = (await db.execute(select(func.count()).select_from(Officer))).scalar() or 0
    suspended_count = (await db.execute(
        select(func.count()).select_from(Officer).where(Officer.suspended == 1)
    )).scalar() or 0
    pending_subs = (await db.execute(
        select(func.count()).select_from(Submission).where(Submission.status == "PENDING")
    )).scalar() or 0
    mandaty_count = (await db.execute(select(func.count()).select_from(Mandat))).scalar() or 0
    open_tickets = (await db.execute(
        select(func.count()).select_from(Ticket).where(Ticket.status == "open")
    )).scalar() or 0
    blacklist_count = (await db.execute(select(func.count()).select_from(Blacklist))).scalar() or 0
    active_leaves = (await db.execute(
        select(func.count()).select_from(Leave).where(Leave.status == "active")
    )).scalar() or 0

    # Ostatnie podania
    recent_subs = (await db.execute(
        select(Submission).order_by(desc(Submission.id)).limit(8)
    )).scalars().all()

    # Ostatnie mandaty
    recent_mandaty = (await db.execute(
        select(Mandat).order_by(desc(Mandat.id)).limit(5)
    )).scalars().all()

    # Status naborów
    recruit_rows = (await db.execute(select(RecruitmentStatus))).scalars().all()
    recruit_status = {r.form_key: bool(r.is_open) for r in recruit_rows}

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "user": user,
        "stats": {
            "officers": officers_count,
            "suspended": suspended_count,
            "pending_subs": pending_subs,
            "mandaty": mandaty_count,
            "open_tickets": open_tickets,
            "blacklist": blacklist_count,
            "active_leaves": active_leaves,
        },
        "recent_subs": recent_subs,
        "recent_mandaty": recent_mandaty,
        "recruit_status": recruit_status,
    })


# ---------- Funkcjonariusze ----------

@app.get("/officers", response_class=HTMLResponse)
async def officers_list(
    request: Request,
    q: str = "",
    db: AsyncSession = Depends(get_db),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    stmt = select(Officer).order_by(Officer.rank_name, Officer.ic_name)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (Officer.ic_name.ilike(like)) |
            (Officer.badge_number.ilike(like)) |
            (Officer.rank_name.ilike(like)) |
            (Officer.division.ilike(like))
        )
    officers = (await db.execute(stmt)).scalars().all()

    return templates.TemplateResponse("officers.html", {
        "request": request,
        "user": user,
        "officers": officers,
        "q": q,
    })


@app.get("/officers/{user_id}", response_class=HTMLResponse)
async def officer_detail(
    request: Request,
    user_id: int,
    db: AsyncSession = Depends(get_db),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    officer = (await db.execute(select(Officer).where(Officer.user_id == user_id))).scalar_one_or_none()
    if not officer:
        raise HTTPException(404, "Nie znaleziono funkcjonariusza")

    # Plusy / minusy
    scores = (await db.execute(
        select(ScoreLog).where(ScoreLog.target_user_id == user_id).order_by(desc(ScoreLog.id)).limit(20)
    )).scalars().all()
    plus_total = sum(s.amount for s in scores if s.action == "PLUS")
    minus_total = sum(s.amount for s in scores if s.action == "MINUS")

    # Historia kadr
    personnel = (await db.execute(
        select(PersonnelLog).where(PersonnelLog.target_user_id == user_id).order_by(desc(PersonnelLog.id)).limit(15)
    )).scalars().all()

    # Mandaty
    mandaty = (await db.execute(
        select(Mandat).where(Mandat.target_user_id == user_id).order_by(desc(Mandat.id)).limit(10)
    )).scalars().all()

    # Kartoteka
    kartoteka = (await db.execute(
        select(Kartoteka).where(Kartoteka.target_user_id == user_id).order_by(desc(Kartoteka.id)).limit(15)
    )).scalars().all()

    return templates.TemplateResponse("officer_detail.html", {
        "request": request,
        "user": user,
        "officer": officer,
        "scores": scores,
        "plus_total": plus_total,
        "minus_total": minus_total,
        "personnel": personnel,
        "mandaty": mandaty,
        "kartoteka": kartoteka,
        "rank_order": RANK_ORDER,
        "rank_roles": list(RANK_ROLES.keys()),
        "ok": request.query_params.get("ok"),
        "err": request.query_params.get("err"),
    })


# ---------- Podania ----------

@app.get("/submissions", response_class=HTMLResponse)
async def submissions_list(
    request: Request,
    status_filter: str = "PENDING",
    db: AsyncSession = Depends(get_db),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    stmt = select(Submission).order_by(desc(Submission.id)).limit(100)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(Submission.status == status_filter)
    subs = (await db.execute(stmt)).scalars().all()

    return templates.TemplateResponse("submissions.html", {
        "request": request,
        "user": user,
        "subs": subs,
        "status_filter": status_filter,
    })


# ---------- Mandaty ----------

@app.get("/mandaty", response_class=HTMLResponse)
async def mandaty_list(
    request: Request,
    q: str = "",
    db: AsyncSession = Depends(get_db),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    stmt = select(Mandat).order_by(desc(Mandat.id)).limit(100)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(Mandat.target_name.ilike(like))
    rows = (await db.execute(stmt)).scalars().all()

    return templates.TemplateResponse("mandaty.html", {
        "request": request,
        "user": user,
        "mandaty": rows,
        "q": q,
    })


# ---------- Blacklista ----------

@app.get("/blacklist", response_class=HTMLResponse)
async def blacklist_page(request: Request, db: AsyncSession = Depends(get_db)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    rows = (await db.execute(select(Blacklist).order_by(desc(Blacklist.created_at)))).scalars().all()
    return templates.TemplateResponse("blacklist.html", {
        "request": request,
        "user": user,
        "rows": rows,
    })


# ---------- Nabór ----------

@app.get("/recruitment", response_class=HTMLResponse)
async def recruitment_page(request: Request, db: AsyncSession = Depends(get_db)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    FORM_LABELS = {
        "rekrutacja": "Policja (Akademia)",
        "opi": "OPI",
        "wrd": "WRD",
        "wk": "WK",
        "spkp": "SPKP",
        "cbsp": "CBSP",
        "itrd": "ITRD",
    }
    rows = (await db.execute(select(RecruitmentStatus))).scalars().all()
    status_map = {r.form_key: bool(r.is_open) for r in rows}
    # domyślnie otwarte jeśli brak wpisu
    for key in FORM_LABELS:
        if key not in status_map:
            status_map[key] = True

    return templates.TemplateResponse("recruitment.html", {
        "request": request,
        "user": user,
        "labels": FORM_LABELS,
        "status_map": status_map,
    })


# ---------- Placeholdery na kolejne akcje (POST) ----------
# Będą rozbudowane o realne operacje Discord + DB

@app.get("/panels", response_class=HTMLResponse)
async def panels_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse("panels.html", {
        "request": request,
        "user": user,
    })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("PORT", 8000)), reload=True)
