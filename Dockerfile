# syntax=docker/dockerfile:1

# The dashboard (Go + embedded Svelte) and the Python pipeline it runs on every
# recording (efb-match process), in one image.
#
# Layout: /srv/efb is the working directory of both; data/ (report and app
# databases, media, caches) is a volume there. Recordings live in /recordings:
# raw/ holds them as <id>.mp4 and entrada/ is the inbox (same volume, they are moved).

FROM docker.io/library/node:26-alpine AS web
WORKDIR /src/web
RUN npm install -g pnpm@12.26.0
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm check && pnpm build

FROM docker.io/library/golang:1.27.3-alpine3.24 AS dash
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY cmd/ ./cmd/
COPY internal/ ./internal/
COPY web/embed.go ./web/
COPY --from=web /src/web/dist/ ./web/dist/
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/efb-dash ./cmd/efb-dash

FROM docker.io/library/python:3.14-slim-trixie AS pipeline
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/srv/efb/.venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ ./src/
# RapidOCR downloads its models on first use, into its own package directory:
# fetch them now, the container cannot write there.
RUN uv sync --frozen --no-dev --no-editable \
    && /srv/efb/.venv/bin/python -c "from rapidocr import RapidOCR; RapidOCR()"

FROM docker.io/library/python:3.14-slim-trixie
ARG APP_VERSION=dev
LABEL org.opencontainers.image.version=$APP_VERSION
LABEL org.opencontainers.image.source=https://github.com/lucas-varjao/efootball-tracking

# ffmpeg decodes the AV1 recordings (libdav1d).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -o 1000 -g 1000 /srv/efb/data /recordings/raw /recordings/entrada

WORKDIR /srv/efb
COPY --from=pipeline /srv/efb/.venv /srv/efb/.venv
COPY --from=dash /out/efb-dash /usr/local/bin/efb-dash
COPY recordings.toml ./

ENV TZ=America/Sao_Paulo \
    PATH=/srv/efb/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

USER 1000:1000
EXPOSE 8080

ENTRYPOINT ["efb-dash"]
CMD ["-addr", ":8080", "-pipeline", "efb-match", "-raw", "/recordings/raw", "-inbox", "/recordings/entrada"]
