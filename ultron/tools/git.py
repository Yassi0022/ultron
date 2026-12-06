from pathlib import Path
import subprocess

ALLOWED_SUBCOMMANDS = frozenset({'status', 'diff', 'log', 'add', 'commit', 'push', 'pull', 'branch', 'rev-parse', 'show', 'ls-files', 'checkout'})
FORBIDDEN_TOKENS = frozenset({'reset', 'clean', 'rebase', '--force', '-f', '--hard', 'filter-branch'})


class GitTool:
    def __init__(self, repo_dir: str | Path, timeout: int = 60):
        self.repo_dir = Path(repo_dir)
        self.timeout = timeout

    def run(self, args: list[str], confirmed: bool = False) -> dict:
        if not isinstance(args, list) or not args:
            raise ValueError('servono gli argomenti di git, es. ["status"]')

        sub = args[0]
        if sub not in ALLOWED_SUBCOMMANDS:
            raise PermissionError(f'sottocomando git non consentito: {sub}')

        for tok in args:
            if tok in FORBIDDEN_TOKENS:
                raise PermissionError(f'opzione git non consentita: {tok}')

        if sub == 'push' and confirmed is not True:
            raise PermissionError('git push richiede conferma esplicita (confirmed=True)')

        try:
            p = subprocess.run(
                ['git', *args],
                cwd=str(self.repo_dir),
                capture_output=True,
                text=True,
                timeout=self.timeout,
                shell=False,
            )
            return {
                'ok': p.returncode == 0,
                'stdout': p.stdout[-4000:],
                'stderr': p.stderr[-4000:],
                'returncode': p.returncode,
            }
        except FileNotFoundError:
            return {
                'ok': False,
                'stdout': '',
                'stderr': 'git non è installato o non è nel PATH',
                'returncode': -1,
            }
        except subprocess.TimeoutExpired:
            return {
                'ok': False,
                'stdout': '',
                'stderr': 'comando git troppo lento, interrotto',
                'returncode': -1,
            }
