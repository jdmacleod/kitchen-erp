# The checkout, for its commit only. Compose supplies it as a named context, which
# replaces this empty stage; without one (`docker build backend`) it stays empty.
FROM scratch AS repo

# Its own stage, so no branch name or other git file reaches the final image.
FROM python:3.12-slim AS identity
WORKDIR /git
# The brackets make it a pattern, and a pattern may match nothing (a download
# without .git). The root .dockerignore lets through only HEAD and the refs.
COPY --from=repo .gi[t] ./
COPY docker/git-commit.sh /usr/local/bin/git-commit
RUN git-commit /git > /commit

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# postgresql-client must match the server major version (16): a newer pg_dump
# emits settings the server rejects on restore. PGDG carries 16 for this Debian.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL --retry 5 --retry-all-errors --retry-delay 5 -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
        https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] \
        https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-16 tesseract-ocr tesseract-ocr-eng \
    && apt-get purge -y --auto-remove curl gnupg \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /srv/backend
COPY pyproject.toml uv.lock README.md ./
# Dev dependencies are installed too: the test suite runs inside this image.
RUN uv sync --frozen --no-install-project

COPY . .
RUN uv sync --frozen

# Build identity, last on purpose. These change on every commit, so anything
# below them rebuilds each time; everything above — apt, the pgdg repo, tesseract
# and both `uv sync` layers — stays cached. The files are what the image found
# out itself, and app/core/build_identity.py uses that commit only when the
# arguments are missing (a bare `docker compose up --build`). With neither, the
# defaults say "unknown" rather than guessing.
COPY --from=identity /commit /etc/kerp-build/commit
RUN date -u +%Y-%m-%dT%H:%M:%SZ > /etc/kerp-build/built-at
ARG BUILD_COMMIT=unknown
ARG BUILD_VERSION=dev
ENV BUILD_COMMIT=${BUILD_COMMIT} \
    BUILD_VERSION=${BUILD_VERSION}

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
