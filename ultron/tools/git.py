"""Tool Git con allowlist di sottocomandi e senza eccezioni grezze."""
from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any

ALLOWED_SUBCOMMANDS = frozenset({'status', 'diff', 'log', 'add', 'commit', 'push', 'pull', 'branch', 'rev-parse', 'show', 'ls-files', 'checkout'})
FORBIDDEN_TOKENS = frozenset({'reset', 'clean', 'rebase', '--force', '-f', '--hard', 'filter-branch'})


class GitTool:
    def __init__(
        self,
        repo_dir: str | Path,
        timeout: int = 60,
        allowed_subcommands: frozenset[str] | None = None,
    ):
        self.repo_dir = Path(repo_dir)
        self.timeout = timeout
        self.allowed_subcommands = (
            ALLOWED_SUBCOMMANDS if allowed_subcommands is None else allowed_subcommands
        )

    def run(self, args: list[str], confirmed: bool = False) -> dict[str, Any]:
        if not isinstance(args, list) or not args or not all(isinstance(a, str) for a in args):
            return {
                'ok': False,
                'error': 'servono gli argomenti di git, es. ["status"]',
                'stdout': '',
                'stderr': '',
                'returncode': -1,
            }

        sub = args[0]
        if sub not in self.allowed_subcommands:
            return {
                'ok': False,
                'error': f'sottocomando git non consentito: {sub}',
                'stdout': '',
                'stderr': '',
                'returncode': -1,
            }

        for tok in args:
            if tok in FORBIDDEN_TOKENS:
                return {
                    'ok': False,
                    'error': f'opzione git non consentita: {tok}',
                    'stdout': '',
                    'stderr': '',
                    'returncode': -1,
                }

        if sub == 'push' and confirmed is not True:
            return {
                'ok': False,
                'error': 'git push richiede conferma esplicita (confirmed=True)',
                'stdout': '',
                'stderr': '',
                'returncode': -1,
            }

        try:
            p = subprocess.run(
                ['git', *args],
                cwd=str(self.repo_dir),
                capture_output=True,
                text=True,
                timeout=self.timeout,
                shell=False,
            )
            ok = p.returncode == 0
            payload: dict[str, Any] = {
                'ok': ok,
                'stdout': p.stdout[-4000:],
                'stderr': p.stderr[-4000:],
                'returncode': p.returncode,
            }
            if not ok:
                payload['error'] = p.stderr[-4000:].strip() or f'git terminato con codice {p.returncode}'
            return payload
        except FileNotFoundError:
            return {
                'ok': False,
                'error': 'git non è installato o non è nel PATH',
                'stdout': '',
                'stderr': 'git non è installato o non è nel PATH',
                'returncode': -1,
            }
        except subprocess.TimeoutExpired:
            return {
                'ok': False,
                'error': 'comando git troppo lento, interrotto',
                'stdout': '',
                'stderr': 'comando git troppo lento, interrotto',
                'returncode': -1,
            }
        except OSError as exc:
            return {
                'ok': False,
                'error': str(exc),
                'stdout': '',
                'stderr': str(exc),
                'returncode': -1,
            }
