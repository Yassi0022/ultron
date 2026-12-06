# Architettura di Ultron

Ultron è un processo Python locale sviluppato **un livello alla volta**: ogni livello va verificato prima di iniziare il successivo.

| # | Livello | Responsabilità | Stato |
|---|---|---|---|
| 1 | Demone | HTTP locale, configurazione, token, health check e dispatch | ✅ Implementato |
| 2 | Tools + sandbox | Strumenti confinati e operazioni autorizzate | ⏳ Pianificato |
| 3 | Memoria | Persistenza locale controllata e ispezionabile | ⏳ Pianificato |
| 4 | Model routing | Instradamento fra modelli locali o eventualmente remoti | ⏳ Pianificato |
| 5 | Voce | Interfaccia vocale con autorizzazioni | ⏳ Pianificato |
| 6 | HUD | Interfaccia visuale locale | ⏳ Pianificato |

Il repository contiene primitive iniziali del livello 2 (filesystem read-only, allowlist e conferma script); non abilita scritture arbitrarie o una shell. Memoria, routing, voce e HUD non sono presenti.

## Confine locale

Il demone ascolta per default su `127.0.0.1:8765`. Loopback limita l'accesso alle applicazioni sul PC. Il token protegge tutti gli endpoint tranne health; `run.py` rifiuta host diversi da `127.0.0.1` e `localhost`.

Non è previsto alcun tunnel. Un eventuale accesso remoto futuro dovrà essere iniziato **dal PC verso l'esterno** (solo connessione outbound), senza porte in ingresso né esposizione diretta del demone.

Un eventuale Gemma locale da 4B è opzionale, non serve a tool/configurazione/health e non viene scaricato o avviato. Inizialmente non c'è frontend. Un agente esterno non controlla il PC: proprietario e conferme restano in controllo.
