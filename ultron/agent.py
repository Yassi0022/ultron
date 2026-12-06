import json
from typing import Callable

from .llm import LLMClient, build_tool_schemas
from .registry import ToolRegistry


SYSTEM_PROMPT = """Sei Ultron, un agente che lavora sul PC dell'utente tramite tool. Procedi un passo alla volta: se ti serve leggere, elencare, scrivere o usare git, chiama il tool adatto invece di indovinare. Non inventare percorsi o nomi di file: se non sai, elenca prima la directory. Dopo ogni tool leggi il risultato e decidi il passo successivo. Quando l'obiettivo è raggiunto, rispondi in italiano, breve e concreto, senza chiamare altri tool. Se un tool restituisce un errore, leggilo e correggi, non ripetere lo stesso comando uguale. Non chiedere conferme inutili; chiedile solo per operazioni distruttive. Non inventare mai percorsi. Se un tool risponde con un errore di percorso, riprova con "." o con un nome relativo semplice. Se un tool fallisce due volte di seguito, fermati e spiega il problema invece di continuare a tentare. Termina SEMPRE con un messaggio di testo in italiano che dice all utente cosa hai fatto e cosa hai trovato. Non terminare mai con un messaggio vuoto."""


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

    def run(self, goal: str, system_prompt: str | None = None) -> str:
        messages = [
            {"role": "system", "content": system_prompt or SYSTEM_PROMPT},
            {"role": "user", "content": goal},
        ]
        schemas = build_tool_schemas()
        ultimo_contenuto = ""
        empty_content_attempts = 0

        for step in range(1, self.max_steps + 1):
            self._log(f"--- passo {step} ---")
            data = self.llm.chat(messages, tools=schemas)
            try:
                message = data["choices"][0]["message"]
            except (KeyError, IndexError) as e:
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

                    last_tool_content = next(
                        (
                            previous_message.get("content", "")
                            for previous_message in reversed(messages)
                            if previous_message.get("role") == "tool"
                        ),
                        "",
                    )
                    self._log("fine")
                    return (
                        "Ho eseguito i tool ma il modello non ha prodotto una risposta finale. "
                        "Ultimo risultato dei tool: "
                        + str(last_tool_content)[:300]
                    )

                self._log("fine")
                return ultimo_contenuto

            messages.append(
                {
                    "role": "assistant",
                    "content": ultimo_contenuto,
                    "tool_calls": tool_calls,
                }
            )
            for call in tool_calls:
                name = call["function"]["name"]
                raw = call["function"].get("arguments") or "{}"
                try:
                    args = json.loads(raw)
                except (json.JSONDecodeError, TypeError) as e:
                    self._log(f"argomenti JSON non validi per {name}: {e}")
                    args = {}
                result = self._execute(name, args)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "name": name,
                        "content": result,
                    }
                )

        return (
            f"Limite di {self.max_steps} passi raggiunto senza chiudere l'obiettivo. "
            f"Ultimo contenuto: {ultimo_contenuto[:300]}"
        )

    def _execute(self, name: str, arguments: dict) -> str:
        try:
            result = json.dumps(
                self.registry.call(name, arguments),
                ensure_ascii=False,
                default=str,
            )[:4000]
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
        if self.verbose:
            print(text, flush=True)
        if self.on_step is not None:
            self.on_step(text)
