#!/bin/sh
# Roda no servidor de teste, nesta pasta: prepara a conta (uma vez) e tira os prints.
set -e
cd "$(dirname "$0")"
docker run --rm --network host -v "$PWD":/t -w /t mcr.microsoft.com/playwright/python:v1.66.1-noble sh -c '
  pip install -q --root-user-action=ignore playwright==1.66.1
  python preparar.py
  python prints.py /t/prints'
