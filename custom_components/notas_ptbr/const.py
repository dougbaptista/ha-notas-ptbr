"""Constantes da integração Notas em Português."""

from typing import Final

DOMAIN: Final = "notas_ptbr"

CONF_AI_TASK: Final = "ai_task_entity_id"
CONF_PRETRANSLATE: Final = "traduzir_antes"
CONF_DAILY_LIMIT: Final = "limite_diario"
CONF_SHOW_ORIGINAL: Final = "mostrar_original"

DEFAULT_PRETRANSLATE: Final = False
DEFAULT_DAILY_LIMIT: Final = 30
DEFAULT_SHOW_ORIGINAL: Final = True

LANGUAGE: Final = "pt-BR"

# Mudou a instrução ou a validação: suba o número para traduzir de novo.
PROMPT_VERSION: Final = 1

WS_COMMAND: Final = "update/release_notes"

# Espera máxima do diálogo; a tradução continua em segundo plano.
DIALOG_TIMEOUT: Final = 20
# Teto de uma chamada ao AI Task.
AI_TIMEOUT: Final = 180
FAILURE_COOLDOWN: Final = 600

BLOCK_CHARS: Final = 6000
MAX_NOTE_CHARS: Final = 30000

CACHE_MAX_ITEMS: Final = 200
CACHE_MAX_BYTES: Final = 2 * 1024 * 1024

STORAGE_VERSION: Final = 1
STORAGE_KEY: Final = DOMAIN

ISSUE_INCOMPATIBLE: Final = "incompativel"
ISSUE_NO_AI_TASK: Final = "ai_task_ausente"

SERVICE_CLEAR_CACHE: Final = "limpar_traducoes"

SIGNAL_STATS: Final = f"{DOMAIN}_estatisticas"

HEADER_TRANSLATED: Final = "_Traduzido automaticamente, pode conter erros._"
NOTICE_PENDING: Final = "_Tradução em andamento, reabra em instantes._"
NOTICE_FAILED: Final = "_Não foi possível traduzir._"
NOTICE_LIMIT: Final = "_Não foi possível traduzir: limite diário atingido._"
NOTICE_TOO_LONG: Final = "_Não foi possível traduzir: nota grande demais._"
ORIGINAL_SUMMARY: Final = "Ver original em inglês"
