import argparse
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

from ultron.agent import Agent
from ultron.config import Settings, load
from ultron.daemon import build_registry
from ultron.llm import LLMClient
from ultron.logging_config import configure_logging
from ultron.tools.git import GitTool
from ultron.tools.write import append_file, write_file


def build_agent_registry(settings: Settings):
    registry = build_registry(settings)

    def _register_if_missing(name, function, description):
        try:
            registry.get(name)
        except KeyError:
            registry.register(name, function, description=description)

    _register_if_missing(
        'write_file',
        lambda path, content, overwrite=False: write_file(
            path=path,
            content=content,
            root=str(settings.workspace),
            overwrite=overwrite,
        ),
        'Scrive un file nell’area di lavoro.',
    )
    _register_if_missing(
        'append_file',
        lambda path, content: append_file(
            path=path,
            content=content,
            root=str(settings.workspace),
        ),
        'Aggiunge testo in fondo a un file nell’area di lavoro.',
    )
    _register_if_missing(
        'git',
        lambda args, confirmed=False: GitTool(str(settings.workspace)).run(args, confirmed=confirmed),
        'Esegue un comando Git nella directory corrente.',
    )
    return registry


def build_context(settings: Settings, registry) -> str:
    available_tools = '\n'.join(
        f"- {tool['name']}: {tool['description']}"
        for tool in registry.list_tools()
    )
    return '\n'.join(
        [
            'Contesto dell’ambiente:',
            f'Sistema operativo: {platform.system()} {platform.release()}',
            f'Directory di lavoro corrente: {os.getcwd()}',
            f'Workspace assoluta: {Path(settings.workspace).resolve()}',
            'I percorsi dei tool sono relativi alla workspace, quindi usa "." per la radice e nomi relativi come "notes.md". Non usare percorsi assoluti Linux tipo /home o /workspace. Su Windows i separatori sono backslash ma nei tool va bene lo slash.',
            f'Tool disponibili:\n{available_tools}',
        ]
    )


def has_test_files(workspace: Path) -> bool:
    if not workspace.exists():
        return False
    ignored = {'.git', '__pycache__', '.pytest_cache', '.venv', 'venv'}
    for pattern in ('test_*.py', '*_test.py'):
        for candidate in workspace.rglob(pattern):
            if candidate.is_file() and not any(part in ignored for part in candidate.parts):
                return True
    return False


def run_workspace_pytest(workspace: Path, timeout: int = 60) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            [sys.executable, '-m', 'pytest', '-q'],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            shell=False,
            timeout=timeout,
            check=False,
        )
        output = (completed.stdout or '') + ('\n' + completed.stderr if completed.stderr else '')
        return completed.returncode, output.strip()
    except subprocess.TimeoutExpired:
        return -1, f'Timeout esecuzione pytest dopo {timeout} secondi.'
    except OSError as exc:
        return -1, f'Errore avvio pytest: {exc}'


def execute_agent(
    agent: Agent,
    goal: str,
    context: str = '',
    plan_mode: bool = False,
    verify_mode: bool = False,
    workspace: Path | None = None,
    test_runner: Callable[[Path], tuple[int, str]] | None = None,
    max_verify_cycles: int = 2,
) -> dict[str, Any]:
    full_goal = f'{context}\n\n{goal}' if context else goal
    plan_text: str | None = None
    if plan_mode:
        plan_text = agent.plan(full_goal)
        print('\n--- Piano previsto ---')
        print(plan_text)
        full_goal = f'{full_goal}\n\nPiano previsto:\n{plan_text}'

    result = agent.run(full_goal)
    verification: dict[str, Any] | None = None

    if verify_mode:
        target_ws = Path(workspace) if workspace is not None else Path('.')
        if not has_test_files(target_ws):
            verification = {
                'ran': False,
                'passed': True,
                'cycles': 0,
                'summary': 'Verifica saltata: nessun file di test trovato nella workspace.',
                'output': '',
            }
        else:
            runner = test_runner or run_workspace_pytest
            code, output = runner(target_ws)
            if code == 0:
                verification = {
                    'ran': True,
                    'passed': True,
                    'cycles': 0,
                    'summary': 'Verifica pytest superata al primo controllo.',
                    'output': output,
                }
            else:
                cycles = 0
                for cycle in range(1, max_verify_cycles + 1):
                    cycles = cycle
                    fix_prompt = (
                        f'La verifica `python -m pytest -q` nella workspace è fallita '
                        f'(ciclo {cycle}/{max_verify_cycles}). Correggi i problemi e poi '
                        f'riassumi le modifiche.\n\nOutput pytest:\n{output[-3000:]}'
                    )
                    result = agent.run(fix_prompt, history=agent.last_messages)
                    code, output = runner(target_ws)
                    if code == 0:
                        verification = {
                            'ran': True,
                            'passed': True,
                            'cycles': cycle,
                            'summary': f'Verifica pytest superata dopo {cycle} ciclo/i di correzione.',
                            'output': output,
                        }
                        break
                else:
                    verification = {
                        'ran': True,
                        'passed': False,
                        'cycles': cycles,
                        'summary': f'Verifica pytest fallita dopo {cycles} cicli di correzione.',
                        'output': output,
                    }

    return {
        'result': result,
        'plan': plan_text,
        'verification': verification,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Avvia l'agente locale Ultron con un obiettivo.")
    parser.add_argument('--plan', action='store_true', help='Genera e stampa un piano numerato prima di eseguire.')
    parser.add_argument(
        '--verify',
        action='store_true',
        help='Esegue python -m pytest -q nella workspace e richiede correzioni fino a 2 cicli se fallisce.',
    )
    parser.add_argument('goal', nargs='*', help='Obiettivo da affidare all agente.')
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    goal = ' '.join(args.goal).strip()
    if not goal:
        print('Uso: python run_agent.py [--plan] [--verify] "obiettivo"')
        print('Esempio: python run_agent.py "Crea un file README"')
        return 1

    settings = load()
    configure_logging(
        settings.log_level,
        log_dir=settings.log_dir,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )
    workspace_path = Path(settings.workspace)
    workspace_path.mkdir(parents=True, exist_ok=True)
    print(f'Workspace: {workspace_path.resolve()}')
    registry = build_agent_registry(settings)
    context = build_context(settings, registry)

    llm = LLMClient.from_settings(settings)
    if not llm.is_available():
        print(f'Il server del modello non risponde su {settings.llm_base_url}.')
        print('Apri LM Studio, carica il modello e avvia il server locale (Developer -> Start Server, porta 1234).')
        return 2

    agent = Agent(llm, registry, max_steps=settings.agent_max_steps, verbose=True)
    outcome = execute_agent(
        agent,
        goal,
        context=context,
        plan_mode=args.plan,
        verify_mode=args.verify,
        workspace=workspace_path,
    )
    print('\n--- Risultato finale ---')
    print(outcome['result'])
    verification = outcome['verification']
    if verification is not None:
        print('\n--- Esito verifica ---')
        print(verification['summary'])
        if verification['output']:
            print(verification['output'])
        if not verification['passed']:
            return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
