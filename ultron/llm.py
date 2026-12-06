"""Client minimale per un modello LLM locale compatibile con OpenAI."""

import json
import urllib.error
import urllib.request

DEFAULT_BASE_URL = 'http://127.0.0.1:1234/v1'


class LLMClient:
    def __init__(self, base_url: str = DEFAULT_BASE_URL, model: str = 'local-model', api_key: str | None = None, timeout: int = 120):
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.api_key = api_key
        self.timeout = timeout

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

    def chat(self, messages: list[dict], tools: list[dict] | None = None, temperature: float = 0.2) -> dict:
        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': temperature,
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
                'depth': {'type': 'integer'},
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
            },
            ['path', 'content'],
        ),
        tool_schema(
            'tree',
            'Mostra la struttura di una directory.',
            {
                'path': {'type': 'string'},
            },
            ['path'],
        ),
        tool_schema(
            'run_git',
            'Esegue un comando Git.',
            {
                'args': {'type': 'array', 'items': {'type': 'string'}},
            },
            ['args'],
        ),
        tool_schema(
            'run_script',
            'Esegue uno script con argomenti.',
            {
                'script': {'type': 'string'},
                'args': {'type': 'array', 'items': {'type': 'string'}},
            },
            ['script'],
        ),
    ]
