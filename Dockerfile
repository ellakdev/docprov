# SPDX-License-Identifier: EUPL-1.2
# Targets: base and devcontainer (development), release-build and release (the pipeline image).
# Every base image is pinned by digest; refresh them together. The image cannot know its own digest:
# pass it at run time with -e AI4E_IMAGE_DIGEST=... (tools/verify_host.sh does).

FROM ghcr.io/withlogicco/python:3.15@sha256:d9a412730dc678e3d7bdbd6a0d5bc5e224abad035ccc376fe2c9e03391091c4a AS base

# OCR: Tesseract 5 with Greek and English models (fast; tessdata_best is fetched per models.lock);
# poppler-utils and qpdf for the synthetic-document generator and encrypted-PDF checks;
# rustc and cargo build glossAPI's native extensions (no wheel for this Python)
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ell tesseract-ocr-eng poppler-utils qpdf rustc cargo \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /usr/src/app

# The development image repeats the base layers so that every FROM line carries a digest.
FROM ghcr.io/withlogicco/python:3.15@sha256:d9a412730dc678e3d7bdbd6a0d5bc5e224abad035ccc376fe2c9e03391091c4a AS devcontainer
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ell tesseract-ocr-eng poppler-utils qpdf rustc cargo \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /usr/src/app
COPY --link --from=ghcr.io/withlogicco/devcontainers/tools/zsh@sha256:1f94c3d64543c8f342117b0befe922fe19f851910f8921f085c3a01c91715dfe /opt/tools/zsh /opt/tools/zsh
RUN cd /opt/tools/zsh && ./setup.sh

# SBOM generator (syft) and Dockerfile linter (hadolint), pinned by version and SHA-256
ARG SYFT_VERSION=1.58.0
ARG SYFT_SHA256=8bf6b1b9f1cd0b9eaca595f8f4b45f5d2815850a5b0f78d31fac0023772d24e8
ARG HADOLINT_VERSION=2.16.1
ARG HADOLINT_SHA256=a61d39d96e6567f80066a978f37374116392ebae7024f1e09130eb1c96402244
RUN curl -fsSL -o /tmp/syft.tgz \
        "https://github.com/anchore/syft/releases/download/v${SYFT_VERSION}/syft_${SYFT_VERSION}_linux_amd64.tar.gz" \
    && echo "${SYFT_SHA256}  /tmp/syft.tgz" | sha256sum -c - \
    && tar -xzf /tmp/syft.tgz -C /usr/local/bin syft \
    && curl -fsSL -o /usr/local/bin/hadolint \
        "https://github.com/hadolint/hadolint/releases/download/v${HADOLINT_VERSION}/hadolint-linux-x86_64" \
    && echo "${HADOLINT_SHA256}  /usr/local/bin/hadolint" | sha256sum -c - \
    && chmod 0755 /usr/local/bin/hadolint \
    && rm /tmp/syft.tgz

# --- Release: build stage (compilers, locked dependencies, verified model files) ---
FROM ghcr.io/withlogicco/python:3.15@sha256:d9a412730dc678e3d7bdbd6a0d5bc5e224abad035ccc376fe2c9e03391091c4a AS release-build
# The base image brings uv, gcc/g++ (sdist-only packages such as tree-sitter on 3.15) and git (glossAPI's
# pinned source); rustc/cargo build glossAPI's native extensions
RUN apt-get update \
    && apt-get install -y --no-install-recommends rustc cargo \
    && rm -rf /var/lib/apt/lists/*
# The base image defaults uv to /opt/uv/venv and to skipping the project; build into /opt/venv, project included
ENV UV_PROJECT_ENVIRONMENT=/opt/venv VIRTUAL_ENV=/opt/venv UV_NO_INSTALL_PROJECT=false \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    SOURCE_DATE_EPOCH=0
WORKDIR /build
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable
COPY models.lock ./
COPY tools/fetch_models.py ./tools/
RUN /opt/venv/bin/python tools/fetch_models.py --lock models.lock --dest /opt/models

# --- Release: runtime stage (same base as the build, non-root, no network needed) ---
FROM ghcr.io/withlogicco/python:3.15@sha256:d9a412730dc678e3d7bdbd6a0d5bc5e224abad035ccc376fe2c9e03391091c4a AS release
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin ai4e
COPY --link --from=release-build /opt/venv /opt/venv
COPY --link --from=release-build /opt/models /opt/models
WORKDIR /app
COPY --link config ./config
COPY --link schemas ./schemas
COPY --link models.lock Makefile ./
COPY --link fixtures/reference ./fixtures/reference
COPY --link tools/run_cases.py ./tools/
ENV PATH=/opt/venv/bin:$PATH \
    VIRTUAL_ENV=/opt/venv \
    AI4E_HOME=/app \
    AI4E_MODELS=/opt/models \
    AI4E_FORBID_NETWORK=1 \
    HF_HUB_OFFLINE=1 \
    PYTHONDONTWRITEBYTECODE=1
USER 10001
ENTRYPOINT ["ai4evidence"]
