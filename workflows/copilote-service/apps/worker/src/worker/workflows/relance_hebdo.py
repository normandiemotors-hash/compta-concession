"""Workflow 'relance-hebdo-service' : rapport hebdomadaire de relance, lecture seule.

Lit le dossier SUIVI SERVICE (actions ouvertes), les mails service des 7 derniers
jours et le dossier TACHES TRAITEES, puis produit un rapport de relance en français.
Destine a un cron hebdomadaire (ex. vendredi 16h00).
"""

import json
from datetime import datetime, timedelta, timezone

import mistralai.workflows as workflows
from pydantic import BaseModel, Field

# NE PAS importer worker.graph_client ici : le sandbox Temporal du workflow
# bloque httpx au niveau module. L'import se fait dans chaque activité.


class RelanceInput(BaseModel):
    days_back: int = Field(default=7, description="Fenetre en jours")


@workflows.activity()
async def collect_open_actions() -> list[dict]:
    from worker import graph_client as graph

    folder_id = await graph.find_folder_id("SUIVI SERVICE")
    if not folder_id:
        return []
    return await graph.list_folder_messages(folder_id, top=100)


@workflows.activity()
async def collect_recent_service_emails(days_back: int) -> list[dict]:
    from worker import graph_client as graph

    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=days_back)).isoformat()
    return await graph.list_inbox_since(since, top=100)


@workflows.activity()
async def collect_closed_recently(days_back: int) -> list[dict]:
    from worker import graph_client as graph

    folder_id = await graph.find_folder_id("TACHES TRAITEES")
    if not folder_id:
        return []
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=days_back)).isoformat()
    return await graph.list_folder_messages(folder_id, top=50, since_iso=since)


RELANCE_SYSTEM = (
    "Tu es le copilote service de Mehdi CAUVIN (PACK'R). Tu reponds UNIQUEMENT en "
    "francais, concis et structure."
)

RELANCE_USER = r"""Tu produis mon RAPPORT HEBDOMADAIRE de relance service a partir des donnees Outlook.

Repère les mails "service" : motifs SP\d+, AF\d+, RFQ, devis, quotation, quote, intervention, facture, UPG, PRT, TRA.

Format de sortie EXACT :
Titre : "Relance service — semaine du <date> au <date>"
- "En retard / à risque" : actions avec échéance dépassée ou proche -> qui relancer, quoi dire (1 ligne)
- "En cours (SUIVI SERVICE)" : actions ouvertes, âge en jours, prochaine étape
- "Nouveaux cette semaine (à intégrer au suivi)" : mails service reçus mais pas encore suivis
- "Clôturés cette semaine (TACHES TRAITEES)" : résumé court
- "Recommandations" : 3-5 relances prioritaires pour lundi matin

DONNÉES :
"""


@workflows.activity()
async def compose_relance(payload: dict) -> str:
    from mistralai.workflows.client import get_mistral_client

    client = get_mistral_client(use_executor_credentials=False)
    resp = await client.chat.complete_async(
        model="mistral-medium-latest",
        messages=[
            {"role": "system", "content": RELANCE_SYSTEM},
            {
                "role": "user",
                "content": RELANCE_USER
                + json.dumps(payload, ensure_ascii=False, default=str)[:60000],
            },
        ],
    )
    return resp.choices[0].message.content or ""


def _slim(messages: list[dict]) -> list[dict]:
    return [
        {
            k: m.get(k)
            for k in ("id", "subject", "from", "receivedDateTime", "bodyPreview", "isRead")
        }
        for m in messages
    ]


@workflows.workflow.define(name="relance-hebdo-service")
# Rapport hebdomadaire de relance, 100 % lecture seule (SUIVI SERVICE + mails 7j
# + clôturés). Cron hebdo (vendredi 16h).
class RelanceHebdoWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: RelanceInput) -> str:
        ouverts = await collect_open_actions()
        nouveaux = await collect_recent_service_emails(input.days_back)
        clotures = await collect_closed_recently(input.days_back)
        return await compose_relance(
            {
                "actions_ouvertes_suivi_service": _slim(ouverts),
                "mails_recents_7j": _slim(nouveaux),
                "clotures_recentes": _slim(clotures),
            }
        )
