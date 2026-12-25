# South Estonian MCP server. The dataset lives in the /data volume:
#   docker build -t south-estonian-mcp .
#   docker run --rm -v south-estonian-data:/data south-estonian-mcp setup
#   docker run --rm -i -v south-estonian-data:/data south-estonian-mcp
# Published by .github/workflows/docker.yml.
FROM python:3.12-slim-bookworm
LABEL org.opencontainers.image.source=https://github.com/south-estonian-nlp/south-estonian-mcp

# Optional extras, e.g. --build-arg EXTRAS=local-mt,semantic (adds PyTorch; semantic needs amd64).
ARG EXTRAS=""

# hfst-ospell gives spelling suggestions. divvun-checker runs the native
# checkers in grammar_check; it comes from the Apertium repository, which has it for amd64 only.
ADD --chmod=644 https://apertium.projectjj.com/apt/apertium-packaging.public.gpg /etc/apt/trusted.gpg.d/apertium.gpg
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && if [ "$(dpkg --print-architecture)" = amd64 ]; then \
        echo "deb https://apertium.projectjj.com/apt/nightly bookworm main" > /etc/apt/sources.list.d/apertium.list \
        && printf 'Package: *\nPin: origin apertium.projectjj.com\nPin-Priority: 1001\n' > /etc/apt/preferences.d/apertium.pref \
        && apt-get update && apt-get install -y --no-install-recommends hfst-ospell divvun-gramcheck; \
    else apt-get install -y --no-install-recommends hfst-ospell; fi \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE.md ./
COPY src ./src
# The CPU index keeps several GB of unused CUDA libraries out of the image.
# Vabamorf (estnltk --no-deps) enables convert_estonian_forms without estnltk's heavy extras.
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu ".${EXTRAS:+[$EXTRAS]}" \
    && pip install --no-cache-dir --no-deps estnltk==1.7.5 \
    && useradd --create-home mcp && mkdir /data && chown mcp /data

ENV VRO_DATA_DIR=/data HOST=0.0.0.0
USER mcp
VOLUME /data
EXPOSE 8000
ENTRYPOINT ["south-estonian-mcp"]
