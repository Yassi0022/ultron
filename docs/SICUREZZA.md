# Sicurezza

Ultron è un prototipo locale a privilegi limitati, non una protezione contro un PC già compromesso. Non esporre il servizio in rete.

| Minaccia | Mitigazione | Stato |
|---|---|---|
| Comando distruttivo | Nessuna shell generica; script Python allowlisted, confinati, senza shell, con timeout e conferma esplicita. | Implementato per script; comandi arbitrari assenti |
| Path traversal, path assoluto esterno, symlink in fuga | Rifiuto di `..`, risoluzione canonica e verifica che il target resti nella root. Filesystem read-only. | Implementato |
| Prompt injection in file letto | Il tool restituisce testo come dato, non lo interpreta né esegue. Un futuro modello dovrà considerare i file non attendibili. | Tool implementato; policy del modello pianificata |
| Script non whitelisted | Allowlist esatta di nomi `.py` semplici, directory dedicata; allowlist vuota per default. | Implementato |
| Token rubato/riutilizzato | Token casuale di almeno 24 caratteri richiesto dal launcher, confronto `secrets.compare_digest`, bind loopback, token mai registrato nei log. | Implementato; gestione/rotazione avanzata pianificata |
| JSON malformato o richiesta eccessiva | Limite body 64 KiB, validazione argomenti e traceback solo nei log locali. | Implementato |

## Regole operative

- Copiare `.env.example` in `.env`, generare un token forte e non committare `.env`.
- Non impostare host di rete e non configurare port forwarding o tunnel.
- Gli strumenti filesystem non scrivono. Il runner esegue solo script autorizzati, con conferma esplicita.
- Proteggere anche `logs/actions.jsonl`; i file letti e l'output dei programmi sono input non attendibili.
