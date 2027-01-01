#!/bin/sh
# Roda os testes dentro da imagem oficial do Home Assistant, contra a versão
# escolhida do core. Precisa de Docker.
# Uso: sh scripts/testar.sh [versão]   (ex.: 2026.12.4, 2027.1.0b0, beta)
set -e
VERSAO="${1:-2026.12.4}"
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD":/src:ro --entrypoint sh \
  "ghcr.io/home-assistant/home-assistant:$VERSAO" -c '
  set -e
  cp -r /src /tmp/projeto
  cd /tmp/projeto
  pip install -q --root-user-action=ignore -r requirements_test.txt
  python -c "from homeassistant.const import __version__; print(\"Home Assistant\", __version__)"
  # O core precisa ser importado antes de qualquer plugin que traga o httpx.
  python -c "import sys, homeassistant, pytest; sys.exit(pytest.main([\"-q\", \"-p\", \"no:cacheprovider\"]))"
'
