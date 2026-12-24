# One image for the whole print shop: Printsbee (our fork), the Bambu bridge and the Telegram bot.
FROM node:24-slim AS client-builder
WORKDIR /client_v2
COPY printsbee/client_v2/package.json printsbee/client_v2/package-lock.json ./
RUN npm ci
COPY printsbee/client_v2/ ./
RUN npm run build

FROM python:3.14-slim-bookworm AS python-builder

# A multi-platform build runs this stage once per platform in parallel. Each gets
# its own uv cache: wheels are per-platform anyway, and one shared cache made the
# platforms queue on uv's cache lock until the slow emulated armv7 sync pushed the
# others past uv's 300 s lock timeout whenever uv.lock changed.
ARG TARGETARCH
ARG TARGETVARIANT

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV UV_NO_DEV=1
ENV UV_PYTHON_DOWNLOADS=0

# Install system dependencies
# No python3-dev: the base image already ships the 3.14 headers, and python3-dev
# would pull in Debian's whole python3.11 stack. patchelf is for armv7, see below.
RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ \
    libpq-dev \
    libffi-dev \
    patchelf \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install UV
RUN pip install --no-cache-dir uv

# Install dependencies
WORKDIR /home/app/printsbee
RUN --mount=type=cache,id=uv-${TARGETARCH}${TARGETVARIANT},target=/root/.cache/uv \
    --mount=type=bind,source=printsbee/uv.lock,target=uv.lock \
    --mount=type=bind,source=printsbee/pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project \
    && uv cache prune --ci

# greenlet ships no 32-bit ARM wheel, so on armv7 it is compiled from source.
# setuptools links the C++ extension with gcc, which leaves libstdc++ out of the
# .so's NEEDED list, and it then crashes at import with an undefined libstdc++
# typeinfo symbol, taking startup down during the DB migration. Add libstdc++ to
# the NEEDED list so the loader pulls it in. Only armv7 is affected; amd64 and
# arm64 use a correctly linked prebuilt wheel. Done before the app is copied in so
# the layer stays cached across source-only changes.
RUN if [ "$(uname -m)" = "armv7l" ]; then \
        patchelf --add-needed libstdc++.so.6 \
            "$(find /home/app/printsbee/.venv -name '_greenlet*.so')"; \
    fi

# Copy and install app. No --chown here: the "app" user only exists in the
# runner stage, and Podman (unlike Docker/BuildKit) refuses to resolve it. Final
# ownership is set when these files are copied into the runner stage below.
COPY printsbee/migrations /home/app/printsbee/migrations
COPY printsbee/printsbee /home/app/printsbee/printsbee
COPY printsbee/alembic.ini printsbee/README.md printsbee/uv.lock printsbee/pyproject.toml /home/app/printsbee/
RUN --mount=type=cache,id=uv-${TARGETARCH}${TARGETVARIANT},target=/root/.cache/uv \
    uv sync --locked \
    && uv cache prune --ci

FROM python:3.14-slim-bookworm AS python-runner

LABEL org.opencontainers.image.description="Keep track of your inventory of 3D-printer filament spools."
LABEL org.opencontainers.image.licenses=MIT

# Install gosu for privilege dropping
RUN apt-get update && apt-get install -y \
    gosu \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Add local user so we don't run as root
RUN useradd -u 1000 -U app \
    && mkdir -p /home/app/.local/share/printsbee \
    && chown -R app:app /home/app/.local/share/printsbee

# Copy built clients. The new Svelte client (client_v2) is served by default; the
# legacy React client (client/dist) is kept for the PRINTSBEE_LEGACY_CLIENT fallback.
RUN mkdir -p /home/app/printsbee/client/dist
COPY --chown=app:app --from=client-builder /client_v2/build /home/app/printsbee/client_v2/build

# Copy built app
COPY --chown=app:app --from=python-builder /home/app/printsbee /home/app/printsbee

COPY printsbee/entrypoint.sh /home/app/printsbee/entrypoint.sh
RUN chmod +x /home/app/printsbee/entrypoint.sh

WORKDIR /home/app/printsbee

ENV PATH="/home/app/printsbee/.venv/bin:${PATH}"

ARG GIT_COMMIT=unknown
ARG BUILD_DATE=unknown
ENV GIT_COMMIT=${GIT_COMMIT}
ENV BUILD_DATE=${BUILD_DATE}

# Write GIT_COMMIT and BUILD_DATE to a build.txt file
RUN echo "GIT_COMMIT=${GIT_COMMIT}" > build.txt \
    && echo "BUILD_DATE=${BUILD_DATE}" >> build.txt

# The bridge and the bot run on the image's own Python, outside Printsbee's virtualenv
COPY bridge/requirements.txt /app/bridge/
RUN /usr/local/bin/pip install --no-cache-dir -r /app/bridge/requirements.txt
COPY bridge/*.py /app/bridge/
COPY bot/bot.py bot/ideas.py bot/orders.py bot/plans.py bot/scout.py bot/linkinfo.py /app/bot/
COPY start.py /app/

# Run command
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/python3", "-u", "/app/start.py"]
