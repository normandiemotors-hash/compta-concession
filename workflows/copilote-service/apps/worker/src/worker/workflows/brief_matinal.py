"""Workflow 'brief-matinal-service' : brief du matin P1/P2/P3, 100 % lecture seule.

Ne PAS mettre on_behalf_of=True : ce workflow est destine a tourner en cron
(schedules). Il lit la boite via Microsoft Graph (client credentials).
"""

import json
from datetime import datetime, timedelta, timezone

import mistralai.workflows as workflows
from pydantic import BaseModel, Field

# NE PAS importer worker.graph_client ici : le sandbox Temporal du workflow
# bloque httpx au niveau module. L'import se fait dans chaque activité.


class BriefInput(BaseModel):
    hours_back: int = Field(default=18, description="Fenetre de lecture (heures)")
    max_emails: int = Field(default=15, description="Nombre max de mails ouverts en entier")


@workflows.activity()
async def collect_emails(hours_back: int, max_emails: int) -> list[dict]:
    """Mails recents (fenetre) + non lus, fusionnes, corps lus pour le top N."""
    from worker import graph_client as graph

    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=hours_back)).isoformat()
    recent = await graph.list_inbox_since(since, top=50)
    unread = await graph.list_unread(top=50)
    seen: set[str] = set()
    merged: list[dict] = []
    for msg in recent + unread:
        if msg["id"] not in seen:
            seen.add(msg["id"])
            merged.append(msg)
    merged.sort(key=lambda m: m.get("receivedDateTime") or "", reverse=True)
    top = merged[:max_emails]
    out: list[dict] = []
    for msg in top:
        try:
            body = await graph.get_message_body(msg["id"])
        except Exception:
            body = msg.get("bodyPreview") or ""
        out.append(
            {
                "id": msg["id"],
                "subject": msg.get("subject"),
                "from": (msg.get("from") or {}).get("emailAddress", {}).get("address")
                or str(msg.get("from")),
                "receivedDateTime": msg.get("receivedDateTime"),
                "isRead": msg.get("isRead"),
                "body": body,
            }
        )
    return out


@workflows.activity()
async def collect_suivi_service() -> list[dict]:
    """Actions en attente : contenu du dossier mail 'SUIVI SERVICE' (s'il existe)."""
    from worker import graph_client as graph

    folder_id = await graph.find_folder_id("SUIVI SERVICE")
    if not folder_id:
        return []
    return await graph.list_folder_messages(folder_id, top=100)


@workflows.activity()
async def collect_agenda() -> list[dict]:
    from worker import graph_client as graph

    now = datetime.now(timezone.utc)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    return await graph.calendar_view(start.isoformat(), end.isoformat())


BRIEF_SYSTEM = (
    "Tu es le copilote service de Mehdi CAUVIN (Customer Service Manager North America, "
    "PACK'R). Tu reponds UNIQUEMENT en francais, de maniere concise et structuree."
)

BRIEF_USER = """Tu prepares mon BRIEF MATINAL a partir des donnees Outlook ci-dessous (lecture seule).

Règles :
- Ignore newsletters, notifications noreply, accusés de lecture, spams.
- Classe chaque mail pertinent :
  P1 = urgent (action aujourd'hui, échéance proche client/fournisseur/facture, mention de moi, blocage projet/production)
  P2 = important (à traiter aujourd'hui/demain, décision ou validation attendue)
  P3 = info (lecture différée, aucune action aujourd'hui)

Format de sortie EXACT :
Titre : "Brief du <jour> <date>"
- 2-3 lignes de synthèse (mails ↔ agenda)
- "P1 - Urgent" puis "P2 - Important" puis "P3 - Info" : pour chaque mail -> expéditeur, sujet, heure reçue, pourquoi cette priorité, action concrète suggérée (1 ligne)
- "Actions en attente (dossier SUIVI SERVICE)" : liste courte (sujet, expéditeur, date)
- "Agenda du jour" : réunions avec horaires
- Si aucun mail pertinent : "Rien de prioritaire ce matin" + agenda quand même.

DONNÉES :
"""


@workflows.activity()
async def compose_brief(payload: dict) -> str:
    from mistralai.workflows.client import get_mistral_client

    client = get_mistral_client(use_executor_credentials=False)
    resp = await client.chat.complete_async(
        model="mistral-medium-latest",
        messages=[
            {"role": "system", "content": BRIEF_SYSTEM},
            {
                "role": "user",
                "content": BRIEF_USER + json.dumps(payload, ensure_ascii=False, default=str)[:60000],
            },
        ],
    )
    return resp.choices[0].message.content or ""


@workflows.workflow.define(name="brief-matinal-service")
# Brief matinal P1/P2/P3, 100 % lecture seule (mails récents + non lus + dossier
# SUIVI SERVICE + agenda du jour). Conçu pour tourner en cron le matin.
class BriefMatinalWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: BriefInput) -> str:
        emails = await collect_emails(input.hours_back, input.max_emails)
        suivi = await collect_suivi_service()
        agenda = await collect_agenda()
        return await compose_brief(
            {
                "emails": emails,
                "suivi_service": [
                    {
                        k: m.get(k)
                        for k in ("id", "subject", "from", "receivedDateTime", "bodyPreview")
                    }
                    for m in suivi
                ],
                "agenda": [
                    {
                        "subject": e.get("subject"),
                        "start": e.get("start", {}).get("dateTime"),
                        "end": e.get("end", {}).get("dateTime"),
                    }
                    for e in agenda
                ],
            }
        )
