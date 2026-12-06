"""Client minimale per un modello LLM locale compatibile con OpenAI."""

import json
import urllib.error
import urllib.request

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import Settings

DEFAULT_BASE_URL = 'http://127.0.0.1:1234/v1'


class LLMClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        model: str = 'local-model',
        api_key: str | None = None,
        timeout: int = 120,
        temperature: float = 0.2,
    ):
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.temperature = temperature

    @classmethod
    def from_settings(cls, settings: 'Settings') -> 'LLMClient':
        return cls(
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout,
            temperature=settings.llm_temperature,
        )

    def _post(self, path: str, payload: dict) -> dict:
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'Ultron/1.0',
        }
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'

        request = urllib.request.Request(
            f'{self.base_url}{path}',
            data=json.dumps(payload).encode('utf-8'),
            headers=headers,
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            corpo = e.read().decode('utf-8', errors='replace')
            raise RuntimeError(f'HTTP {e.code}: {corpo[:500]}') from e
        except urllib.error.URLError as e:
            raise RuntimeError(
                f'Il server del modello locale non risponde su {self.base_url}. '
                'Apri LM Studio, carica il modello e attiva il server locale sulla porta 1234.'
            ) from e

    def _get(self, path: str) -> dict | None:
        request = urllib.request.Request(
            f'{self.base_url}{path}',
            headers={'User-Agent': 'Ultron/1.0'},
            method='GET',
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode('utf-8'))
        except (urllib.error.HTTPError, urllib.error.URLError):
            return None

    def chat(self, messages: list[dict], tools: list[dict] | None = None, temperature: float | None = None) -> dict:
        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': self.temperature if temperature is None else temperature,
        }
        if tools:
            payload['tools'] = tools
            payload['tool_choice'] = 'auto'
        return self._post('/chat/completions', payload)

    def is_available(self) -> bool:
        return self._get('/models') is not None


def tool_schema(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        'type': 'function',
        'function': {
            'name': name,
            'description': description,
            'parameters': {
                'type': 'object',
                'properties': properties,
                'required': required,
            },
        },
    }


def build_tool_schemas() -> list[dict]:
    return [
        tool_schema(
            'list_directory',
            'Elenca i file di una directory.',
            {
                'path': {'type': 'string'},
            },
            ['path'],
        ),
        tool_schema(
            'read_file',
            'Legge il contenuto di un file.',
            {
                'path': {'type': 'string'},
            },
            ['path'],
        ),
        tool_schema(
            'write_file',
            'Scrive contenuto in un file.',
            {
                'path': {'type': 'string'},
                'content': {'type': 'string'},
                'overwrite': {'type': 'boolean'},
            },
            ['path', 'content'],
        ),
        tool_schema(
            'append_file',
            'Aggiunge contenuto alla fine di un file.',
            {
                'path': {'type': 'string'},
                'content': {'type': 'string'},
            },
            ['path', 'content'],
        ),
        tool_schema(
            'tree',
            'Mostra la struttura di una directory.',
            {
                'path': {'type': 'string'},
                'depth': {'type': 'integer'},
            },
            ['path'],
        ),
        tool_schema(
            'git',
            'Esegue un comando Git.',
            {
                'args': {'type': 'array', 'items': {'type': 'string'}},
            },
            ['args'],
        ),
        tool_schema(
            'run_script',
            'Esegue uno script Python autorizzato (richiede conferma esplicita).',
            {
                'script': {'type': 'string'},
                'args': {'type': 'array', 'items': {'type': 'string'}},
            },
            ['script'],
        ),
    ]
