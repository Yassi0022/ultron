import json
import logging
from typing import Any, Callable

from .llm import LLMClient, build_tool_schemas, tool_schema
from .registry import ToolRegistry

logger = logging.getLogger(__name__)

_DUPLICATE_CALL_MESSAGE = (
    "hai già chiamato questo tool con gli stessi argomenti e non ha funzionato. "
    "Cambia approccio o concludi spiegando il problema."
)


SYSTEM_PROMPT = """Sei Ultron, un agente che lavora sul PC dell'utente tramite tool. Procedi un passo alla volta: se ti serve leggere, elencare, scrivere o usare git, chiama il tool adatto invece di indovinare. Non inventare percorsi o nomi di file: se non sai, elenca prima la directory. Dopo ogni tool leggi il risultato e decidi il passo successivo. Quando l'obiettivo è raggiunto, rispondi in italiano, breve e concreto, senza chiamare altri tool. Se un tool restituisce un errore, leggilo e correggi, non ripetere lo stesso comando uguale. Non chiedere conferme inutili; chiedile solo per operazioni distruttive. Non inventare mai percorsi. Se un tool risponde con un errore di percorso, riprova con "." o con un nome relativo semplice. Se un tool fallisce due volte di seguito, fermati e spiega il problema invece di continuare a tentare. Termina SEMPRE con un messaggio di testo in italiano che dice all utente cosa hai fatto e cosa hai trovato. Non terminare mai con un messaggio vuoto."""


PLAN_SYSTEM_PROMPT = (
    "Sei Ultron in modalità pianificazione. Non hai accesso ai tool in questa fase. "
    "Produci esclusivamente un elenco numerato e conciso in italiano dei passi previsti per raggiungere l'obiettivo."
)


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        max_steps: int = 12,
        verbose: bool = True,
        on_step: Callable[[str], None] | None = None,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.max_steps = max_steps
        self.verbose = verbose
        self.on_step = on_step
        self.last_messages: list[dict[str, Any]] = []

    def plan(self, goal: str, system_prompt: str | None = None) -> str:
        """Genera un elenco numerato di passi previsti usando solo testo (nessun tool)."""
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt or PLAN_SYSTEM_PROMPT},
            {"role": "user", "content": goal},
        ]
        self._log("--- pianificazione ---")
        try:
            data = self.llm.chat(messages, tools=None)
        except Exception as exc:
            self._log(f"errore LLM in pianificazione: {type(exc).__name__}: {exc}")
            return f"1. Procedi direttamente sull'obiettivo (pianificazione non riuscita: {exc})."
        try:
            message = data["choices"][0]["message"]
            content = (message.get("content") or "").strip() if isinstance(message, dict) else ""
        except (KeyError, IndexError, TypeError):
            content = ""
        if not content:
            return "1. Analizza l'obiettivo nella workspace.\n2. Esegui i passi necessari e verifica il risultato."
        self._log(content)
        return content

    def _build_schemas(self) -> list[dict[str, Any]]:
        registered = {item["name"]: item for item in self.registry.list_tools()}
        known = {
            schema["function"]["name"]: schema
            for schema in build_tool_schemas()
            if isinstance(schema.get("function"), dict) and schema["function"].get("name")
        }
        schemas: list[dict[str, Any]] = []
        for name, meta in registered.items():
            if name in known:
                schemas.append(known[name])
            else:
                schemas.append(
                    tool_schema(
                        name,
                        meta.get("description") or f"Esegue il tool {name}.",
                        {},
                        [],
                    )
                )
        return schemas

    def _parse_arguments(self, name: str, raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return {}
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError) as e:
            self._log(f"argomenti JSON non validi per {name}: {e}")
            return {}
        if not isinstance(parsed, dict):
            self._log(
                f"argomenti JSON non validi per {name}: atteso oggetto dict, ricevuto {type(parsed).__name__}"
            )
            return {}
        return parsed

    @staticmethod
    def _call_signature(name: str, raw: Any) -> tuple[str, str]:
        if isinstance(raw, dict):
            return (name, json.dumps(raw, sort_keys=True, ensure_ascii=False))
        text = raw if isinstance(raw, str) else str(raw)
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return (name, json.dumps(parsed, sort_keys=True, ensure_ascii=False))
        except (json.JSONDecodeError, TypeError):
            pass
        return (name, text.strip())

    @staticmethod
    def _last_tool_content(messages: list[dict[str, Any]]) -> str:
        return next(
            (
                str(previous_message.get("content", ""))
                for previous_message in reversed(messages)
                if previous_message.get("role") == "tool"
                and previous_message.get("content") != _DUPLICATE_CALL_MESSAGE
            ),
            "",
        )

    def run(
        self,
        goal: str,
        system_prompt: str | None = None,
        history: list[dict[str, Any]] | None = None,
    ) -> str:
        if history:
            messages: list[dict[str, Any]] = [dict(m) for m in history]
            messages.append({"role": "user", "content": goal})
        else:
            messages = [
                {"role": "system", "content": system_prompt or SYSTEM_PROMPT},
                {"role": "user", "content": goal},
            ]
        self.last_messages = messages
        schemas = self._build_schemas()
        ultimo_contenuto = ""
        empty_content_attempts = 0
        repeat_counts: dict[tuple[str, str], int] = {}

        for step in range(1, self.max_steps + 1):
            self._log(f"--- passo {step} ---")
            try:
                data = self.llm.chat(messages, tools=schemas or None)
            except Exception as exc:
                self._log(f"errore LLM: {type(exc).__name__}: {exc}")
                return f"Errore durante la comunicazione con il modello: {exc}"

            try:
                message = data["choices"][0]["message"]
                if not isinstance(message, dict):
                    raise TypeError("message non è un dict")
            except (KeyError, IndexError, TypeError) as e:
                self._log(f"risposta LLM non valida: {e}")
                return f"Errore: risposta LLM non valida: {e}"

            ultimo_contenuto = message.get("content") or ""
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                if not ultimo_contenuto.strip():
                    if empty_content_attempts < 2:
                        empty_content_attempts += 1
                        messages.append(
                            {
                                "role": "user",
                                "content": "Rispondi ora all utente in italiano, in una o due frasi, riassumendo cosa hai fatto e il risultato. Non chiamare altri tool.",
                            }
                        )
                        continue

                    last_tool_content = self._last_tool_content(messages)
                    self._log("fine")
                    return (
                        "Ho eseguito i tool ma il modello non ha prodotto una risposta finale. "
                        "Ultimo risultato dei tool: "
                        + str(last_tool_content)[:300]
                    )

                messages.append({"role": "assistant", "content": ultimo_contenuto})
                self._log("fine")
                return ultimo_contenuto

            messages.append(
                {
                    "role": "assistant",
                    "content": ultimo_contenuto,
                    "tool_calls": tool_calls,
                }
            )
            turn_signatures: set[tuple[str, str]] = set()
            for call in tool_calls:
                func = call.get("function") if isinstance(call, dict) else None
                if not isinstance(func, dict) or not func.get("name"):
                    self._log("tool call malformata ricevuta dal modello")
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id", "") if isinstance(call, dict) else "",
                            "name": "",
                            "content": "errore: tool call malformata",
                        }
                    )
                    continue

                name = str(func["name"])
                raw = func.get("arguments") or "{}"
                signature = self._call_signature(name, raw)
                turn_signatures.add(signature)
                repeat_count = repeat_counts.get(signature, 0) + 1
                repeat_counts[signature] = repeat_count

                if repeat_count >= 3:
                    last_tool_content = self._last_tool_content(messages)
                    self._log("fine")
                    return (
                        "Mi sono bloccato: stavo ripetendo la stessa chiamata allo stesso tool "
                        "con gli stessi argomenti senza ottenere risultati. Ultimo risultato utile: "
                        + str(last_tool_content)[:300]
                    )

                if repeat_count == 2:
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id", ""),
                            "name": name,
                            "content": _DUPLICATE_CALL_MESSAGE,
                        }
                    )
                    continue

                args = self._parse_arguments(name, raw)
                result = self._execute(name, args)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "name": name,
                        "content": result,
                    }
                )

            repeat_counts = {sig: repeat_counts[sig] for sig in turn_signatures}

        self._log("fine")
        return (
            f"Limite di {self.max_steps} passi raggiunto senza chiudere l'obiettivo. "
            f"Ultimo contenuto: {ultimo_contenuto[:300]}"
        )

    def _execute(self, name: str, arguments: dict) -> str:
        try:
            result = self.registry.call(name, arguments)
            if isinstance(result, dict) and result.get("status") == "confirmation_required":
                result = (
                    "questo tool richiede conferma esplicita e non è utilizzabile in autonomia. "
                    "Usa un altro tool, per esempio write_file per creare il file, oppure "
                    "spiega all utente quale comando deve lanciare lui a mano."
                )
            else:
                result = json.dumps(result, ensure_ascii=False, default=str)[:4000]   
        except KeyError:
            result = "errore: tool inesistente -> " + name
        except PermissionError as e:
            result = "permesso negato: " + str(e)
        except TimeoutError:
            result = "errore: operazione troppo lenta, interrotta"
        except Exception as e:
            result = f"errore: {type(e).__name__}: {e}"
        self._log(result)
        return result

    def _log(self, text: str) -> None:
        logger.info("%s", text)
        if self.verbose:
            print(text, flush=True)
        if self.on_step is not None:
            self.on_step(text)
