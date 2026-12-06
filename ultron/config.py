"""Configurazione locale con supporto per config.json, dotenv e variabili d'ambiente."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8765
    log_level: str = "INFO"
    workspace: Path = Path("./sandbox")
    scripts_dir: Path = Path("./scripts")
    allowed_scripts: tuple[str, ...] = ()
    script_timeout: int = 30
    max_read_bytes: int = 65536
    token: str | None = None
    log_dir: Path = Path("./logs")
    log_max_bytes: int = 1_048_576
    log_backup_count: int = 5
    llm_base_url: str = "http://127.0.0.1:1234/v1"
    llm_model: str = "local-model"
    llm_api_key: str | None = None
    llm_timeout: int = 120
    llm_temperature: float = 0.2
    agent_max_steps: int = 12
    discord_token: str | None = None
    discord_channel_id: str | None = None
    discord_poll_interval: float = 3.0
    discord_max_message_len: int = 1900
    github_token: str | None = None
    github_repo: str | None = None
    github_branch: str = "main"
    bridge_poll_interval: float = 10.0


def _read_dotenv(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return result
    for num, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"dotenv riga {num}: atteso KEY=VALORE")
        key, value = (part.strip() for part in line.split("=", 1))
        if not key or not key.replace("_", "a").isalnum() or key[0].isdigit():
            raise ValueError(f"dotenv riga {num}: nome variabile non valido {key!r}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            quote, value = value[0], value[1:-1]
            if quote == '"':
                value = value.replace(r"\n", "\n").replace(r"\t", "\t").replace(r'\"', '"').replace(r"\\", "\\")
        else:
            marker = value.find(" #")
            if marker >= 0:
                value = value[:marker].rstrip()
        result[key] = value
    return result


_FLAT_KEY_MAP = {
    "host": "ULTRON_HOST",
    "port": "ULTRON_PORT",
    "log_level": "ULTRON_LOG_LEVEL",
    "workspace": "ULTRON_WORKSPACE",
    "scripts_dir": "ULTRON_SCRIPTS_DIR",
    "allowed_scripts": "ULTRON_ALLOWED_SCRIPTS",
    "script_timeout": "ULTRON_SCRIPT_TIMEOUT",
    "max_read_bytes": "ULTRON_MAX_READ_BYTES",
    "token": "ULTRON_TOKEN",
    "log_dir": "ULTRON_LOG_DIR",
    "log_max_bytes": "ULTRON_LOG_MAX_BYTES",
    "log_backup_count": "ULTRON_LOG_BACKUP_COUNT",
    "llm_base_url": "ULTRON_LLM_BASE_URL",
    "llm_model": "ULTRON_LLM_MODEL",
    "llm_api_key": "ULTRON_LLM_API_KEY",
    "llm_timeout": "ULTRON_LLM_TIMEOUT",
    "llm_temperature": "ULTRON_LLM_TEMPERATURE",
    "agent_max_steps": "ULTRON_AGENT_MAX_STEPS",
    "discord_token": "ULTRON_DISCORD_TOKEN",
    "discord_channel_id": "ULTRON_DISCORD_CHANNEL_ID",
    "discord_poll_interval": "ULTRON_DISCORD_POLL_INTERVAL",
    "discord_max_message_len": "ULTRON_DISCORD_MAX_MESSAGE_LEN",
    "github_token": "ULTRON_GITHUB_TOKEN",
    "github_repo": "ULTRON_GITHUB_REPO",
    "github_branch": "ULTRON_GITHUB_BRANCH",
    "bridge_poll_interval": "ULTRON_BRIDGE_POLL_INTERVAL",
}

_SECTION_KEY_MAP = {
    "logging": {
        "level": "ULTRON_LOG_LEVEL",
        "dir": "ULTRON_LOG_DIR",
        "max_bytes": "ULTRON_LOG_MAX_BYTES",
        "backup_count": "ULTRON_LOG_BACKUP_COUNT",
    },
    "llm": {
        "base_url": "ULTRON_LLM_BASE_URL",
        "model": "ULTRON_LLM_MODEL",
        "api_key": "ULTRON_LLM_API_KEY",
        "timeout": "ULTRON_LLM_TIMEOUT",
        "temperature": "ULTRON_LLM_TEMPERATURE",
    },
    "agent": {
        "max_steps": "ULTRON_AGENT_MAX_STEPS",
    },
    "discord": {
        "token": "ULTRON_DISCORD_TOKEN",
        "channel_id": "ULTRON_DISCORD_CHANNEL_ID",
        "poll_interval": "ULTRON_DISCORD_POLL_INTERVAL",
        "max_message_len": "ULTRON_DISCORD_MAX_MESSAGE_LEN",
    },
    "bridge": {
        "github_token": "ULTRON_GITHUB_TOKEN",
        "github_repo": "ULTRON_GITHUB_REPO",
        "github_branch": "ULTRON_GITHUB_BRANCH",
        "poll_interval": "ULTRON_BRIDGE_POLL_INTERVAL",
    },
}


def _stringify_json_value(key: str, value: Any) -> str:
    if value is None:
        return ""
    if key == "ULTRON_ALLOWED_SCRIPTS" and isinstance(value, list):
        return ",".join(str(item).strip() for item in value if str(item).strip())
    return str(value)


def _read_json_config(path: Path, required: bool) -> dict[str, str]:
    if not path.exists():
        if required:
            raise FileNotFoundError(f"File di configurazione non trovato: {path}")
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"config.json non valido ({path}): {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"config.json deve contenere un oggetto JSON ({path})")

    result: dict[str, str] = {}
    for key, value in raw.items():
        if key in _SECTION_KEY_MAP:
            if not isinstance(value, dict):
                raise ValueError(f"La sezione {key!r} in config.json deve essere un oggetto")
            for subkey, subval in value.items():
                env_key = _SECTION_KEY_MAP[key].get(subkey)
                if env_key:
                    result[env_key] = _stringify_json_value(env_key, subval)
        elif key in _FLAT_KEY_MAP:
            env_key = _FLAT_KEY_MAP[key]
            result[env_key] = _stringify_json_value(env_key, value)
        elif key.startswith("ULTRON_"):
            result[key] = _stringify_json_value(key, value)
    return result


def _positive_int(name: str, value: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve essere un intero positivo (ricevuto {value!r})") from exc
    if number <= 0:
        raise ValueError(f"{name} deve essere maggiore di zero (ricevuto {number})")
    return number


def _non_negative_int(name: str, value: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve essere un intero >= 0 (ricevuto {value!r})") from exc
    if number < 0:
        raise ValueError(f"{name} non può essere negativo (ricevuto {number})")
    return number


def _positive_float(name: str, value: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve essere un numero positivo (ricevuto {value!r})") from exc
    if number <= 0:
        raise ValueError(f"{name} deve essere maggiore di zero (ricevuto {number})")
    return number


def _non_negative_float(name: str, value: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve essere un numero >= 0 (ricevuto {value!r})") from exc
    if number < 0:
        raise ValueError(f"{name} non può essere negativo (ricevuto {number})")
    return number


def load(
    environ: Mapping[str, str] | None = None,
    dotenv_path: str | Path | None = None,
    config_path: str | Path | None = None,
) -> Settings:
    dotenv_values = _read_dotenv(Path(dotenv_path) if dotenv_path is not None else Path(".env"))
    env_values = dict(os.environ if environ is None else environ)

    explicit_config = config_path if config_path is not None else (
        env_values.get("ULTRON_CONFIG") or dotenv_values.get("ULTRON_CONFIG")
    )
    json_path = Path(explicit_config) if explicit_config else Path("config.json")
    json_values = _read_json_config(json_path, required=bool(explicit_config))

    values: dict[str, str] = {}
    values.update(json_values)
    values.update(dotenv_values)
    values.update(env_values)

    scripts = tuple(item.strip() for item in values.get("ULTRON_ALLOWED_SCRIPTS", "").split(",") if item.strip())
    token = values.get("ULTRON_TOKEN", "").strip() or None
    llm_api_key = values.get("ULTRON_LLM_API_KEY", "").strip() or None
    discord_token = values.get("ULTRON_DISCORD_TOKEN", "").strip() or None
    discord_channel_id = values.get("ULTRON_DISCORD_CHANNEL_ID", "").strip() or None
    github_token = values.get("ULTRON_GITHUB_TOKEN", "").strip() or None
    github_repo = values.get("ULTRON_GITHUB_REPO", "").strip() or None

    return Settings(
        host=values.get("ULTRON_HOST", "127.0.0.1").strip(),
        port=_positive_int("ULTRON_PORT", values.get("ULTRON_PORT", "8765")),
        log_level=values.get("ULTRON_LOG_LEVEL", "INFO").strip().upper(),
        workspace=Path(values.get("ULTRON_WORKSPACE", "./sandbox")).expanduser(),
        scripts_dir=Path(values.get("ULTRON_SCRIPTS_DIR", "./scripts")).expanduser(),
        allowed_scripts=scripts,
        script_timeout=_positive_int("ULTRON_SCRIPT_TIMEOUT", values.get("ULTRON_SCRIPT_TIMEOUT", "30")),
        max_read_bytes=_positive_int("ULTRON_MAX_READ_BYTES", values.get("ULTRON_MAX_READ_BYTES", "65536")),
        token=token,
        log_dir=Path(values.get("ULTRON_LOG_DIR", "./logs")).expanduser(),
        log_max_bytes=_positive_int("ULTRON_LOG_MAX_BYTES", values.get("ULTRON_LOG_MAX_BYTES", "1048576")),
        log_backup_count=_non_negative_int("ULTRON_LOG_BACKUP_COUNT", values.get("ULTRON_LOG_BACKUP_COUNT", "5")),
        llm_base_url=values.get("ULTRON_LLM_BASE_URL", "http://127.0.0.1:1234/v1").strip(),
        llm_model=values.get("ULTRON_LLM_MODEL", "local-model").strip(),
        llm_api_key=llm_api_key,
        llm_timeout=_positive_int("ULTRON_LLM_TIMEOUT", values.get("ULTRON_LLM_TIMEOUT", "120")),
        llm_temperature=_non_negative_float("ULTRON_LLM_TEMPERATURE", values.get("ULTRON_LLM_TEMPERATURE", "0.2")),
        agent_max_steps=_positive_int("ULTRON_AGENT_MAX_STEPS", values.get("ULTRON_AGENT_MAX_STEPS", "12")),
        discord_token=discord_token,
        discord_channel_id=discord_channel_id,
        discord_poll_interval=_positive_float(
            "ULTRON_DISCORD_POLL_INTERVAL", values.get("ULTRON_DISCORD_POLL_INTERVAL", "3.0")
        ),
        discord_max_message_len=_positive_int(
            "ULTRON_DISCORD_MAX_MESSAGE_LEN", values.get("ULTRON_DISCORD_MAX_MESSAGE_LEN", "1900")
        ),
        github_token=github_token,
        github_repo=github_repo,
        github_branch=values.get("ULTRON_GITHUB_BRANCH", "main").strip() or "main",
        bridge_poll_interval=_positive_float(
            "ULTRON_BRIDGE_POLL_INTERVAL", values.get("ULTRON_BRIDGE_POLL_INTERVAL", "10.0")
        ),
    )
