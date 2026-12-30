"""
Akcje Discord przez REST API (httpx) – bez pełnego bota.
Wymaga DISCORD_TOKEN w .env.
"""
from __future__ import annotations
import logging
from typing import Optional, Dict, List, Tuple
import httpx
from config import get_settings

log = logging.getLogger("panel.discord")
API = "https://discord.com/api/v10"
settings = get_settings()


def _headers() -> dict:
    token = settings.discord_token
    if not token:
        raise RuntimeError("Brak DISCORD_TOKEN w .env panelu")
    return {
        "Authorization": f"Bot {token}",
        "Content-Type": "application/json",
    }


def parse_rank_roles(raw: str) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for part in (raw or "").split(","):
        part = part.strip()
        if ":" not in part:
            continue
        name, rid = part.split(":", 1)
        name, rid = name.strip(), rid.strip()
        if name and rid.isdigit():
            out[name] = int(rid)
    return out


RANK_ROLES = parse_rank_roles(
    __import__("os").getenv(
        "RANK_ROLES",
        "Posterunkowy:1581829970454388917,Starszy Posterunkowy:1581829969716453547,"
        "Sierżant:1581829968948764672,Starszy Sierżant:1581829968399302727,"
        "Sierżant Sztabowy:1581829960442712064,Młodszy Aspirant:1581826309661659237,"
        "Aspirant:1581826308818862220,Starszy Aspirant:1581826307904512042,"
        "Aspirant Sztabowy:1581826307312984084,Podkomisarz:1581826306499416104,"
        "Komisarz:1581826305744306197,Nadkomisarz:1581826305018568734,"
        "Podinspektor:1581826304872022067,Nadinspektor:1581826300086067210",
    )
)

RANK_ORDER: List[str] = [
    n.strip()
    for n in __import__("os").getenv(
        "RANK_ORDER",
        "Kursant,Posterunkowy,Starszy Posterunkowy,Sierżant,Starszy Sierżant,"
        "Sierżant Sztabowy,Młodszy Aspirant,Aspirant,Starszy Aspirant,"
        "Aspirant Sztabowy,Podkomisarz,Komisarz,Nadkomisarz,Podinspektor,Nadinspektor",
    ).split(",")
    if n.strip()
]


async def send_channel_message(
    channel_id: int,
    content: str = "",
    embeds: Optional[list] = None,
) -> Tuple[bool, str]:
    if not channel_id:
        return False, "Brak channel_id"
    payload: dict = {}
    if content:
        payload["content"] = content
    if embeds:
        payload["embeds"] = embeds
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            f"{API}/channels/{channel_id}/messages",
            headers=_headers(),
            json=payload,
        )
    if r.status_code in (200, 201):
        return True, "OK"
    return False, f"Discord {r.status_code}: {r.text[:200]}"


async def modify_member(
    guild_id: int,
    user_id: int,
    *,
    nick: Optional[str] = None,
    roles: Optional[List[int]] = None,
) -> Tuple[bool, str]:
    """Zmiana nicku i/lub pełnej listy ról członka."""
    payload: dict = {}
    if nick is not None:
        payload["nick"] = nick[:32]
    if roles is not None:
        payload["roles"] = [str(r) for r in roles]
    if not payload:
        return False, "Brak zmian"
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.patch(
            f"{API}/guilds/{guild_id}/members/{user_id}",
            headers=_headers(),
            json=payload,
        )
    if r.status_code in (200, 204):
        return True, "OK"
    return False, f"Discord {r.status_code}: {r.text[:200]}"


async def get_member_roles(guild_id: int, user_id: int) -> Tuple[bool, List[int], str]:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(
            f"{API}/guilds/{guild_id}/members/{user_id}",
            headers=_headers(),
        )
    if r.status_code != 200:
        return False, [], f"Discord {r.status_code}: {r.text[:150]}"
    data = r.json()
    roles = [int(x) for x in data.get("roles", [])]
    return True, roles, "OK"


async def add_role(guild_id: int, user_id: int, role_id: int) -> Tuple[bool, str]:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.put(
            f"{API}/guilds/{guild_id}/members/{user_id}/roles/{role_id}",
            headers=_headers(),
        )
    if r.status_code in (200, 204):
        return True, "OK"
    return False, f"Discord {r.status_code}: {r.text[:150]}"


async def remove_role(guild_id: int, user_id: int, role_id: int) -> Tuple[bool, str]:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.delete(
            f"{API}/guilds/{guild_id}/members/{user_id}/roles/{role_id}",
            headers=_headers(),
        )
    if r.status_code in (200, 204):
        return True, "OK"
    return False, f"Discord {r.status_code}: {r.text[:150]}"


async def apply_rank_role(guild_id: int, user_id: int, rank_name: str) -> Tuple[bool, str]:
    """Nadaje rolę stopnia, zdejmuje inne role ze RANK_ROLES."""
    matched = None
    for name in RANK_ROLES:
        if name.lower() == rank_name.strip().lower():
            matched = name
            break
    if not matched:
        return False, f"Nieznany stopień: {rank_name}. Dostępne: {', '.join(RANK_ROLES.keys())}"

    new_role_id = RANK_ROLES[matched]
    ok, current, err = await get_member_roles(guild_id, user_id)
    if not ok:
        return False, err

    # zdejmij inne rank roles
    other_ids = set(RANK_ROLES.values()) - {new_role_id}
    for rid in current:
        if rid in other_ids:
            await remove_role(guild_id, user_id, rid)

    if new_role_id not in current:
        ok2, err2 = await add_role(guild_id, user_id, new_role_id)
        if not ok2:
            return False, err2
    return True, matched


def build_officer_nick(badge: str, division: str, ic_name: str) -> str:
    badge_clean = (badge or "").lstrip("#").strip()
    unit = (division or "").strip()
    name = (ic_name or "").strip()
    nick = f"[{badge_clean}/{unit}] {name}"
    if len(nick) > 32:
        prefix = f"[{badge_clean}/{unit}] "
        nick = prefix + name[: max(1, 32 - len(prefix))]
    return nick


def build_suspended_nick(ic_name: str, badge: str = "", division: str = "") -> str:
    base = (ic_name or "Funkcjonariusz").strip()
    nick = f"[ZAWIESZONY] {base}"
    return nick[:32]
