"""Cria a conta fictícia e adiciona a integração. Roda uma vez."""

import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

URL = "http://127.0.0.1:8125"
CLIENT = f"{URL}/"
account = json.loads((Path(__file__).parent / "conta-teste.exemplo.json").read_text("utf-8"))


def call(path, data=None, token=None, form=False):
    headers = {}
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(URL + path, body, headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or "null")


steps = None
for _ in range(90):
    try:
        steps = call("/api/onboarding")
        break
    except urllib.error.HTTPError as err:
        if err.code == 404:  # depois de preparado, o core tira esta rota
            print("Já preparado.")
            raise SystemExit(0)
        time.sleep(2)
    except (urllib.error.URLError, OSError):
        time.sleep(2)

if steps is None:
    raise SystemExit("O Home Assistant de teste não respondeu.")
if any(s["step"] == "user" and s["done"] for s in steps):
    print("Já preparado.")
    raise SystemExit(0)

code = call(
    "/api/onboarding/users",
    {
        "client_id": CLIENT,
        "name": account["nome"],
        "username": account["usuario"],
        "password": account["senha"],
        "language": "pt-BR",
    },
)["auth_code"]
token = call(
    "/auth/token",
    {"client_id": CLIENT, "grant_type": "authorization_code", "code": code},
    form=True,
)["access_token"]
call("/api/onboarding/core_config", {}, token)
call("/api/onboarding/analytics", {}, token)
call("/api/onboarding/integration", {"client_id": CLIENT, "redirect_uri": CLIENT}, token)

flow = call("/api/config/config_entries/flow", {"handler": "notas_ptbr"}, token)
result = call(
    f"/api/config/config_entries/flow/{flow['flow_id']}",
    {"ai_task_entity_id": "ai_task.tradutor_falso"},
    token,
)
print("Integração:", result["type"])
