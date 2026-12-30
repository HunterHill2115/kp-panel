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


def get_current_user(request: Request) -> dict | None:
    return request.session.get("user")


def require_login(request: Request) -> dict:
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    return user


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
            {"request": request, "error": "Błędny login lub hasło"},
        )
    request.session["user"] = {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "discord_id": user.discord_id,
        "role": user.role,
    }
    return RedirectResponse("/", status_code=303)


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, db: AsyncSession = Depends(get_db)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    officers_c = (await db.execute(select(func.count()).select_from(Officer))).scalar() or 0
    suspended_c = (await db.execute(select(func.count()).select_from(Officer).where(Officer.suspended == 1))).scalar() or 0
    pending_c = (await db.execute(select(func.count()).select_from(Submission).where(Submission.status == "PENDING"))).scalar() or 0
    mandaty_c = (await db.execute(select(func.count()).select_from(Mandat))).scalar() or 0
    tickets_c = (await db.execute(select(func.count()).select_from(Ticket).where(Ticket.status == "open"))).scalar() or 0
    bl_c = (await db.execute(select(func.count()).select_from(Blacklist))).scalar() or 0
    leaves_c = (await db.execute(select(func.count()).select_from(Leave).where(Leave.status == "active"))).scalar() or 0

    recent_subs = (await db.execute(select(Submission).order_by(desc(Submission.id)).limit(8))).scalars().all()
    recent_mandaty = (await db.execute(select(Mandat).order_by(desc(Mandat.id)).limit(8))).scalars().all()

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "user": user,
        "stats": {
            "officers": officers_c,
            "suspended": suspended_c,
            "pending": pending_c,
            "mandaty": mandaty_c,
            "tickets": tickets_c,
            "blacklist": bl_c,
            "leaves": leaves_c,
        },
        "recent_subs": recent_subs,
        "recent_mandaty": recent_mandaty,
    })

