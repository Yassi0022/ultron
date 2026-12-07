"""Tests for configuration loading (config.json/dotenv/env) and rotating logging."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from ultron import config
from ultron.logging_config import configure_logging


def test_config_loads_json_dotenv_and_env_precedence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "host": "127.0.0.1",
                "port": 9001,
                "allowed_scripts": ["alpha.py", "beta.py"],
                "logging": {
                    "level": "DEBUG",
                    "dir": str(tmp_path / "logs"),
                    "max_bytes": 2048,
                    "backup_count": 3,
                },
                "llm": {
                    "base_url": "http://127.0.0.1:9999/v1",
                    "model": "qwen-test",
                    "timeout": 45,
                    "temperature": 0.4,
                },
                "agent": {"max_steps": 20},
                "discord": {"poll_interval": 5.5, "max_message_len": 1500},
                "bridge": {"github_repo": "user/private-repo", "github_branch": "dev", "poll_interval": 15},
            }
        ),
        encoding="utf-8",
    )
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(
        "ULTRON_LLM_MODEL=dotenv-model\nULTRON_AGENT_MAX_STEPS=16\n",
        encoding="utf-8",
    )

    settings = config.load(
        environ={"ULTRON_LLM_MODEL": "env-model"},
        dotenv_path=dotenv_path,
        config_path=cfg_path,
    )

    assert settings.port == 9001
    assert settings.allowed_scripts == ("alpha.py", "beta.py")
    assert settings.log_level == "DEBUG"
    assert settings.log_dir == tmp_path / "logs"
    assert settings.log_max_bytes == 2048
    assert settings.log_backup_count == 3
    assert settings.llm_base_url == "http://127.0.0.1:9999/v1"
    assert settings.llm_model == "env-model"
    assert settings.llm_timeout == 45
    assert settings.llm_temperature == 0.4
    assert settings.agent_max_steps == 16
    assert settings.discord_poll_interval == 5.5
    assert settings.discord_max_message_len == 1500
    assert settings.github_repo == "user/private-repo"
    assert settings.github_branch == "dev"
    assert settings.bridge_poll_interval == 15.0


def test_config_loads_path_from_ultron_config_env(tmp_path: Path) -> None:
    cfg_path = tmp_path / "custom.json"
    cfg_path.write_text('{"llm": {"model": "custom-json-model"}}', encoding="utf-8")

    settings = config.load(
        environ={"ULTRON_CONFIG": str(cfg_path)},
        dotenv_path=tmp_path / "missing.env",
    )
    assert settings.llm_model == "custom-json-model"

    with pytest.raises(FileNotFoundError):
        config.load(
            environ={"ULTRON_CONFIG": str(tmp_path / "nonexistent.json")},
            dotenv_path=tmp_path / "missing.env",
        )


def test_rotating_file_logging_creates_and_rotates_files(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    try:
        configure_logging(level="INFO", log_dir=log_dir, max_bytes=200, backup_count=2)
        test_logger = logging.getLogger("ultron.test_rotation")
        for idx in range(25):
            test_logger.info("Messaggio di test numero %02d - padding per rotazione", idx)

        log_file = log_dir / "ultron.log"
        rotated_1 = log_dir / "ultron.log.1"
        assert log_file.is_file()
        assert rotated_1.is_file()
    finally:
        configure_logging(level="INFO", log_dir=None)
