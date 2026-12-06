# Immagine Python minimale con la sola libreria standard.
FROM python:3.12-slim

# Crea un utente non root con UID 1000.
RUN adduser --disabled-password --gecos "" --uid 1000 ultron

WORKDIR /app
COPY . /app

ENV ULTRON_HOST=0.0.0.0
ENV PYTHONUNBUFFERED=1

EXPOSE 8765
USER ultron

# Verifica la disponibilità dell'endpoint di salute.
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=3)" || exit 1

CMD ["python", "run.py"]
