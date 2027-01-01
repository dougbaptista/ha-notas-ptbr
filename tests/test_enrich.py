"""Notas buscadas na janela de atualização, pelo websocket de verdade."""

from datetime import timedelta
import logging

import pytest

from homeassistant.components import update
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import EntityPlatform

from custom_components.notas_ptbr import const
from custom_components.notas_ptbr.enrich import Enricher

from .conftest import FakeResponse, FakeUpdate, wait_for

FEATURE = update.UpdateEntityFeature.RELEASE_NOTES
LINK_ENTITY = "update.so_link"
CORE_ENTITY = "update.core_falso"
OS_ENTITY = "update.os_falso"
URL = "https://github.com/dono/projeto/releases/tag/v2.0"
API = "https://api.github.com/repos"


class LinkUpdate(update.UpdateEntity):
    """Só tem o link, como muitas integrações."""

    _attr_installed_version = "2.0"
    _attr_latest_version = "2.0"
    _attr_release_summary = "Short summary"
    _attr_should_poll = False

    def __init__(self, url: str | None = URL, entity_id: str = LINK_ENTITY) -> None:
        self.entity_id = entity_id
        self._attr_release_url = url
        self._attr_installed_version = "1.0"

    @property
    def supported_features(self):
        # Propriedade simples, como em várias integrações.
        return update.UpdateEntityFeature.INSTALL


class HassioCore(update.UpdateEntity):
    _attr_installed_version = "2029.12.0"
    _attr_latest_version = "2030.1.1"
    _attr_unique_id = "home_assistant_core_version_latest"
    _attr_release_url = "https://www.home-assistant.io/latest-release-notes/"

    def __init__(self) -> None:
        self.entity_id = CORE_ENTITY


class HassioOS(update.UpdateEntity):
    _attr_installed_version = "17.0"
    _attr_latest_version = "17.1"
    _attr_unique_id = "home_assistant_os_version_latest"
    _attr_supported_features = FEATURE

    def __init__(self) -> None:
        self.entity_id = OS_ENTITY

    async def async_release_notes(self) -> str:
        return "<ha-alert alert-type='info'>Reboot required.</ha-alert>"


async def _add(hass: HomeAssistant, entity):
    await hass.data[update.DATA_COMPONENT].async_add_entities([entity])
    await hass.async_block_till_done()
    return entity


async def _add_hassio(hass: HomeAssistant, *entities):
    component = hass.data[update.DATA_COMPONENT]
    platform = EntityPlatform(
        hass=hass,
        logger=logging.getLogger(__name__),
        domain="update",
        platform_name="hassio",
        platform=None,
        scan_interval=timedelta(seconds=60),
        entity_namespace=None,
    )
    platform.async_prepare()
    component._platforms["hassio"] = platform  # noqa: SLF001
    await platform.async_add_entities(entities)
    await hass.async_block_till_done()


def _features(hass: HomeAssistant, entity_id: str) -> int:
    return hass.states.get(entity_id).attributes["supported_features"]


def _releases(web) -> None:
    web.routes[f"{API}/dono/projeto/releases/tags/v2.0"] = FakeResponse(
        {"body": "- A new thing"}
    )
    web.routes[f"{API}/dono/projeto/releases?per_page=30"] = FakeResponse(
        [{"tag_name": "v2.0", "body": "- A new thing"}]
    )
    web.routes[f"{API}/home-assistant/core/releases/tags/2030.1.1"] = FakeResponse(
        {"body": "- Core fix"}
    )
    web.routes[f"{API}/home-assistant/operating-system/releases/tags/17.1"] = (
        FakeResponse({"body": "- Kernel update"})
    )


def _same(note: str) -> str:
    return note


@pytest.mark.parametrize("options", [{}, {"alcance": "entregues"}])
async def test_default_changes_and_requests_nothing(
    hass, setup, ask, ai, web, options
) -> None:
    entity = await _add(hass, LinkUpdate())
    await _add_hassio(hass, HassioCore(), HassioOS())
    await setup(traduzir_antes=True, **options)
    assert type(entity) is LinkUpdate
    assert not _features(hass, LINK_ENTITY) & FEATURE
    assert not _features(hass, CORE_ENTITY) & FEATURE
    assert (await ask(entity_id=LINK_ENTITY))["error"]["code"] == "not_supported"
    assert web.requests == []


async def test_official_only(hass, setup, ask, ai, web) -> None:
    _releases(web)
    ai.reply = lambda note: note.replace("fix", "ajuste")
    link = await _add(hass, LinkUpdate())
    await _add_hassio(hass, HassioCore(), HassioOS())
    await setup(alcance="oficiais")
    assert type(link) is LinkUpdate
    assert _features(hass, CORE_ENTITY) & FEATURE

    text = (await ask(entity_id=CORE_ENTITY))["result"]["release_notes"]
    assert text.startswith(const.HEADER_TRANSLATED)
    assert "Core ajuste" in text

    text = (await ask(entity_id=OS_ENTITY))["result"]["release_notes"]
    assert "Reboot required." in text
    assert "Kernel update" in text
    assert all("/repos/home-assistant/" in url for url, _ in web.requests)


async def test_all_includes_github_links(hass, setup, ask, ai, web) -> None:
    _releases(web)
    ai.reply = _same
    await setup(alcance="todas")
    # Entidade que chega depois também recebe.
    await _add(hass, LinkUpdate())
    assert _features(hass, LINK_ENTITY) & FEATURE
    text = (await ask(entity_id=LINK_ENTITY))["result"]["release_notes"]
    assert "Short summary" in text
    assert "A new thing" in text
    assert URL not in [url for url, _ in web.requests]


async def test_other_language_requests_nothing(hass, setup, ask, ai, web) -> None:
    _releases(web)
    await _add(hass, LinkUpdate())
    await setup(alcance="todas")
    response = await ask("en", entity_id=LINK_ENTITY)
    assert response["result"]["release_notes"] == "Short summary"
    assert web.requests == []


@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.1.10/a/b/releases/tag/1",
        "https://127.0.0.1/a/b/releases/tag/1",
        "https://evil.example/a/b/releases/tag/1",
    ],
)
async def test_unsafe_link_is_ignored(hass, setup, ask, ai, web, url) -> None:
    await setup(alcance="todas")
    entity = await _add(hass, LinkUpdate(url))
    assert type(entity) is LinkUpdate
    assert (await ask(entity_id=LINK_ENTITY))["error"]["code"] == "not_supported"
    assert web.requests == []


async def test_link_that_changes(hass, setup, web) -> None:
    await setup(alcance="todas")
    entity = await _add(hass, LinkUpdate("https://example.com/notas"))
    assert type(entity) is LinkUpdate
    entity._attr_release_url = URL
    entity.async_write_ha_state()
    await hass.async_block_till_done()
    assert _features(hass, LINK_ENTITY) & FEATURE
    entity._attr_release_url = "https://example.com/notas"
    entity.async_write_ha_state()
    await hass.async_block_till_done()
    assert type(entity) is LinkUpdate
    assert not _features(hass, LINK_ENTITY) & FEATURE


async def test_entity_with_own_notes_is_untouched(hass, setup, device) -> None:
    device._attr_release_url = URL
    device.async_write_ha_state()
    await setup(alcance="todas")
    assert type(device) is FakeUpdate


async def test_failure_returns_original(hass, setup, ask, ai, web) -> None:
    ai.reply = _same
    await _add(hass, LinkUpdate())
    await _add_hassio(hass, HassioCore(), HassioOS())
    await setup(alcance="todas")
    text = (await ask(entity_id=LINK_ENTITY))["result"]["release_notes"]
    assert "Short summary" in text
    text = (await ask(entity_id=OS_ENTITY))["result"]["release_notes"]
    assert "Reboot required." in text
    assert (await ask(entity_id=CORE_ENTITY))["success"]


@pytest.mark.parametrize("how", ["unload", "option"])
async def test_restores(hass, setup, ask, ai, web, how) -> None:
    entity = await _add(hass, LinkUpdate())
    await _add_hassio(hass, HassioCore(), HassioOS())
    entry = await setup(alcance="todas")
    assert type(entity) is not LinkUpdate
    assert isinstance(entity, LinkUpdate)
    if how == "unload":
        assert await hass.config_entries.async_unload(entry.entry_id)
    else:
        hass.config_entries.async_update_entry(entry, options={"alcance": "entregues"})
        assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert type(entity) is LinkUpdate
    assert "_notas_ptbr" not in entity.__dict__
    assert not _features(hass, LINK_ENTITY) & FEATURE
    assert not _features(hass, CORE_ENTITY) & FEATURE
    assert _features(hass, OS_ENTITY) == FEATURE
    assert (await ask(entity_id=LINK_ENTITY))["error"]["code"] == "not_supported"
    assert web.requests == []


async def test_pretranslate_fetches(hass, setup, ai, web) -> None:
    _releases(web)
    ai.reply = _same
    await _add(hass, LinkUpdate())
    entry = await setup(alcance="todas", traduzir_antes=True)
    await wait_for(lambda: entry.runtime_data.stat("translations") == 1)
    assert "A new thing" in ai.calls[0]


async def test_blocks_are_cached(hass, setup, ask, ai, device, monkeypatch) -> None:
    from custom_components.notas_ptbr import manager as manager_module

    monkeypatch.setattr(manager_module, "FAILURE_COOLDOWN", 0)
    await setup()
    parts = [f"## Part {n}\n\n" + "Some plain words here. " * 150 for n in range(3)]
    device.notes = "\n\n".join(parts)
    device.notes += " zzz"
    ai.reply = lambda note: "" if "zzz" in note else note.replace("plain", "clear")
    await ask()
    assert len(ai.calls) == 3
    ai.reply = lambda note: note.replace("plain", "clear")
    text = (await ask())["result"]["release_notes"]
    assert text.startswith(const.HEADER_TRANSLATED)
    assert len(ai.calls) == 4


async def test_plain_int_features(hass) -> None:
    """Algumas integrações devolvem int em vez do IntFlag."""

    class Entity:
        platform = None
        release_url = URL
        supported_features = 1

    enricher = Enricher(hass, const.SCOPE_ALL)
    assert enricher._target(Entity()).repo == "projeto"  # noqa: SLF001
    Entity.supported_features = int(FEATURE)
    assert enricher._target(Entity()) is None  # noqa: SLF001


async def test_open_fence_in_summary_is_closed(hass, setup, ask, ai, web) -> None:
    _releases(web)
    ai.reply = lambda note: note.replace("thing", "coisa")
    await setup(alcance="todas")
    entity = LinkUpdate()
    entity._attr_release_summary = "```"
    await _add(hass, entity)
    text = (await ask(entity_id=LINK_ENTITY))["result"]["release_notes"]
    assert "```\n```\n\n## v2.0" in text
