# Copilote service PRNA — worker Workflows (automatisation)

Automatisation **100 % lecture seule** de la boîte Outlook pro de Mehdi CAUVIN
(`M.CAUVIN@packr.com`) via Microsoft Graph (flux *client credentials*) :

| Workflow | Rôle | Schedule prévu |
|---|---|---|
| `brief-matinal-service` | Brief du matin P1/P2/P3 (mails récents + non lus + dossier `SUIVI SERVICE` + agenda du jour) | tous les jours ouvrés à 8h00 (America/New_York) |
| `relance-hebdo-service` | Rapport hebdomadaire de relance (actions ouvertes, nouveaux mails service, clôturés) | vendredi 16h00 (America/New_York) |

Aucun envoi, aucun brouillon, aucun déplacement : le worker ne fait que des **GET**.

## Prérequis (une fois, côté Mehdi / IT)

1. **App registration Entra ID** (portail Azure) : flux *client credentials*, permissions
   **application** `Mail.Read`, `Calendars.Read`, `User.Read` (consentement admin requis),
   scope par défaut `https://graph.microsoft.com/.default`. Noter `tenant_id`, `client_id`
   et la valeur du **client secret**.
2. **3 secrets workspace dans Mistral Studio** (Studio › Secrets) :
   `ms_graph_tenant_id`, `ms_graph_client_id`, `ms_graph_client_secret`.
   ⚠️ Ne jamais coller ces valeurs dans un chat ou un commit.
3. **Lier les secrets au déploiement** : Studio › Deployments › `copilote-service` ›
   Secret bindings, ou via l'API avec `secrets=[{"secret_name": "ms_graph_tenant_id",
   "env_var_name": "MS_GRAPH_TENANT_ID"}, ...]`.
4. Créer le dossier mail **`SUIVI SERVICE`** dans Outlook (suivi des actions en attente ;
   `TACHES TRAITEES` sert de « fait »).

## Déploiement (déjà fait via l'API Mistral)

- Dépôt : `normandiemotors-hash/compta-concession`, branche `vibe/copilote-service-2dd40b`
- `build_directory` : `workflows/copilote-service`
- `dockerfile_path` : `deploy/docker/Dockerfile.worker`
- déploiement : `copilote-service` (non hardened — aucune identité OBO, donc compatible cron)

## Schedules (créés via l'API)

- `brief-matinal-service` : cron `0 8 * * 1-5`, `time_zone_name=America/New_York`
- `relance-hebdo-service` : cron `0 16 * * 5`, `time_zone_name=America/New_York`

Le résultat de chaque exécution est lisible dans Studio › Workflows › exécutions.

## Développement local

```bash
cd workflows/copilote-service
uv venv && source .venv/bin/activate
uv pip install -r requirements.txt
export PYTHONPATH=$PWD/apps/worker/src
# renseigner .env (MS_GRAPH_*) puis :
python -m worker.entrypoints.worker
```

Test sans modèle ni Graph : `python -c "import worker.workflows.brief_matinal, worker.workflows.relance_hebdo; print('ok')"` avec `PYTHONPATH=apps/worker/src`.
