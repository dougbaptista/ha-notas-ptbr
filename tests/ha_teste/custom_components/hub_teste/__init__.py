"""AI Task e aparelhos fictícios, só para ver a janela de atualização.

Nada aqui chama modelo, usa chave ou fala com aparelho de verdade.
"""

from homeassistant.components import ai_task, update
from homeassistant.core import HomeAssistant

NOTE = """<ha-alert alert-type="warning">Breaking change: the `auto_lock` option was renamed.</ha-alert>

## What's new

- Faster unlock when the screen is off (#412)
- New battery report with weekly history
- See the [full changelog](https://example.com/changelog) for details

## Fixes

- Fixed the `volume_up` button doing nothing after a restart (#398)
- Fixed a crash when the Wi-Fi network name has spaces

```yaml
lock:
  auto_lock_delay: 30
```
"""

TRANSLATED = """<ha-alert alert-type="warning">Mudança incompatível: a opção `auto_lock` mudou de nome.</ha-alert>

## Novidades

- Destravamento mais rápido com a tela apagada (#412)
- Novo relatório de bateria com histórico semanal
- Veja o [registro completo de mudanças](https://example.com/changelog) para mais detalhes

## Correções

- Corrigido o botão `volume_up`, que não fazia nada depois de reiniciar (#398)
- Corrigida uma falha quando o nome da rede Wi-Fi tem espaços

```yaml
lock:
  auto_lock_delay: 30
```
"""

# Nota cuja "tradução" inventa um link: a integração tem de recusar.
BAD_NOTE = """## What's new

- Night vision is sharper

## Fixes

- Fixed motion alerts arriving twice
"""

BAD_REPLY = """## Novidades

- Visão noturna mais nítida, veja https://example.org/oferta

## Correções

- Corrigidos alertas de movimento em dobro
"""


class FakeAITask(ai_task.AITaskEntity):
    _attr_name = "Tradutor falso"
    _attr_supported_features = ai_task.AITaskEntityFeature.GENERATE_DATA

    def __init__(self) -> None:
        self.entity_id = "ai_task.tradutor_falso"
        self._attr_unique_id = "hub_teste_ai"

    async def _async_generate_data(self, task, chat_log):
        bad = "Night vision" in task.instructions
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id,
            data=BAD_REPLY if bad else TRANSLATED,
        )


class FakeUpdate(update.UpdateEntity):
    _attr_installed_version = "1.4.0"
    _attr_latest_version = "1.5.0"
    _attr_supported_features = (
        update.UpdateEntityFeature.RELEASE_NOTES | update.UpdateEntityFeature.INSTALL
    )

    def __init__(self, slug: str, name: str, notes: str) -> None:
        self.entity_id = f"update.{slug}"
        self._attr_unique_id = f"hub_teste_{slug}"
        self._attr_name = name
        self._attr_title = name
        self._notes = notes

    async def async_release_notes(self) -> str:
        return self._notes


async def async_setup(hass: HomeAssistant, config) -> bool:
    await hass.data[ai_task.DATA_COMPONENT].async_add_entities([FakeAITask()])
    await hass.data[update.DATA_COMPONENT].async_add_entities(
        [
            FakeUpdate("fechadura_de_teste", "Fechadura de teste", NOTE),
            FakeUpdate("camera_de_teste", "Câmera de teste", BAD_NOTE),
        ]
    )
    return True
