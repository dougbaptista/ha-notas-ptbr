"""Acrescenta as notas buscadas às entidades update.* que só têm o link.

Não há API do Home Assistant para isso e o frontend não é tocado: a instância
da entidade passa a ser de uma subclasse da classe original, com o recurso
RELEASE_NOTES e um async_release_notes próprio. Trocar a classe é o único jeito
que vale para qualquer integração, porque supported_features pode ser
propriedade, cached_property ou atributo. Desfazer é devolver a classe.
"""

from contextvars import ContextVar
import logging
from typing import Any

from homeassistant.components.update import DOMAIN as UPDATE_DOMAIN, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, callback

from .const import SCOPE_ALL
from .sources import (
    OFFICIAL_OWNER,
    ReleaseSource,
    Target,
    clean,
    make_target,
    parse_release_url,
)

_LOGGER = logging.getLogger(__name__)

# Só há busca quando o pedido é de alguém em português ou da tradução antecipada.
PORTUGUESE: ContextVar[bool] = ContextVar("notas_ptbr_portugues", default=False)

_CONTEXT = "_notas_ptbr"
FAILED = "_notas_ptbr_falhou"

# unique_id das entidades do Supervisor (integração hassio) e o repositório.
_OFFICIAL = {
    "home_assistant_core_version_latest": "core",
    "home_assistant_supervisor_version_latest": "supervisor",
    "home_assistant_os_version_latest": "operating-system",
}

_SUBCLASSES: dict[type, type] = {}


def _subclass(original: type) -> type:
    """A classe original com as notas buscadas. Uma por classe."""
    if found := _SUBCLASSES.get(original):
        return found

    class Enriched(original):
        _notas_ptbr_original = original

        @property
        def supported_features(self) -> Any:
            features = super().supported_features or 0
            return features | UpdateEntityFeature.RELEASE_NOTES

        async def async_release_notes(self) -> str | None:
            """Nunca levanta erro: na falha devolve o aviso ou resumo original."""
            own: str | None = None
            had = False
            try:
                features = super().supported_features or 0
                had = bool(features & UpdateEntityFeature.RELEASE_NOTES)
                own = (
                    await super().async_release_notes()
                    if had
                    else self.release_summary
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Nota original indisponível: %s", type(err).__name__)
            context = self.__dict__.get(_CONTEXT)
            if context is None or not PORTUGUESE.get():
                return own
            extra = await context.async_notes(self)
            if not extra:
                return own
            if own and not had:
                # O resumo passa pela mesma limpeza: uma cerca aberta nele
                # inverteria os blocos de código das notas.
                own = clean(own)
            return f"{own}\n\n{extra}" if own else extra

    Enriched.__name__ = Enriched.__qualname__ = original.__name__
    Enriched.__module__ = original.__module__
    _SUBCLASSES[original] = Enriched
    return Enriched


class Enricher:
    """Aplica, reaplica e desfaz nas entidades de atualização."""

    def __init__(self, hass: HomeAssistant, scope: str) -> None:
        self.hass = hass
        self.scope = scope
        self.source = ReleaseSource(hass)
        self._entities: dict[str, Any] = {}
        self._active = False

    @callback
    def async_start(self, entry: ConfigEntry) -> None:
        self._active = True

        @callback
        def is_update(data: Any) -> bool:
            return data["entity_id"].startswith(f"{UPDATE_DOMAIN}.")

        @callback
        def state_changed(event: Event) -> None:
            self._consider(event.data["entity_id"])

        entry.async_on_unload(
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, state_changed, event_filter=is_update
            )
        )
        for state in self.hass.states.async_all(UPDATE_DOMAIN):
            self._consider(state.entity_id)

    @callback
    def async_stop(self) -> None:
        """Devolve cada entidade ao que era."""
        self._active = False
        for entity in list(self._entities.values()):
            self._restore(entity)
        self._entities.clear()
        self.source.async_close()

    def _target(self, entity: Any) -> Target | None:
        """O que buscar para esta entidade, dentro do alcance escolhido."""
        platform = getattr(entity.platform, "platform_name", None)
        if platform == "hassio" and (repo := _OFFICIAL.get(entity.unique_id)):
            latest = entity.latest_version
            # Versão de desenvolvimento não tem release.
            if not isinstance(latest, str) or "dev" in latest:
                return None
            return make_target(OFFICIAL_OWNER, repo, latest)
        if self.scope != SCOPE_ALL:
            return None
        # Quem já entrega as próprias notas fica como está.
        original = getattr(entity, "_notas_ptbr_original", None)
        features = (
            super(type(entity), entity).supported_features
            if original
            else entity.supported_features
        )
        if (features or 0) & UpdateEntityFeature.RELEASE_NOTES:
            return None
        return parse_release_url(entity.release_url)

    @callback
    def _consider(self, entity_id: str) -> None:
        if not self._active:
            return
        try:
            component = self.hass.data["entity_components"][UPDATE_DOMAIN]
            entity = component.get_entity(entity_id)
            if entity is None:
                self._entities.pop(entity_id, None)
                return
            enriched = _CONTEXT in entity.__dict__
            if not entity.available:
                return
            if self._target(entity) is None:
                if enriched:
                    self._entities.pop(entity_id, None)
                    self._restore(entity)
                return
            if enriched:
                self._entities[entity_id] = entity
                return
            entity.__class__ = _subclass(type(entity))
            entity.__dict__[_CONTEXT] = self
            self._entities[entity_id] = entity
            # Fora do evento atual, para não escrever estado dentro de outro.
            self.hass.loop.call_soon(self._write, entity)
        except Exception as err:  # noqa: BLE001 - entidade estranha fica como está
            _LOGGER.debug("Entidade não alterada: %s", type(err).__name__)

    async def async_notes(self, entity: Any) -> str | None:
        """Notas buscadas para a entidade, ou None."""
        entity.__dict__[FAILED] = False
        try:
            if not self._active or (target := self._target(entity)) is None:
                return None
            installed = entity.installed_version
            notes = await self.source.async_notes(
                target, installed if isinstance(installed, str) else None
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Notas não obtidas: %s", type(err).__name__)
            notes = None
        entity.__dict__[FAILED] = notes is None
        return notes

    @callback
    def _restore(self, entity: Any) -> None:
        original = getattr(entity, "_notas_ptbr_original", None)
        if original is None:
            return
        # Se alguém trocou a classe depois de nós, ficamos na corrente sem agir.
        if type(entity) is _SUBCLASSES.get(original):
            entity.__class__ = original
        entity.__dict__.pop(_CONTEXT, None)
        entity.__dict__.pop(FAILED, None)
        self._write(entity)

    @callback
    def _write(self, entity: Any) -> None:
        if entity.hass is None or entity.platform is None:
            return
        try:
            # Entidade já removida não pode voltar ao estado.
            if self.hass.states.get(entity.entity_id) is not None:
                entity.async_write_ha_state()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Estado não atualizado: %s", type(err).__name__)
