# Comandi disponibili per sviluppare e gestire Ultron.
.DEFAULT_GOAL := help

.PHONY: help test run token docker-build docker-up docker-down

# Mostra i comandi disponibili.
help:
	@printf '%s\n' 'Comandi disponibili:' '  make help         Mostra questo aiuto' '  make test         Esegue i test' '  make run          Avvia Ultron' '  make token        Genera un token' '  make docker-build Costruisce l’immagine Docker' '  make docker-up    Avvia i container' '  make docker-down  Ferma i container'

# Esegue la suite di test.
test:
	python -m unittest discover tests

# Avvia Ultron.
run:
	python run.py

# Genera un token sicuro.
token:
	python -c "import secrets; print(secrets.token_urlsafe(32))"

# Costruisce l’immagine Docker.
docker-build:
	docker compose build

# Avvia i container in background.
docker-up:
	docker compose up -d

# Ferma e rimuove i container.
docker-down:
	docker compose down
