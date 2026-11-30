"""Client Microsoft Graph 100 % LECTURE SEULE (flux client credentials).

Identifiants lus dans les variables d'environnement (bindés depuis des secrets
workspace sur le déploiement) :
    MS_GRAPH_TENANT_ID, MS_GRAPH_CLIENT_ID, MS_GRAPH_CLIENT_SECRET
Aucune valeur secrète n'est jamais loguée ni embarquée dans le code.
"""

import os
import re

import httpx

GRAPH = "https://graph.microsoft.com/v1.0"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"

MSG_SELECT = "id,subject,from,receivedDateTime,bodyPreview,isRead"


def _require_env() -> tuple[str, str, str]:
    tenant = os.environ.get("MS_GRAPH_TENANT_ID", "").strip()
    client_id = os.environ.get("MS_GRAPH_CLIENT_ID", "").strip()
    client_secret = os.environ.get("MS_GRAPH_CLIENT_SECRET", "").strip()
    if not (tenant and client_id and client_secret):
        raise RuntimeError(
            "Identifiants Microsoft Graph manquants. Liez les secrets workspace "
            "MS_GRAPH_TENANT_ID, MS_GRAPH_CLIENT_ID et MS_GRAPH_CLIENT_SECRET "
            "au déploiement (voir README.md)."
        )
    return tenant, client_id, client_secret


async def _token(tenant: str, client_id: str, client_secret: str) -> str:
    async with httpx.AsyncClient(timeout=30) as http:
        resp = await http.post(
            TOKEN_URL.format(tenant=tenant),
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
                "scope": "https://graph.microsoft.com/.default",
            },
        )
        resp.raise_for_status()
        return resp.json()["access_token"]


async def graph_get(path: str, params: dict | None = None) -> dict:
    """GET Graph authentifié. Aucun appel en écriture n'existe dans ce module."""
    tenant, client_id, client_secret = _require_env()
    token = await _token(tenant, client_id, client_secret)
    async with httpx.AsyncClient(timeout=60) as http:
        resp = await http.get(
            f"{GRAPH}{path}", params=params, headers={"Authorization": f"Bearer {token}"}
        )
        resp.raise_for_status()
        return resp.json()


async def list_inbox_since(since_iso: str, top: int = 50) -> list[dict]:
    data = await graph_get(
        "/me/messages",
        params={
            "$top": top,
            "$orderby": "receivedDateTime desc",
            "$select": MSG_SELECT,
            "$filter": f"receivedDateTime ge {since_iso}",
        },
    )
    return data.get("value", [])


async def list_unread(top: int = 50) -> list[dict]:
    data = await graph_get(
        "/me/messages",
        params={
            "$top": top,
            "$orderby": "receivedDateTime desc",
            "$select": MSG_SELECT,
            "$filter": "isRead eq false",
        },
    )
    return data.get("value", [])


async def get_message_body(message_id: str) -> str:
    data = await graph_get(f"/me/messages/{message_id}", params={"$select": "body"})
    body = data.get("body", {})
    content = body.get("content", "") or ""
    if body.get("contentType") == "html":
        content = re.sub(r"<[^>]+>", " ", content)
        content = re.sub(r"\s+", " ", content)
    return content[:8000]


async def find_folder_id(name: str) -> str | None:
    data = await graph_get(
        "/me/mailFolders", params={"$select": "id,displayName", "$top": 100}
    )
    for folder in data.get("value", []):
        if folder.get("displayName", "").upper() == name.upper():
            return folder["id"]
    return None


async def list_folder_messages(
    folder_id: str, top: int = 100, since_iso: str | None = None
) -> list[dict]:
    params: dict = {
        "$top": top,
        "$orderby": "receivedDateTime desc",
        "$select": MSG_SELECT,
    }
    if since_iso:
        params["$filter"] = f"receivedDateTime ge {since_iso}"
    data = await graph_get(f"/me/mailFolders/{folder_id}/messages", params=params)
    return data.get("value", [])


async def calendar_view(start_iso: str, end_iso: str) -> list[dict]:
    data = await graph_get(
        "/me/calendar/calendarView",
        params={
            "startDateTime": start_iso,
            "endDateTime": end_iso,
            "$select": "subject,start,end,location,attendees",
            "$top": 50,
        },
    )
    return data.get("value", [])
