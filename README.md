# Ultron

Ultron è un agente personale locale: un demone Python sul tuo PC con strumenti confinati alla workspace, logging su file con rotazione, bridge Discord e bridge per task remoti.

## Requisiti e installazione

- **Python 3.11 o superiore**
- Nessuna dipendenza esterna richiesta a runtime (solo libreria standard Python; `pytest` è usato per i test).

```powershell
git clone <url-repo> ultron
cd ultron
python --version
```

## Configurazione (`config.json`, `.env`, variabili d'ambiente)

Le impostazioni vengono lette con questa priorità:
1. Variabili d'ambiente (`ULTRON_*`)
2. File `.env`
3. File `config.json` (oppure percorso indicato da `ULTRON_CONFIG`)
4. Valori di default

### Setup rapido

1. Crea `.env` e genera un token per il demone HTTP:

   ```powershell
   Copy-Item .env.example .env
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

2. Incolla il token in `.env` alla voce `ULTRON_TOKEN=`. Non committare `.env`.
3. (Opzionale) Copia `config.example.json` in `config.json` per personalizzare LLM, agente, logging e bridge:

   ```powershell
   Copy-Item config.example.json config.json
   ```

Principali opzioni configurabili (`config.json` / `.env`):
- **Demone**: `ULTRON_HOST` (`127.0.0.1`), `ULTRON_PORT` (`8765`), `ULTRON_TOKEN`, `ULTRON_WORKSPACE` (`./sandbox`), `ULTRON_SCRIPTS_DIR` (`./scripts`), `ULTRON_ALLOWED_SCRIPTS`.
- **LLM & Agente**: `ULTRON_LLM_BASE_URL` (`http://127.0.0.1:1234/v1`), `ULTRON_LLM_MODEL` (`local-model`), `ULTRON_LLM_API_KEY`, `ULTRON_LLM_TIMEOUT` (`120`), `ULTRON_LLM_TEMPERATURE` (`0.2`), `ULTRON_AGENT_MAX_STEPS` (`12`).
- **Logging**: `ULTRON_LOG_LEVEL` (`INFO`), `ULTRON_LOG_DIR` (`./logs`), `ULTRON_LOG_MAX_BYTES` (`1048576`), `ULTRON_LOG_BACKUP_COUNT` (`5`).
- **Discord**: `ULTRON_DISCORD_TOKEN`, `ULTRON_DISCORD_CHANNEL_ID`, `ULTRON_DISCORD_POLL_INTERVAL` (`3.0`), `ULTRON_DISCORD_MAX_MESSAGE_LEN` (`1900`).
- **Bridge GitHub**: `ULTRON_GITHUB_TOKEN`, `ULTRON_GITHUB_REPO` (`owner/repo`), `ULTRON_GITHUB_BRANCH` (`main`), `ULTRON_BRIDGE_POLL_INTERVAL` (`10.0`).

## Comandi principali

- **Avviare i test**:

  ```powershell
  python -m pytest -v
  ```

- **Avviare il demone HTTP locale**:

  ```powershell
  python run.py
  ```

  Endpoint disponibili:
  - `GET /health` (pubblico)
  - `GET /tools` (protetto da `Authorization: Bearer <token>`)
  - `POST /run` (protetto da `Authorization: Bearer <token>`)

  ```powershell
  curl.exe -H "Authorization: Bearer IL_TUO_TOKEN" http://127.0.0.1:8765/tools
  curl.exe -H "Authorization: Bearer IL_TUO_TOKEN" -H "Content-Type: application/json" -d '{"tool":"list_directory","arguments":{"path":"."}}' http://127.0.0.1:8765/run
  ```

- **Eseguire l'agente locale con un obiettivo** (con LM Studio / server compatibile OpenAI):

  ```powershell
  python run_agent.py "crea un file notes.md con la lista della spesa"
  python run_agent.py --plan "crea un file notes.md con la lista della spesa"
  python run_agent.py --plan --verify "implementa la funzione e verifica i test"
  ```

  - `--plan`: genera e stampa prima un piano numerato senza usare tool, poi esegue l'obiettivo.
  - `--verify`: se nella workspace esistono file di test, esegue `python -m pytest -q` al termine e richiede fino a 2 cicli di correzione se fallisce.

- **Avviare il bridge Discord**:

  ```powershell
  python -m ultron.discord_bridge
  ```

  Comandi in chat Discord: `!tools`, `!run {"tool":"list_directory","arguments":{"path":"."},"confirmed":false}`, `!help`.

- **Avviare il bridge di task remoti (GitHub)**:

  ```powershell
  python bridge.py --once
  python bridge.py
  ```

  Legge `queue/task.json`, scrive `queue/result_<id>.json` (con `log_path`), aggiorna `queue/status.json` e scrive `queue/heartbeat.json` a ogni ciclo.

## Tool e contratto di risposta

Tutti i tool (`list_directory`, `read_file`, `tree`, `write_file`, `append_file`, `git`, `run_script`) restituiscono sempre un dizionario JSON con `"ok": true` (e i dati del risultato) oppure `"ok": false` e `"error": "..."`, senza propagare eccezioni grezze al modello.

- I percorsi filesystem sono confinati alla workspace tramite `resolve_safe`.
- I tool sensibili marcati con `requires_confirmation=True` (come `run_script`) richiedono conferma esplicita (`{"status": "confirmation_required"}` se invocati senza conferma).
- `git` consente solo i sottocomandi in allowlist (`status`, `diff`, `log`, `add`, `commit`, `push`, `pull`, `branch`, `rev-parse`, `show`, `ls-files`, `checkout`) e blocca opzioni distruttive (`reset`, `clean`, `rebase`, `--force`, `-f`, `--hard`, `filter-branch`).

## Logging

- **Log applicativo con rotazione**: salvato in `<ULTRON_LOG_DIR>/ultron.log` tramite `RotatingFileHandler` (dimensione massima e numero di backup configurabili) oltre all'output su console.
- **Audit delle chiamate tool HTTP**: registrato in `<ULTRON_LOG_DIR>/actions.jsonl` (con fallback su stdout se non scrivibile).
