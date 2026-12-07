import os
import platform
import sys
from pathlib import Path

from ultron.config import load
from ultron.daemon import build_registry
from ultron.llm import LLMClient
from ultron.agent import Agent
from ultron.logging_config import configure_logging
from ultron.tools.write import append_file, write_file
from ultron.tools.git import GitTool


def main() -> int:
    goal = ' '.join(sys.argv[1:]).strip()
    if not goal:
        print('Uso: python run_agent.py "obiettivo"')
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
    registry = build_registry(settings)

    def _register_if_missing(registry, name, function, description):
        try:
            registry.get(name)
        except KeyError:
            registry.register(name, function, description=description)

    _register_if_missing(
        registry,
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
        registry,
        'append_file',
        lambda path, content: append_file(
            path=path,
            content=content,
            root=str(settings.workspace),
        ),
        'Aggiunge testo in fondo a un file nell’area di lavoro.',
    )
    _register_if_missing(
        registry,
        'git',
        lambda args, confirmed=False: GitTool(str(settings.workspace)).run(args, confirmed=confirmed),
        'Esegue un comando Git nella directory corrente.',
    )

    available_tools = '\n'.join(
        f"- {tool['name']}: {tool['description']}"
        for tool in registry.list_tools()
    )
    context = '\n'.join(
        [
            'Contesto dell’ambiente:',
            f'Sistema operativo: {platform.system()} {platform.release()}',
            f'Directory di lavoro corrente: {os.getcwd()}',
            f'Workspace assoluta: {Path(settings.workspace).resolve()}',
            'I percorsi dei tool sono relativi alla workspace, quindi usa "." per la radice e nomi relativi come "notes.md". Non usare percorsi assoluti Linux tipo /home o /workspace. Su Windows i separatori sono backslash ma nei tool va bene lo slash.',
            f'Tool disponibili:\n{available_tools}',
        ]
    )

    llm = LLMClient.from_settings(settings)

    if not llm.is_available():
        print(f'Il server del modello non risponde su {settings.llm_base_url}.')
        print('Apri LM Studio, carica il modello e avvia il server locale (Developer -> Start Server, porta 1234).')
        return 2

    agent = Agent(llm, registry, max_steps=settings.agent_max_steps, verbose=True)
    result = agent.run(f'{context}\n\n{goal}')
    print('\n--- Risultato finale ---')
    print(result)
    return 0


if __name__ == '__main__':
    sys.exit(main())
