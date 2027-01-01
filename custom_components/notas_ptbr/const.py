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
PROMPT_VERSION: Final = 2

WS_COMMAND: Final = "update/release_notes"

# Espera máxima do diálogo; a tradução continua em segundo plano.
DIALOG_TIMEOUT: Final = 20
# Teto de uma chamada ao AI Task.
AI_TIMEOUT: Final = 180
FAILURE_COOLDOWN: Final = 600

BLOCK_CHARS: Final = 6000
MAX_NOTE_CHARS: Final = 30000

# Conta notas e blocos.
CACHE_MAX_ITEMS: Final = 600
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

# Alcance: de onde vêm as notas.
CONF_SCOPE: Final = "alcance"
SCOPE_DELIVERED: Final = "entregues"
SCOPE_OFFICIAL: Final = "oficiais"
SCOPE_ALL: Final = "todas"
SCOPES: Final = (SCOPE_DELIVERED, SCOPE_OFFICIAL, SCOPE_ALL)
DEFAULT_SCOPE: Final = SCOPE_DELIVERED

# Busca no GitHub.
REQUEST_TIMEOUT: Final = 10
# Espera total do diálogo pela busca, antes da tradução.
FETCH_TIMEOUT: Final = 15
FETCH_TTL: Final = 24 * 3600
# Menor que o intervalo da tradução antecipada, para ela poder tentar de novo.
FETCH_FAILURE_TTL: Final = 1800
RELEASES_PER_PAGE: Final = 30
# Quem pula mais do que isto é avisado de que o restante está no link.
MAX_RELEASE_PAGES: Final = 3
MAX_JSON_BYTES: Final = 2 * 1024 * 1024
MAX_BLOG_BYTES: Final = 1024 * 1024
MAX_BODY_CHARS: Final = 200_000
MAX_SOURCE_CACHE: Final = 50
# Folga para o aviso original e o resumo caberem em MAX_NOTE_CHARS.
MAX_SOURCE_CHARS: Final = MAX_NOTE_CHARS - 2000
NOTICE_CONTINUES: Final = "O restante destas notas continua no link da atualização."
