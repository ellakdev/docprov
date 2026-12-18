# SPDX-License-Identifier: EUPL-1.2
FROM ghcr.io/withlogicco/python:3.15 AS base

# OCR: Tesseract 5 with Greek and English models (fast; tessdata_best is fetched per models.lock);
# poppler-utils and qpdf for the synthetic-document generator and encrypted-PDF checks;
# rustc and cargo build glossAPI's native extensions (no wheel for this Python)
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ell tesseract-ocr-eng poppler-utils qpdf rustc cargo \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /usr/src/app

FROM base AS devcontainer
COPY --link --from=ghcr.io/withlogicco/devcontainers/tools/zsh /opt/tools/zsh /opt/tools/zsh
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
