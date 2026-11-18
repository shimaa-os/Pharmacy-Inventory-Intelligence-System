FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# uv is pinned so every build reads uv.lock the same way (audit D3). Bump deliberately.
RUN pip install --no-cache-dir uv==0.13.8
WORKDIR /app
# Run as an unprivileged user (audit D4). The app only needs to write inside /app and its own home.
RUN useradd --system --create-home --uid 10001 app && chown app:app /app
USER app
COPY --chown=app:app pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev
COPY --chown=app:app . .
EXPOSE 8000
# --frozen: never re-resolve or update uv.lock at container start (audit D5). uv run still syncs
# the environment to the lock if something is missing.
CMD ["uv", "run", "--frozen", "--no-dev", "python", "manage.py", "runserver", "0.0.0.0:8000"]
