import argparse
import os
import platform
import sys
from pathlib import Path
from typing import Sequence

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


def execute_agent(
    agent: Agent,
    goal: str,
    context: str = '',
    plan_mode: bool = False,
) -> tuple[str, str | None]:
    full_goal = f'{context}\n\n{goal}' if context else goal
    plan_text: str | None = None
    if plan_mode:
        plan_text = agent.plan(full_goal)
        print('\n--- Piano previsto ---')
        print(plan_text)
        full_goal = f'{full_goal}\n\nPiano previsto:\n{plan_text}'
    result = agent.run(full_goal)
    return result, plan_text


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Avvia l'agente locale Ultron con un obiettivo.")
    parser.add_argument('--plan', action='store_true', help='Genera e stampa un piano numerato prima di eseguire.')
    parser.add_argument('goal', nargs='*', help='Obiettivo da affidare all agente.')
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    goal = ' '.join(args.goal).strip()
    if not goal:
        print('Uso: python run_agent.py [--plan] "obiettivo"')
        print('Esempio: python run_agent.py "Crea un file README"')
        return 1

    settings = load()
    configure_logging(
        settings.log_level,
        log_dir=settings.log_dir,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )
    Path(settings.workspace).mkdir(parents=True, exist_ok=True)
    print(f'Workspace: {Path(settings.workspace).resolve()}')
    registry = build_agent_registry(settings)
    context = build_context(settings, registry)

    llm = LLMClient.from_settings(settings)
    if not llm.is_available():
        print(f'Il server del modello non risponde su {settings.llm_base_url}.')
        print('Apri LM Studio, carica il modello e avvia il server locale (Developer -> Start Server, porta 1234).')
        return 2

    agent = Agent(llm, registry, max_steps=settings.agent_max_steps, verbose=True)
    result, _plan = execute_agent(agent, goal, context=context, plan_mode=args.plan)
    print('\n--- Risultato finale ---')
    print(result)
    return 0


if __name__ == '__main__':
    sys.exit(main())
