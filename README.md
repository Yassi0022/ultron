# Ultron

Ultron è un agente personale locale: un demone Python sul tuo PC con strumenti limitati, sandbox e conferma esplicita prima di eseguire script. Si costruisce **un livello alla volta**: ogni livello deve funzionare prima di iniziare il successivo.

## Stato dei livelli

| Livello | Componente | Stato |
|---|---|---|
| 1 | Demone HTTP locale, configurazione, autenticazione e health check | ✅ Completato |
| 2 | Strumenti e sandbox (file in sola lettura, script autorizzati con conferma) | ⏳ In attesa |
| 3 | Memoria locale | ⏳ In attesa |
| 4 | Instradamento dei modelli | ⏳ In attesa |
| 5 | Voce | ⏳ In attesa |
| 6 | HUD / interfaccia | ⏳ In attesa |

Il nucleo e le primitive sicure iniziali sono inclusi; i livelli futuri non servono per avviare il demone.

## Requisiti e avvio su Windows

Python **3.11 o superiore**. Nessun pacchetto esterno o accesso Internet richiesto.

1. In PowerShell, nella cartella del progetto, verifica `python --version`.
2. Crea `.env` e genera il token:

   ```powershell
   Copy-Item .env.example .env
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

3. Incolla il token generato in `.env` dopo `ULTRON_TOKEN=`. Non condividere il token e non committare `.env`.
4. Avvia: `python run.py`
5. Health check: [http://127.0.0.1:8765/health](http://127.0.0.1:8765/health). Ferma con `Ctrl+C`.

## API locale

Le richieste protette richiedono `Authorization: Bearer <token>` con il valore di `ULTRON_TOKEN`:

```powershell
curl.exe -H "Authorization: Bearer IL_TUO_TOKEN" http://127.0.0.1:8765/tools
curl.exe -H "Authorization: Bearer IL_TUO_TOKEN" -H "Content-Type: application/json" -d '{"tool":"list_directory","arguments":{"path":"."}}' http://127.0.0.1:8765/run
```

`GET /health` è pubblico; `/tools` e `/run` sono protetti. Dettagli in `docs/ARCHITETTURA.md` e `docs/SICUREZZA.md`.

## Sicurezza e confini

- Il servizio ascolta su `127.0.0.1`; il launcher rifiuta host esposti in rete. Token obbligatorio e confronto in tempo costante.
- Il filesystem è in sola lettura e confinato alla workspace. Nessuna scrittura senza conferma esplicita; gli script richiedono allowlist, cartella dedicata e conferma.
- Ogni richiesta/azione viene registrata in `logs/actions.jsonl` (fallback stdout se non scrivibile).
- Nessun tunnel, modello o accesso Internet è necessario o incluso. Niente shell generica.

Ultron è locale: un agente esterno non controlla il PC. Il proprietario avvia le operazioni e resta in controllo. Non esporre il demone a Internet.
