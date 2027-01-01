"""Busca no GitHub as notas que o Home Assistant não entrega.

Regras de segurança, todas obrigatórias:

- o endereço é sempre montado aqui, com dono, repositório e versão conferidos;
  a URL que a entidade informa nunca é acessada;
- só HTTPS para os dois domínios de HOSTS, sem seguir redirecionamento, sem
  token e sem cookie, com prazo e teto de tamanho;
- o conteúdo baixado é dado: passa por clean() e nunca é executado nem seguido;
- o log não leva URL, repositório nem texto de erro, que dizem o que a casa tem.
"""

import asyncio
from dataclasses import dataclass
import json
import logging
import re
import time
from typing import Any
from urllib.parse import quote

import aiohttp
from awesomeversion import AwesomeVersion, AwesomeVersionStrategy
from yarl import URL

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .const import (
    DOMAIN,
    FETCH_FAILURE_TTL,
    FETCH_TIMEOUT,
    FETCH_TTL,
    MAX_BLOG_BYTES,
    MAX_BODY_CHARS,
    MAX_JSON_BYTES,
    MAX_RELEASE_PAGES,
    MAX_SOURCE_CACHE,
    MAX_SOURCE_CHARS,
    NOTICE_CONTINUES,
    RELEASES_PER_PAGE,
    REQUEST_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)

API_HOST = "api.github.com"
RAW_HOST = "raw.githubusercontent.com"
HOSTS = (API_HOST, RAW_HOST)

OFFICIAL_OWNER = "home-assistant"

_OWNER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")
_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
_RELEASE_URL = re.compile(
    r"https://github\.com/([^/?#]+)/([^/?#]+)/releases/tag/([^/?#]+)"
)
_BLOG_URL = re.compile(
    r"https://www\.home-assistant\.io/blog/(\d{4})/(\d{2})/(\d{2})/(release-\d{5,6})/"
)
# Versão .0 do core: o release só aponta o blog.
_CORE_MAJOR = re.compile(r"\d{4}\.\d{1,2}\.0")

# Limpeza, sempre linha a linha para o custo não explodir com texto hostil.
_MAX_LINE = 4000
_FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
_FENCE_INFO = re.compile(r"[ \t]*([A-Za-z0-9_+-]{0,30})")
# Cerca em qualquer outro lugar (dentro de lista ou citação, ou que só aparece
# depois da limpeza): é desfeita, para o renderizador não abrir um bloco que
# esta limpeza não viu.
_LOOSE_FENCE = re.compile(r"^([ \t>*+\-\d.)]*)(?:`{3,}|~{3,})")
# Muitos espaços seguidos deixariam os padrões abaixo lentos.
_SPACES = re.compile(r"[^\S\n]{9,}")
# Quebras de linha que o navegador reconhece e o split("\n") não.
_ODD_BREAKS = re.compile("[\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")
_ADJACENT_CODE = re.compile(r"(\x00\d+\x00)(?=\x00)")
_HEADING = re.compile(r" {0,3}(#{1,6})[ \t]+(.*)")
_NOISE_HEADING = re.compile(
    r"(dependency updates?|dependencies|dependency changes|ci|dev(elopment)? updates?|"
    r"new contributors)\W*",
    re.IGNORECASE,
)
_SECURITY = re.compile(r"secur|vulnerab|CVE-|GHSA-", re.IGNORECASE)
_BUMP = re.compile(
    r"\s*[-*+] +(?:#\d+ +)?(?:bump |update dependency |(?:chore|build)\(deps)"
    r"|\s*[-*+] .*(?:\(dependency\)\s*$|@\[?(?:renovate|dependabot))",
    re.IGNORECASE,
)
_REF_DEF = re.compile(r"[ \t>]*\[(?:\\.|[^\]\\])+\]:")
_DETAILS = re.compile(r"""\{%-?\s*details\s+(?:title=)?["']([^"'%]*)["'][^%]*%\}""")
_LIQUID = re.compile(r"\{%[^%{}]*%\}|\{\{[^{}]*\}\}")
_HTML_TAG = re.compile(
    r"</?(?:a|abbr|b|blockquote|br|center|cite|code|dd|del|details|div|dl|dt|em|"
    r"figure|figcaption|font|h[1-6]|ha-[a-z-]+|hr|i|iframe|img|ins|kbd|li|mark|ol|p|"
    r"picture|pre|q|s|script|small|source|span|strike|strong|style|sub|summary|sup|"
    r"svg|table|tbody|td|th|thead|tr|tt|u|ul|video)(?![A-Za-z0-9-])[^<>]*>",
    re.IGNORECASE,
)
_AUTOLINK = re.compile(r"<(https://[^<>\s]+)>")
_OTHER_TARGET = re.compile(r"\]\((?!https://)")
_HTML_OPEN = re.compile(r"<(?=[A-Za-z!/?])")
_IMAGE = re.compile(r"!\[[^\[\]]*\](?:\([^()\s]*(?:\s+\"[^\"]*\")?\)|\[[^\[\]]*\])")
# Créditos e números de PR, nos formatos do core, do Supervisor e do GitHub.
_NOISE = (
    re.compile(r"\s*\((?:\[@[^\]]+\](?:\([^()\s]*\))?[ ,]*)+(?:- *(?:\[#\d+\](?:\([^()\s]*\))?[ ,]*)+)?\)"),
    re.compile(r"\s*\(\[[^\]\[]*(?:docs|documentation)\](?:\([^()\s]*\))?\)"),
    re.compile(r"\s*\((?:\[?#\d+\]?(?:\([^()\s]*\))?[ ,]*)+\)"),
    re.compile(r"\s*\(dependency\)"),
    re.compile(r"\s+by @[\w\[\]-]+(?: in (?:https://github\.com/\S+|#\d+))?"),
    re.compile(r"[ ,]*@\[[\w-]+(?:\[bot\])?\]\([^()\s]*\)"),
    re.compile(r"\[@[^\]\[]+\](?:\([^()\s]*\))?"),
    re.compile(r"\[#\d+\](?:\([^()\s]*\))?"),
    re.compile(r"(?:,?[ \t]+@[A-Za-z0-9][A-Za-z0-9-]*(?:\[bot\])?)+[ \t]*$"),
)
_ITEM_NUMBER = re.compile(r"^([ \t]*[-*+] +)#\d+:? +")
_LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(\s*<?([^()\s<>]*)>?(?:\s+\"[^\"]*\")?\s*\)")
_REF_LINK = re.compile(r"\[([^\[\]]*)\]\[[^\[\]]*\]")
_BRACKETS = re.compile(r"(?<![\\!])\[([^\[\]!]+)\](?![(\[:])")
_EMOJI = re.compile(r":[a-z0-9_+-]+:[ \t]*")


@dataclass(frozen=True)
class Target:
    """O que buscar: repositório e versão, já conferidos."""

    owner: str
    repo: str
    tag: str

    @property
    def page(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}/releases/tag/{self.tag}"


def make_target(owner: str, repo: str, tag: str) -> Target | None:
    """Devolve o alvo só se dono, repositório e versão forem inofensivos."""
    if not all(isinstance(value, str) for value in (owner, repo, tag)):
        return None
    if not (_OWNER.fullmatch(owner) and _REPO.fullmatch(repo) and _TAG.fullmatch(tag)):
        return None
    if repo in (".", "..") or ".." in repo or ".." in tag:
        return None
    return Target(owner, repo, tag)


def parse_release_url(url: object) -> Target | None:
    """Só o formato exato de uma página de release do GitHub."""
    if not isinstance(url, str) or len(url) > 300:
        return None
    match = _RELEASE_URL.fullmatch(url)
    return make_target(*match.groups()) if match else None


def _strip_comments(text: str) -> str:
    """Remove comentários HTML em uma passada."""
    parts = text.split("<!--")
    result = [parts[0]]
    for part in parts[1:]:
        end = part.find("-->")
        # Sem fim não é comentário: fica, e o "<" é escapado adiante.
        result.append(part[end + 3 :] if end >= 0 else f"<!--{part}")
    return "".join(result)


def _split_code(line: str) -> list[str]:
    """Separa os trechos entre crases: posições ímpares são código.

    Crase sem par é removida, para não formar trecho com outra linha e deixar
    de fora o que foi tratado como código.
    """
    line = line.replace("\\`", "'")
    runs = [(m.start(), m.end()) for m in re.finditer(r"`+", line)]
    parts: list[str] = []
    done = 0
    index = 0
    while index < len(runs):
        start, end = runs[index]
        for other in range(index + 1, len(runs)):
            if runs[other][1] - runs[other][0] == end - start:
                parts.append(line[done:start])
                parts.append(line[start : runs[other][1]])
                done = runs[other][1]
                index = other + 1
                break
        else:
            return [line.replace("`", "")]
    parts.append(line[done:])
    return parts


def _keep_https(match: re.Match[str]) -> str:
    text, url = match[1].strip(), match[2]
    if not text:
        return ""
    return f"[{text}]({url})" if url.startswith("https://") else text


def _clean_line(line: str) -> str:
    """Uma linha fora de bloco de código: sem HTML, imagem, autor ou PR."""
    line = _ITEM_NUMBER.sub(r"\1", line)
    for _ in range(3):
        # Numa tabela a célula termina no "|" mesmo dentro de crases: cada
        # pedaço é limpo sozinho.
        cleaned = "|".join(_clean_piece(piece) for piece in line.split("|")).rstrip()
        line = _LOOSE_FENCE.sub(r"\1", cleaned)
        if line == cleaned:
            return _neutralize(cleaned)
    plain = line.replace("`", "").replace("~", "")
    return _neutralize(_clean_piece(plain).replace("~", "")).rstrip()


def _neutralize(line: str) -> str:
    """Última passada, na linha inteira, inclusive no que está entre crases.

    O renderizador do navegador nem sempre pareia as crases como _split_code()
    (um endereço ou link antes muda o par), então código em linha não protege
    nada: fora de bloco cercado não sobra tag, imagem nem destino sem https.
    """
    line = _HTML_OPEN.sub("\u2039", line).replace("![", "! [")
    return _OTHER_TARGET.sub("] (", line).replace("]:", "] :")


def _clean_piece(line: str) -> str:
    """Um trecho sem "|": o que está entre crases fica, o resto é limpo."""
    parts = _split_code(line)
    # Os trechos de código saem de cena para os padrões verem a linha inteira.
    codes = parts[1::2]
    text = "".join(
        part if index % 2 == 0 else f"\x00{index // 2}\x00"
        for index, part in enumerate(parts)
    )
    text = _IMAGE.sub("", text)
    text = _HTML_TAG.sub("", text)
    for pattern in _NOISE:
        text = pattern.sub("", text)
    text = _AUTOLINK.sub(r"\1", text)
    text = _LINK.sub(_keep_https, text)
    text = _REF_LINK.sub(r"\1", text)
    text = _BRACKETS.sub(r"\1", text)
    # O que sobrou com cara de link ou de definição deixa de ser.
    text = _OTHER_TARGET.sub("] (", text).replace("]:", "] :")
    text = _HTML_OPEN.sub("&lt;", text)
    # O que foi removido não pode colar dois trechos de código nem deixar uma
    # barra escapando a crase: o renderizador formaria outros pares.
    text = _ADJACENT_CODE.sub(r"\1 ", text.replace("\\\x00", "\\ \x00"))
    for number, code in enumerate(codes):
        text = text.replace(f"\x00{number}\x00", code)
    return text


def clean(body: str) -> str:
    """Enxuga a nota baixada e tira dela tudo o que é ativo."""
    body = body[:MAX_BODY_CHARS].replace("\r\n", "\n").replace("\r", "\n")
    body = _ODD_BREAKS.sub("\n", body.replace("\x00", ""))
    body = _strip_comments(body)
    lines: list[str] = []
    fence = ""
    skip_level = 0
    details: list[str] = []

    # A cerca sai sempre na coluna 0: assim o bloco não pertence a lista nem a
    # citação e termina exatamente onde esta limpeza acha que termina.
    for raw in body.split("\n"):
        line = raw[:_MAX_LINE]
        line = _SPACES.sub(" " * 8, line) if line.strip() else ""
        match = _FENCE.match(line)
        if fence:
            stripped = line.lstrip(" ")
            if len(line) - len(stripped) <= 3 and stripped.startswith(fence):
                if not stripped.lstrip(fence[0]).strip(" \t"):
                    line, fence = fence, ""
                    if not skip_level:
                        lines.append(line)
                    continue
                # O renderizador do navegador poderia fechar o bloco aqui.
                line = line.replace(fence[0], "\x27")
            if not skip_level:
                lines.append(line)
            continue
        if match:
            fence = match[1]
            if not skip_level:
                lines.append(fence + _FENCE_INFO.match(line[match.end() :])[1])
            continue

        line = _DETAILS.sub(lambda m: f"### {m[1]}", line)
        line = _LIQUID.sub("", line)
        if heading := _HEADING.match(line):
            title = _EMOJI.sub("", heading[2]).strip()
            level = len(heading[1])
            if skip_level and level > skip_level:
                continue
            skip_level = level if _NOISE_HEADING.fullmatch(title) else 0
            if skip_level:
                continue
            line = f"{heading[1]} {title}"

        # Bloco recolhido de dependências (Supervisor e Sistema operacional).
        lowered = line.lower()
        if details or "<details" in lowered:
            details.append(line)
            if "</details>" not in lowered:
                continue
            block, details = details, []
            summary = " ".join(block[:4]).lower()
            if skip_level or "depend" in summary:
                lines.extend(
                    _clean_line(item) for item in block if _SECURITY.search(item)
                )
            else:
                lines.extend(_clean_line(item) for item in block)
            continue

        security = _SECURITY.search(line)
        if not security and (skip_level or _BUMP.match(line)):
            continue
        if _REF_DEF.match(line) or "**full changelog**" in lowered:
            continue
        before = line.strip()
        line = _clean_line(line)
        if before and line.strip() in ("", "-", "*", "+"):
            continue
        lines.append(line)

    lines.extend(_clean_line(item) for item in details)
    if fence:
        lines.append(fence)
    return _tidy(lines)


def _in_code(lines: list[str]) -> list[bool]:
    """Marca as linhas dos blocos de código de um texto já limpo."""
    marks: list[bool] = []
    fence = ""
    for line in lines:
        if fence:
            marks.append(True)
            if line == fence:
                fence = ""
        elif match := _FENCE.match(line):
            fence = match[1]
            marks.append(True)
        else:
            marks.append(False)
    return marks


def _tidy(lines: list[str]) -> str:
    """Tira linhas em branco repetidas e títulos que ficaram sem conteúdo."""
    result: list[str] = []
    # De baixo para cima: um título fica se houver conteúdo antes do próximo de
    # mesmo nível ou acima.
    content = [False] * 7
    for line, code in reversed(list(zip(lines, _in_code(lines)))):
        heading = None if code else _HEADING.match(line)
        if heading:
            level = len(heading[1])
            if not content[level]:
                continue
            content[level:] = [False] * (7 - level)
        elif line.strip():
            content = [True] * 7
        elif result and not result[-1].strip():
            continue
        result.append(line)
    return "\n".join(reversed(result)).strip()


def breaking_changes(markdown: str) -> str:
    """Só a seção de mudanças incompatíveis do post do blog."""
    lines: list[str] = []
    inside = False
    for line in markdown.replace("\r\n", "\n").split("\n"):
        heading = _HEADING.match(line[:_MAX_LINE])
        if heading and len(heading[1]) == 2:
            if inside:
                break
            inside = bool(
                re.match(r"(backward.incompatible|breaking) changes", heading[2], re.I)
            )
            continue
        if inside:
            lines.append(line)
    # O texto padrão antes do primeiro item não interessa.
    for index, line in enumerate(lines):
        if _DETAILS.search(line[:_MAX_LINE]):
            lines = lines[index:]
            break
    return clean("\n".join(lines))


def cut(text: str, size: int) -> str:
    """Corta em limite de seção; sem seção que caiba, em limite de linha."""
    if len(text) <= size:
        return text
    section = line_end = 0
    position = 0
    fence = ""
    for line in text.split("\n"):
        if position > size:
            break
        # Não se corta dentro de um bloco; antes da cerca que o abre, sim.
        if not fence and position:
            line_end = position - 1
            if _HEADING.match(line):
                section = position - 1
        if fence:
            if line == fence:
                fence = ""
        elif match := _FENCE.match(line):
            fence = match[1]
        position += len(line) + 1
    # Uma seção inicial minúscula não vale o corte: sobraria quase nada.
    end = section if section > size // 4 else line_end
    return text[:end].rstrip()


def _version(tag: str, prefix: str) -> AwesomeVersion | None:
    """Versão de uma tag com o mesmo prefixo, ou None se não der para comparar."""
    if re.match(r"\D*", tag)[0] != prefix:
        return None
    version = AwesomeVersion(tag[len(prefix) :])
    return None if version.strategy == AwesomeVersionStrategy.UNKNOWN else version


def _in_range(
    releases: list[Any], target: Target, installed: str
) -> list[tuple[str, str]]:
    """Releases depois da instalada até a oferecida, da mais nova para a mais antiga."""
    if (bounds := _bounds(target, installed)) is None:
        return []
    prefix, low, high = bounds
    found: list[tuple[Any, str, str, bool]] = []
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag, body = release.get("tag_name"), release.get("body")
        if not isinstance(tag, str) or not _TAG.fullmatch(tag):
            continue
        version = _version(tag, prefix)
        try:
            if version is None or not low < version <= high:
                continue
        except Exception:  # noqa: BLE001 - versão estranha fica de fora
            continue
        found.append(
            (version, tag, body if isinstance(body, str) else "", bool(release.get("prerelease")))
        )
    wanted = [item for item in found if item[1] == target.tag]
    if not wanted:
        return []
    if not wanted[0][3]:
        found = [item for item in found if not item[3]]
    try:
        found.sort(key=lambda item: item[0], reverse=True)
    except Exception:  # noqa: BLE001
        return []
    return [(tag, body) for _, tag, body, _ in found]


def _bounds(
    target: Target, installed: str
) -> tuple[str, AwesomeVersion, AwesomeVersion] | None:
    """Prefixo da tag, versão instalada e versão oferecida, se comparáveis."""
    prefix = re.match(r"\D*", target.tag)[0]
    high = _version(target.tag, prefix)
    low = _version(prefix + installed.removeprefix(prefix).removeprefix("v"), prefix)
    return None if high is None or low is None else (prefix, low, high)


def _reaches(releases: list[Any], prefix: str, low: AwesomeVersion) -> bool:
    """Alguma destas releases é da versão instalada ou anterior?"""
    for release in releases:
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if not isinstance(tag, str) or not _TAG.fullmatch(tag):
            continue
        version = _version(tag, prefix)
        try:
            if version is not None and version <= low:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


class FetchError(Exception):
    """A busca falhou. A mensagem nunca leva URL nem nome de repositório."""


class ReleaseSource:
    """Baixa, enxuga e guarda em memória as notas por versão."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._session: aiohttp.ClientSession | None = None
        # chave -> (validade, texto ou None quando falhou)
        self._cache: dict[tuple[Target, str], tuple[float, str | None]] = {}
        self._inflight: dict[tuple[Target, str], asyncio.Task[str | None]] = {}
        self._blocked_until = 0.0

    def _client(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = async_create_clientsession(
                self.hass, cookie_jar=aiohttp.DummyCookieJar()
            )
        return self._session

    @callback
    def async_close(self) -> None:
        for task in self._inflight.values():
            task.cancel()
        self._inflight.clear()
        self._cache.clear()

    async def async_notes(self, target: Target, installed: str | None) -> str | None:
        """Notas enxutas, ou None. Nunca levanta erro de rede."""
        key = (target, installed or "")
        if (cached := self._cache.get(key)) and cached[0] > time.monotonic():
            return cached[1]
        if (task := self._inflight.get(key)) is None:
            task = self.hass.async_create_background_task(
                self._async_load(key), f"{DOMAIN}_busca", eager_start=False
            )
            self._inflight[key] = task
        # Passou do prazo: a busca continua e a próxima abertura usa o resultado.
        done, _ = await asyncio.wait({task}, timeout=FETCH_TIMEOUT)
        if not done or task.cancelled():
            return None
        return task.result()

    async def _async_load(self, key: tuple[Target, str]) -> str | None:
        text: str | None = None
        complete = False
        try:
            text, complete = await self._async_build(*key)
        except FetchError as err:
            _LOGGER.debug("Notas não obtidas: %s", err)
        except Exception as err:  # noqa: BLE001 - só o tipo vai para o log
            _LOGGER.warning("Notas não obtidas: %s", type(err).__name__)
        finally:
            self._inflight.pop(key, None)
        ttl = FETCH_TTL if text and complete else FETCH_FAILURE_TTL
        self._cache.pop(key, None)
        self._cache[key] = (time.monotonic() + ttl, text)
        while len(self._cache) > MAX_SOURCE_CACHE:
            self._cache.pop(next(iter(self._cache)))
        return text

    async def _async_build(
        self, target: Target, installed: str
    ) -> tuple[str | None, bool]:
        """Junta as versões puladas. Devolve o texto e se nada faltou."""
        base = f"https://{API_HOST}/repos/{target.owner}/{target.repo}/releases"
        releases: list[tuple[str, str]] = []
        complete = True
        # Alguma versão pulada pode ter ficado de fora: a nota avisa.
        truncated = False
        if installed and installed.removeprefix("v") != target.tag.removeprefix("v"):
            releases, truncated, complete = await self._async_range(
                base, target, installed
            )
        if not releases:
            data = json.loads(
                await self._async_get(
                    f"{base}/tags/{quote(target.tag, safe='')}", MAX_JSON_BYTES
                )
            )
            body = data.get("body") if isinstance(data, dict) else None
            releases = [(target.tag, body if isinstance(body, str) else "")]

        core = (target.owner, target.repo) == (OFFICIAL_OWNER, "core")
        # Mudanças incompatíveis primeiro: são o que não pode ficar de fora do
        # teto, então todas as versões .0 do intervalo vêm antes das demais.
        majors = [item for item in releases if core and _CORE_MAJOR.fullmatch(item[0])]
        blogs: list[str] = []
        for tag, body in majors:
            try:
                if section := await self._async_blog(tag, body):
                    blogs.append(section)
            except FetchError:
                complete = False
                truncated = True

        result: list[str] = []
        room = MAX_SOURCE_CHARS
        for index, section in enumerate(blogs):
            # Cada .0 fica com a sua parte do espaço: nenhuma some.
            share = room // (len(blogs) - index)
            if len(section) > share:
                truncated = True
                section = cut(section, share)
            result.append(section)
            room -= len(section) + 2

        for tag, body in releases:
            if (tag, body) in majors:
                continue
            if not (text := await self.hass.async_add_executor_job(clean, body)):
                continue
            page = Target(target.owner, target.repo, tag).page
            section = f"## {tag}\n\n{text}\n\n[GitHub]({page})"
            if len(section) > room:
                truncated = True
                if not result:
                    result.append(cut(section, room))
                break
            result.append(section)
            room -= len(section) + 2

        if not result:
            return None, complete
        if truncated:
            result.append(f"_{NOTICE_CONTINUES} [GitHub]({target.page})_")
        return "\n\n".join(result), complete

    async def _async_range(
        self, base: str, target: Target, installed: str
    ) -> tuple[list[tuple[str, str]], bool, bool]:
        """Versões puladas, com um limite de páginas.

        Devolve as versões, se pode ter ficado alguma de fora e se não houve erro.
        """
        if (bounds := _bounds(target, installed)) is None:
            return [], True, True
        prefix, low, high = bounds
        try:
            if low >= high:
                return [], False, True
        except Exception:  # noqa: BLE001 - versões que não se comparam
            return [], True, True
        found: list[Any] = []
        covered = False
        complete = True
        for page in range(1, MAX_RELEASE_PAGES + 1):
            url = f"{base}?per_page={RELEASES_PER_PAGE}"
            if page > 1:
                url += f"&page={page}"
            try:
                data = json.loads(await self._async_get(url, MAX_JSON_BYTES))
            except (FetchError, ValueError):
                complete = False
                break
            if not isinstance(data, list):
                break
            found.extend(data)
            # Página cheia: lê a seguinte mesmo já tendo visto a versão
            # instalada, porque um backport recente aparece antes das puladas.
            if len(data) < RELEASES_PER_PAGE:
                covered = True
                break
        else:
            # No limite de páginas, só a release mais antiga lida diz se chegou.
            covered = _reaches(data[-1:], prefix, low)
        releases = _in_range(found, target, installed)
        return releases, not covered or not releases, complete

    async def _async_blog(self, tag: str, body: str) -> str | None:
        """Mudanças incompatíveis do post da versão .0, com o link de crédito."""
        match = _BLOG_URL.search(body[:MAX_BODY_CHARS])
        if not match:
            return None
        year, month, day, slug = match.groups()
        markdown = await self._async_get(
            f"https://{RAW_HOST}/{OFFICIAL_OWNER}/home-assistant.io/current/"
            f"source/_posts/{year}-{month}-{day}-{slug}.markdown",
            MAX_BLOG_BYTES,
        )
        text = await self.hass.async_add_executor_job(
            breaking_changes, markdown.decode("utf-8", errors="replace")
        )
        if not text:
            return None
        return (
            f"## {tag}: mudanças incompatíveis\n\n"
            f"Fonte: [blog do Home Assistant]({match[0]})\n\n{text}"
        )

    async def _async_get(self, url: str, limit: int) -> bytes:
        """GET restrito: dois domínios, sem redirecionamento, prazo e teto."""
        parsed = URL(url)
        if (
            parsed.scheme != "https"
            or parsed.host not in HOSTS
            or parsed.user is not None
            or parsed.password is not None
            or parsed.explicit_port not in (None, 443)
        ):
            raise FetchError("destino recusado")
        api = parsed.host == API_HOST
        if api and time.monotonic() < self._blocked_until:
            raise FetchError("aguardando o limite do GitHub")
        headers = {"User-Agent": DOMAIN, "Accept-Encoding": "identity"}
        if api:
            headers["Accept"] = "application/vnd.github+json"
        try:
            async with self._client().get(
                parsed,
                headers=headers,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as response:
                if api:
                    self._note_limit(response)
                if response.status != 200:
                    raise FetchError(f"HTTP {response.status}")
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise FetchError("resposta grande demais")
                return bytes(data)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise FetchError(type(err).__name__) from None

    def _note_limit(self, response: aiohttp.ClientResponse) -> None:
        """Sem token são 60 pedidos por hora por IP: ao bater, esperar."""
        exhausted = response.headers.get("X-RateLimit-Remaining") == "0"
        if response.status not in (403, 429) and not exhausted:
            return
        wait = 3600.0
        try:
            if retry := response.headers.get("Retry-After"):
                wait = float(retry)
            elif reset := response.headers.get("X-RateLimit-Reset"):
                wait = float(reset) - time.time()
        except ValueError:
            pass
        self._blocked_until = time.monotonic() + min(max(wait, 60.0), 3600.0)
        _LOGGER.warning("Limite de pedidos do GitHub atingido; buscas pausadas")
