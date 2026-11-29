# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.11.7 AS uv

# The CSS is the same on every platform, so this stage runs on the build host's
# architecture and fetches the matching Tailwind binary (x64 or Apple Silicon).
FROM --platform=$BUILDPLATFORM python:3.12-slim AS css
ARG BUILDARCH
ARG TAILWIND_VERSION=v4.3.5
RUN case "$BUILDARCH" in \
        amd64) asset=tailwindcss-linux-x64; sha=e47695cee3f0d90623a91f3939b08bdee610eb5ad99340adff9d4145b284d6cc ;; \
        arm64) asset=tailwindcss-linux-arm64; sha=ffcd0d21dbd7c605dc12743ff0c0b47debc963c86b399674084c1c8f2c96ecad ;; \
        *) echo "unsupported build architecture: $BUILDARCH" >&2; exit 1 ;; \
    esac \
    && python -c "import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" \
        "https://github.com/tailwindlabs/tailwindcss/releases/download/${TAILWIND_VERSION}/${asset}" \
        /usr/local/bin/tailwindcss \
    && echo "${sha}  /usr/local/bin/tailwindcss" | sha256sum -c - \
    && chmod 755 /usr/local/bin/tailwindcss
WORKDIR /src
COPY app/web ./app/web
RUN tailwindcss --input app/web/styles/input.css --output /out/app.css --minify

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY --from=uv /uv /usr/local/bin/uv

ARG INSTALL_DEV=true
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$INSTALL_DEV" = "true" ]; then \
        uv sync --frozen --no-install-project; \
    else \
        uv sync --frozen --no-install-project --no-dev; \
    fi

COPY . .
COPY --from=css /out/app.css app/web/static/app.css

RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
