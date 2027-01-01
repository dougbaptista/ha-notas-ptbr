"""Home Assistant de verdade, em pasta temporária, com AI Task e aparelho falsos.

Não usa pytest-homeassistant-custom-component porque ele acompanha o core com
atraso; assim os testes rodam na imagem de qualquer versão, inclusive a beta.
"""

import asyncio
import json
import socket

import aiohttp
import pytest

from homeassistant import bootstrap, loader
from homeassistant.components import ai_task, update
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.storage import Store

from custom_components.notas_ptbr import sources

REAL_CLIENT = sources.ReleaseSource._client  # noqa: SLF001

AI_ENTITY = "ai_task.falso"
UPDATE_ENTITY = "update.aparelho_falso"
DOMAIN = "notas_ptbr"

NOTES = """## What's new

- Faster startup of the device screen (#123)
- See the [changelog](https://example.com/changelog) for details

## Fixes

- Fixed the `volume_up` button
"""

TRANSLATED = """## Novidades

- Inicialização mais rápida da tela do aparelho (#123)
- Veja o [histórico](https://example.com/changelog) para detalhes

## Correções

- Corrigido o botão `volume_up`
"""


class FakeAITask(ai_task.AITaskEntity):
    """Devolve o que o teste mandar, sem chamar ninguém."""

    _attr_name = "Falso"
    _attr_supported_features = ai_task.AITaskEntityFeature.GENERATE_DATA

    def __init__(self) -> None:
        self.entity_id = AI_ENTITY
        self.calls: list[str] = []
        self.llm_apis: list[object] = []
        self.reply: object = TRANSLATED
        self.gate: asyncio.Event | None = None

    async def _async_generate_data(self, task, chat_log):
        self.calls.append(task.instructions)
        self.llm_apis.append(task.llm_api)
        if self.gate is not None:
            await self.gate.wait()
        if isinstance(self.reply, Exception):
            raise self.reply
        reply = self.reply(note_of(task.instructions)) if callable(self.reply) else self.reply
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data=reply
        )


class FakeUpdate(update.UpdateEntity):
    _attr_name = "Aparelho falso"
    _attr_installed_version = "1.0"
    _attr_latest_version = "2.0"
    _attr_supported_features = update.UpdateEntityFeature.RELEASE_NOTES

    def __init__(self) -> None:
        self.entity_id = UPDATE_ENTITY
        self.notes: str | None = NOTES

    async def async_release_notes(self) -> str | None:
        return self.notes


def note_of(instructions: str) -> str:
    """A nota que foi para o modelo, entre as marcas."""
    body = instructions.rsplit("\n<<<NOTA ", 1)[1].split(">>>\n", 1)[1]
    return body.rsplit("\n<<<FIM ", 1)[0]


async def wait_for(condition, timeout: float = 5) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)


class FakeResponse:
    def __init__(self, data=None, status=200, headers=None, body=b"") -> None:
        self.status = status
        self.headers = headers or {}
        self.body = json.dumps(data).encode() if data is not None else body
        self.content = self

    async def iter_chunked(self, size):
        for start in range(0, len(self.body), size):
            yield self.body[start : start + size]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeWeb:
    """No lugar da sessão da busca: nenhum teste toca na internet."""

    def __init__(self) -> None:
        self.routes: dict[str, FakeResponse] = {}
        self.requests: list[tuple[str, dict]] = []

    def get(self, url, **options):
        self.requests.append((str(url), options))
        return self.routes.get(str(url), FakeResponse(status=404))


@pytest.fixture(autouse=True)
def web(monkeypatch) -> FakeWeb:
    fake = FakeWeb()
    monkeypatch.setattr(sources.ReleaseSource, "_client", lambda self: fake)
    return fake


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
async def hass(tmp_path):
    instance = HomeAssistant(str(tmp_path))
    instance.config.skip_pip = True
    loader.async_setup(instance)
    instance.test_port = _free_port()
    config = {
        "homeassistant": {},
        "http": {"server_host": ["127.0.0.1"], "server_port": instance.test_port},
        "websocket_api": {},
        "update": {},
        "ai_task": {},
    }
    assert await bootstrap.async_from_config_dict(config, instance)
    await instance.async_start()
    await instance.async_block_till_done()
    yield instance
    await instance.async_stop(force=True)


@pytest.fixture
async def ai(hass: HomeAssistant) -> FakeAITask:
    entity = FakeAITask()
    await hass.data[ai_task.DATA_COMPONENT].async_add_entities([entity])
    return entity


@pytest.fixture
async def device(hass: HomeAssistant) -> FakeUpdate:
    entity = FakeUpdate()
    await hass.data[update.DATA_COMPONENT].async_add_entities([entity])
    return entity


async def add_integration(hass: HomeAssistant):
    """Adiciona pela própria tela de configuração."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM, result
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ai_task_entity_id": AI_ENTITY}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


@pytest.fixture
def setup(hass: HomeAssistant, ai):
    """Adiciona a integração com as opções pedidas."""

    async def _setup(**options):
        entry = await add_integration(hass)
        if options:
            hass.config_entries.async_update_entry(entry, options=options)
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
        return entry

    return _setup


@pytest.fixture
def stored(hass: HomeAssistant):
    """O que está gravado em .storage."""

    async def _stored():
        return await Store(hass, 1, DOMAIN).async_load()

    return _stored


class Client:
    def __init__(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        self.ws = ws
        self.last_id = 0

    async def release_notes(self, language="pt-BR", entity_id=UPDATE_ENTITY):
        self.last_id += 1
        message = {
            "id": self.last_id,
            "type": "update/release_notes",
            "entity_id": entity_id,
        }
        if language:
            message["language"] = language
        await self.ws.send_json(message)
        async with asyncio.timeout(10):
            return await self.ws.receive_json()


@pytest.fixture
async def connect(hass: HomeAssistant):
    """Abre um websocket autenticado, como o navegador."""
    async with aiohttp.ClientSession() as session:
        # O primeiro usuário vira dono; o teste usa os seguintes.
        await hass.auth.async_create_user("dono", group_ids=["system-admin"])

        async def _connect(group="system-admin") -> Client:
            user = await hass.auth.async_create_user(group, group_ids=[group])
            refresh = await hass.auth.async_create_refresh_token(
                user, client_id="http://127.0.0.1/"
            )
            ws = await session.ws_connect(
                f"http://127.0.0.1:{hass.test_port}/api/websocket"
            )
            await ws.receive_json()
            await ws.send_json(
                {
                    "type": "auth",
                    "access_token": hass.auth.async_create_access_token(refresh),
                }
            )
            assert (await ws.receive_json())["type"] == "auth_ok"
            return Client(ws)

        yield _connect


@pytest.fixture
def ask(connect):
    """Pede as notas como o diálogo de atualização pede."""
    clients: dict[str, Client] = {}

    async def _ask(language="pt-BR", group="system-admin", **kwargs):
        if group not in clients:
            clients[group] = await connect(group)
        return await clients[group].release_notes(language, **kwargs)

    return _ask
