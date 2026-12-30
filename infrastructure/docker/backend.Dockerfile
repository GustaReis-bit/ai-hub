FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv:/srv/backend
WORKDIR /srv

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY agents agents
COPY backend backend

# O UID deve ser o dono de ./workspace no computador.
ARG APP_UID=1000
RUN useradd --uid ${APP_UID} --no-create-home app && mkdir -p workspace && chown app workspace
USER app

EXPOSE 8000
# Um único worker: a fila de tarefas e as aprovações pendentes vivem neste processo.
CMD ["sh", "-c", "python -m alembic -c backend/alembic.ini upgrade head && exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"]
