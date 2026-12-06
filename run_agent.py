import os
import platform
import sys
from pathlib import Path

from ultron.config import load
from ultron.daemon import build_registry
from ultron.llm import LLMClient
from ultron.agent import Agent
from ultron.tools.write import write_file
from ultron.tools.git import GitTool


def main() -> int:
    goal = ' '.join(sys.argv[1:]).strip()
    if not goal:
        print('Uso: python run_agent.py "obiettivo"')
        print('Esempio: python run_agent.py "Crea un file README"')
        return 1

    settings = load()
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

    base_url = os.environ.get('ULTRON_LLM_BASE_URL', 'http://127.0.0.1:1234/v1')
    model = os.environ.get('ULTRON_LLM_MODEL', 'local-model')
    llm = LLMClient(base_url=base_url, model=model)

    if not llm.is_available():
        print(f'Il server del modello non risponde su {base_url}.')
        print('Apri LM Studio, carica il modello e avvia il server locale (Developer -> Start Server, porta 1234).')
        return 2

    agent = Agent(llm, registry, max_steps=12, verbose=True)
    result = agent.run(f'{context}\n\n{goal}')
    print('\n--- Risultato finale ---')
    print(result)
    return 0


if __name__ == '__main__':
    sys.exit(main())
