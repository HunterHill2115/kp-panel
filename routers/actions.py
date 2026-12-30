"""
Akcje sztabowe z panelu: odznaka, awans, degradacja, plus/minus,
zawieszenie, podania, nabór, blacklista.
"""
from datetime import datetime, timezone
from fastapi import APIRouter, Request, Form, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from database import get_db
from models import (
    Officer, Submission, PersonnelLog, ScoreLog, Blacklist,
    RecruitmentStatus, PanelActionLog,
)
from config import get_settings
from discord_actions import (
    apply_rank_role, modify_member, send_channel_message,
    build_officer_nick, build_suspended_nick, RANK_ROLES, RANK_ORDER,
)

router = APIRouter(prefix="/actions", tags=["actions"])
settings = get_settings()


def _user(request: Request) -> dict:
    u = request.session.get("user")
    if not u:
        raise HTTPException(303, headers={"Location": "/login"})
    return u


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _log_action(db: AsyncSession, user: dict, action: str, details: str) -> None:
    db.add(PanelActionLog(
        user_id=user.get("id", 0),
        username=user.get("username", ""),
        action=action,
        details=details,
    ))
    await db.commit()


# ========== ODZNAKA ==========

@router.post("/odznaka")
async def action_odznaka(
    request: Request,
    user_id: int = Form(...),
    ic_name: str = Form(...),
    badge: str = Form(...),
    rank: str = Form(...),
    division: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    guild_id = settings.guild_id
    now = _now()

    officer = (await db.execute(select(Officer).where(Officer.user_id == user_id))).scalar_one_or_none()
    if officer:
        officer.ic_name = ic_name.strip()
        officer.badge_number = badge.strip()
        officer.rank_name = rank.strip()
        officer.division = division.strip()
        officer.updated_at = now
        officer.guild_id = guild_id
        officer.suspended = 0
    else:
        officer = Officer(
            user_id=user_id,
            guild_id=guild_id,
            ic_name=ic_name.strip(),
            badge_number=badge.strip(),
            rank_name=rank.strip(),
            division=division.strip(),
            updated_at=now,
            suspended=0,
        )
        db.add(officer)
    await db.commit()

    # Discord: nick + rola
    msg_parts = ["Zapisano w bazie."]
    if settings.discord_token and guild_id:
        nick = build_officer_nick(badge, division, ic_name)
        ok, err = await modify_member(guild_id, user_id, nick=nick)
        msg_parts.append(f"Nick: {'OK' if ok else err}")
        if rank.strip():
            ok2, info = await apply_rank_role(guild_id, user_id, rank.strip())
            msg_parts.append(f"Rola: {info if ok2 else info}")

        # embed na kanał odznak
        if settings.badges_channel_id:
            embed = {
                "title": "🪪 Karta Służbowa Funkcjonariusza",
                "color": 0xF59E0B,
                "timestamp": now,
                "fields": [
                    {"name": "Funkcjonariusz", "value": f"<@{user_id}>", "inline": True},
                    {"name": "Dane IC", "value": ic_name, "inline": True},
                    {"name": "Nr odznaki", "value": f"**{badge}**", "inline": True},
                    {"name": "Stopień", "value": rank, "inline": True},
                    {"name": "Wydział", "value": division, "inline": True},
                    {"name": "Nick", "value": f"`{nick}`", "inline": False},
                ],
                "footer": {"text": f"Panel web · {user.get('display_name', '')}"},
            }
            await send_channel_message(settings.badges_channel_id, embeds=[embed])

    await _log_action(db, user, "ODZNAKA", f"user={user_id} badge={badge} rank={rank} div={division}")
    return RedirectResponse(f"/officers/{user_id}?ok=" + ",".join(msg_parts), status_code=303)


# ========== AWANS / DEGRADACJA ==========

@router.post("/awans")
async def action_awans(
    request: Request,
    user_id: int = Form(...),
    nowy_stopien: str = Form(...),
    uzasadnienie: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    guild_id = settings.guild_id
    now = _now()

    officer = (await db.execute(select(Officer).where(Officer.user_id == user_id))).scalar_one_or_none()
    old_rank = officer.rank_name if officer else "—"
    ic_name = officer.ic_name if officer else str(user_id)

    if officer:
        officer.rank_name = nowy_stopien.strip()
        officer.updated_at = now
    else:
        db.add(Officer(user_id=user_id, guild_id=guild_id, rank_name=nowy_stopien.strip(), updated_at=now))
    await db.commit()

    role_msg = ""
    if settings.discord_token and guild_id:
        ok, role_msg = await apply_rank_role(guild_id, user_id, nowy_stopien.strip())
        if settings.awanse_channel_id:
            embed = {
                "title": "⬆️ AWANS",
                "description": (
                    f"<@{user_id}> ({ic_name})\n\n"
                    f"**Było:** {old_rank}\n**Jest:** **{nowy_stopien}**\n"
                    f"**Rola:** {role_msg}"
                ),
                "color": 0xF59E0B,
                "fields": [
                    {"name": "Uzasadnienie", "value": uzasadnienie or "—", "inline": False},
                    {"name": "Zatwierdził", "value": user.get("display_name", ""), "inline": True},
                ],
                "timestamp": now,
            }
            await send_channel_message(settings.awanse_channel_id, content=f"<@{user_id}>", embeds=[embed])

    db.add(PersonnelLog(
        guild_id=guild_id, target_user_id=user_id, action="AWANS",
        old_rank=old_rank or "", new_rank=nowy_stopien.strip(),
        reason=uzasadnienie or "", by_user_id=user.get("discord_id") or 0, created_at=now,
    ))
    await db.commit()
    await _log_action(db, user, "AWANS", f"{user_id}: {old_rank} → {nowy_stopien}")
    return RedirectResponse(f"/officers/{user_id}?ok=Awans+zapisany", status_code=303)


@router.post("/degradacja")
async def action_degradacja(
    request: Request,
    user_id: int = Form(...),
    nowy_stopien: str = Form(...),
    uzasadnienie: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    guild_id = settings.guild_id
    now = _now()

    officer = (await db.execute(select(Officer).where(Officer.user_id == user_id))).scalar_one_or_none()
    old_rank = officer.rank_name if officer else "—"
    ic_name = officer.ic_name if officer else str(user_id)

    if officer:
        officer.rank_name = nowy_stopien.strip()
        officer.updated_at = now
        await db.commit()

    role_msg = ""
    if settings.discord_token and guild_id:
        ok, role_msg = await apply_rank_role(guild_id, user_id, nowy_stopien.strip())
        if settings.awanse_channel_id:
            embed = {
                "title": "⬇️ DEGRADACJA",
                "description": (
                    f"<@{user_id}> ({ic_name})\n\n"
                    f"**Było:** {old_rank}\n**Jest:** **{nowy_stopien}**\n"
                    f"**Rola:** {role_msg}"
                ),
                "color": 0x991B1B,
                "fields": [
                    {"name": "Uzasadnienie", "value": uzasadnienie or "—", "inline": False},
                    {"name": "Zatwierdził", "value": user.get("display_name", ""), "inline": True},
                ],
                "timestamp": now,
            }
            await send_channel_message(settings.awanse_channel_id, content=f"<@{user_id}>", embeds=[embed])

    db.add(PersonnelLog(
        guild_id=guild_id, target_user_id=user_id, action="DEGRADACJA",
        old_rank=old_rank or "", new_rank=nowy_stopien.strip(),
        reason=uzasadnienie or "", by_user_id=user.get("discord_id") or 0, created_at=now,
    ))
    await db.commit()
    await _log_action(db, user, "DEGRADACJA", f"{user_id}: {old_rank} → {nowy_stopien}")
    return RedirectResponse(f"/officers/{user_id}?ok=Degradacja+zapisana", status_code=303)


# ========== PLUS / MINUS ==========

@router.post("/score")
async def action_score(
    request: Request,
    user_id: int = Form(...),
    action: str = Form(...),  # PLUS | MINUS
    amount: int = Form(1),
    powod: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    action = action.upper()
    if action not in ("PLUS", "MINUS"):
        raise HTTPException(400, "action must be PLUS or MINUS")
    amount = max(1, min(10, amount))
    now = _now()
    guild_id = settings.guild_id

    db.add(ScoreLog(
        guild_id=guild_id, target_user_id=user_id, action=action,
        amount=amount, reason=powod or action, by_user_id=user.get("discord_id") or 0, created_at=now,
    ))
    await db.commit()

    if settings.discord_token and settings.score_channel_id:
        is_plus = action == "PLUS"
        embed = {
            "title": "➕ PLUS" if is_plus else "➖ MINUS",
            "description": f"<@{user_id}>\n\n**{'+' if is_plus else '-'}{amount}** — {powod or '—'}",
            "color": 0x22C55E if is_plus else 0xEF4444,
            "fields": [{"name": "Wystawił", "value": user.get("display_name", ""), "inline": True}],
            "timestamp": now,
        }
        await send_channel_message(settings.score_channel_id, content=f"<@{user_id}>", embeds=[embed])

    await _log_action(db, user, action, f"user={user_id} x{amount} {powod}")
    return RedirectResponse(f"/officers/{user_id}?ok={action}+x{amount}", status_code=303)


# ========== ZAWIESZENIE / PRZYWRÓCENIE ==========

@router.post("/zawies")
async def action_zawies(
    request: Request,
    user_id: int = Form(...),
    powod: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    officer = (await db.execute(select(Officer).where(Officer.user_id == user_id))).scalar_one_or_none()
    if not officer:
        return RedirectResponse(f"/officers/{user_id}?err=Brak+karty", status_code=303)

    officer.suspended = 1
    officer.updated_at = _now()
    await db.commit()

    if settings.discord_token and settings.guild_id:
        nick = build_suspended_nick(officer.ic_name, officer.badge_number, officer.division)
        await modify_member(settings.guild_id, user_id, nick=nick)
        if settings.badges_channel_id:
            embed = {
                "title": "⛔ ODZNAKA ZAWIESZONA",
                "description": f"<@{user_id}> ({officer.ic_name})\nOdznaka **{officer.badge_number}** · **{officer.rank_name}**",
                "color": 0x7F1D1D,
                "fields": [{"name": "Powód", "value": powod or "—", "inline": False}],
                "timestamp": _now(),
            }
            await send_channel_message(settings.badges_channel_id, content=f"<@{user_id}>", embeds=[embed])

    db.add(PersonnelLog(
        guild_id=settings.guild_id, target_user_id=user_id, action="ZAWIESZENIE",
        old_rank=officer.rank_name or "", new_rank=officer.rank_name or "",
        reason=powod or "", by_user_id=user.get("discord_id") or 0, created_at=_now(),
    ))
    await db.commit()
    await _log_action(db, user, "ZAWIESZENIE", f"user={user_id}")
    return RedirectResponse(f"/officers/{user_id}?ok=Zawieszono", status_code=303)


@router.post("/przywroc")
async def action_przywroc(
    request: Request,
    user_id: int = Form(...),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    officer = (await db.execute(select(Officer).where(Officer.user_id == user_id))).scalar_one_or_none()
    if not officer:
        return RedirectResponse(f"/officers/{user_id}?err=Brak+karty", status_code=303)

    officer.suspended = 0
    officer.updated_at = _now()
    await db.commit()

    if settings.discord_token and settings.guild_id:
        nick = build_officer_nick(officer.badge_number, officer.division, officer.ic_name)
        await modify_member(settings.guild_id, user_id, nick=nick)
        if settings.badges_channel_id:
            embed = {
                "title": "✅ ODZNAKA PRZYWRÓCONA",
                "description": f"<@{user_id}> ({officer.ic_name})\nOdznaka **{officer.badge_number}** · **{officer.rank_name}**",
                "color": 0x22C55E,
                "timestamp": _now(),
            }
            await send_channel_message(settings.badges_channel_id, content=f"<@{user_id}>", embeds=[embed])

    await _log_action(db, user, "PRZYWROCENIE", f"user={user_id}")
    return RedirectResponse(f"/officers/{user_id}?ok=Przywrocono", status_code=303)


# ========== PODANIA ==========

@router.post("/submission")
async def action_submission(
    request: Request,
    submission_id: int = Form(...),
    decision: str = Form(...),  # ACCEPTED | REJECTED
    note: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    decision = decision.upper()
    if decision not in ("ACCEPTED", "REJECTED"):
        raise HTTPException(400)

    sub = (await db.execute(select(Submission).where(Submission.id == submission_id))).scalar_one_or_none()
    if not sub:
        return RedirectResponse("/submissions?err=Nie+znaleziono", status_code=303)

    sub.status = decision
    sub.reviewer_id = user.get("discord_id") or 0
    sub.review_note = note or ""
    await db.commit()
    await _log_action(db, user, f"SUB_{decision}", f"id={submission_id}")
    return RedirectResponse(f"/submissions?status_filter={decision}&ok=Zapisano+#{submission_id}", status_code=303)


# ========== NABÓR ==========

@router.post("/nabor")
async def action_nabor(
    request: Request,
    form_key: str = Form(...),
    is_open: int = Form(...),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    now = _now()
    row = (await db.execute(
        select(RecruitmentStatus).where(RecruitmentStatus.form_key == form_key)
    )).scalar_one_or_none()
    if row:
        row.is_open = 1 if is_open else 0
        row.updated_at = now
        row.updated_by = user.get("discord_id") or 0
    else:
        db.add(RecruitmentStatus(
            form_key=form_key, is_open=1 if is_open else 0,
            updated_at=now, updated_by=user.get("discord_id") or 0,
        ))
    await db.commit()
    await _log_action(db, user, "NABOR", f"{form_key}={'open' if is_open else 'closed'}")
    return RedirectResponse("/recruitment?ok=Zaktualizowano", status_code=303)


# ========== BLACKLISTA ==========

@router.post("/blacklist-add")
async def action_blacklist_add(
    request: Request,
    user_id: int = Form(...),
    powod: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    now = _now()
    existing = (await db.execute(select(Blacklist).where(Blacklist.user_id == user_id))).scalar_one_or_none()
    if existing:
        existing.reason = powod
        existing.by_user_id = user.get("discord_id") or 0
        existing.created_at = now
    else:
        db.add(Blacklist(
            user_id=user_id, guild_id=settings.guild_id,
            reason=powod, by_user_id=user.get("discord_id") or 0, created_at=now,
        ))
    await db.commit()
    await _log_action(db, user, "BLACKLIST_ADD", f"user={user_id}")
    return RedirectResponse("/blacklist?ok=Dodano", status_code=303)


@router.post("/blacklist-remove")
async def action_blacklist_remove(
    request: Request,
    user_id: int = Form(...),
    db: AsyncSession = Depends(get_db),
):
    user = _user(request)
    row = (await db.execute(select(Blacklist).where(Blacklist.user_id == user_id))).scalar_one_or_none()
    if row:
        await db.delete(row)
        await db.commit()
    await _log_action(db, user, "BLACKLIST_REMOVE", f"user={user_id}")
    return RedirectResponse("/blacklist?ok=Usunieto", status_code=303)


# ========== NOWA ODZNAKA (formularz) ==========

@router.post("/odznaka-new")
async def action_odznaka_new(
    request: Request,
    user_id: int = Form(...),
    ic_name: str = Form(...),
    badge: str = Form(...),
    rank: str = Form(...),
    division: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    # to samo co odznaka
    return await action_odznaka(request, user_id, ic_name, badge, rank, division, db)
