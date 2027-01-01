"""Busca no GitHub e limpeza do que foi baixado, sem tocar na internet."""

from collections import Counter
import random
import re
import threading
import time

import aiohttp

from markdown_it import MarkdownIt
import pytest

from custom_components.notas_ptbr import const, sources, translator

from .conftest import REAL_CLIENT, FakeResponse

TARGET = sources.Target("dono", "projeto", "v1.3.0")
API = "https://api.github.com/repos/dono/projeto/releases"


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/a/b/releases/tag/1",
        "https://192.168.1.10/a/b/releases/tag/1",
        "https://127.0.0.1/a/b/releases/tag/1",
        "https://[::1]/a/b/releases/tag/1",
        "https://evil.example/a/b/releases/tag/1",
        "https://github.com.evil.example/a/b/releases/tag/1",
        "https://github.com@evil.example/a/b/releases/tag/1",
        "https://user@github.com/a/b/releases/tag/1",
        "https://github.com:8443/a/b/releases/tag/1",
        "https://github.com/a/../releases/tag/1",
        "https://github.com/a/b/releases/tag/..",
        "https://github.com/a/b/releases/tag/1..2",
        "https://github.com/a/b%2F..%2Fc/releases/tag/1",
        "https://github.com/a/b/releases/tag/1%2F..",
        "https://github.com/a/b/releases/tag/1?x=1",
        "https://github.com/a/b/releases/tag/1#x",
        "https://github.com/a/b/releases/tag/1\n",
        "https://github.com/a/b/releases/latest",
        "https://github.com/a/b/commits/dev",
        None,
    ],
)
def test_refused_urls(url) -> None:
    assert sources.parse_release_url(url) is None


def test_accepted_url() -> None:
    url = "https://github.com/dono/projeto/releases/tag/v1.3.0"
    assert sources.parse_release_url(url) == TARGET


async def _get(hass, url: str) -> bytes:
    return await sources.ReleaseSource(hass)._async_get(url, 100)  # noqa: SLF001


@pytest.mark.parametrize(
    "url",
    [
        "http://api.github.com/x",
        "https://192.168.1.10/x",
        "https://evil.example/x",
        "https://api.github.com@127.0.0.1/x",
        "https://user:pass@api.github.com/x",
        "https://api.github.com:8443/x",
        "https://github.com/x",
    ],
)
async def test_no_request_outside_the_two_hosts(hass, web, url) -> None:
    with pytest.raises(sources.FetchError):
        await _get(hass, url)
    assert web.requests == []


async def test_redirect_is_not_followed(hass, web) -> None:
    web.routes[f"{API}/tags/v1.3.0"] = FakeResponse(
        status=302, headers={"Location": "http://127.0.0.1/segredo"}
    )
    assert await sources.ReleaseSource(hass).async_notes(TARGET, None) is None
    assert [url for url, _ in web.requests] == [f"{API}/tags/v1.3.0"]
    options = web.requests[0][1]
    assert options["allow_redirects"] is False
    assert options["headers"]["User-Agent"] == "notas_ptbr"
    assert "Authorization" not in options["headers"]
    assert options["timeout"].total == const.REQUEST_TIMEOUT


async def test_byte_limit(hass, web) -> None:
    web.routes["https://api.github.com/x"] = FakeResponse(body=b"a" * 101)
    with pytest.raises(sources.FetchError, match="grande"):
        await _get(hass, "https://api.github.com/x")


async def test_success_and_failure_are_cached(hass, web) -> None:
    source = sources.ReleaseSource(hass)
    web.routes[f"{API}/tags/v1.3.0"] = FakeResponse({"body": "- Fixed it"})
    first = await source.async_notes(TARGET, None)
    assert "Fixed it" in first
    assert await source.async_notes(TARGET, None) == first
    missing = sources.Target("dono", "projeto", "v9")
    assert await source.async_notes(missing, None) is None
    assert await source.async_notes(missing, None) is None
    assert len(web.requests) == 2


@pytest.mark.parametrize("status", [403, 429])
async def test_rate_limit_stops_requests(hass, web, status, caplog) -> None:
    source = sources.ReleaseSource(hass)
    web.routes[f"{API}/tags/v1.3.0"] = FakeResponse(
        status=status, headers={"Retry-After": "600"}
    )
    assert await source.async_notes(TARGET, None) is None
    assert await source.async_notes(sources.Target("a", "b", "1"), None) is None
    assert len(web.requests) == 1
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("custom_")]
    assert ours and all("dono" not in m and "projeto" not in m for m in ours)


async def test_skipped_versions_are_joined(hass, web) -> None:
    releases = [
        {"tag_name": "v1.4.0", "body": "- future"},
        {"tag_name": "v1.3.0", "body": "- third"},
        {"tag_name": "v1.3.0-rc1", "body": "- candidate", "prerelease": True},
        {"tag_name": "v1.2.0", "body": "- second"},
        {"tag_name": "outro-1.2.5", "body": "- other component"},
        {"tag_name": "v1.1.0", "body": "- installed"},
        {"tag_name": "v1.2.9", "body": "- draft", "draft": True},
    ]
    web.routes[f"{API}?per_page={const.RELEASES_PER_PAGE}"] = FakeResponse(releases)
    text = await sources.ReleaseSource(hass).async_notes(TARGET, "1.1.0")
    assert text.index("third") < text.index("second")
    for absent in ("future", "candidate", "other component", "installed", "draft"):
        assert absent not in text
    assert len(web.requests) == 1


async def test_core_major_uses_only_breaking_changes(hass, web) -> None:
    target = sources.Target("home-assistant", "core", "2030.1.0")
    web.routes[
        "https://api.github.com/repos/home-assistant/core/releases/tags/2030.1.0"
    ] = FakeResponse(
        {"body": "Read [it](https://www.home-assistant.io/blog/2030/01/02/release-20301/)."}
    )
    raw = (
        "https://raw.githubusercontent.com/home-assistant/home-assistant.io/current/"
        "source/_posts/2030-01-02-release-20301.markdown"
    )
    post = (
        "## Novelty\n\nShiny thing.\n\n## Backward-incompatible changes\n\nBoilerplate.\n\n"
        '{% details "Lamp" %}\n\nThe lamp was renamed.\n\n'
        "([@someone] - [#123]) ([Lamp documentation])\n\n"
        "[@someone]: https://github.com/someone\n\n{% enddetails %}\n\n"
        "## All changes\n\n- everything\n"
    )
    web.routes[raw] = FakeResponse(body=post.encode())
    text = await sources.ReleaseSource(hass).async_notes(target, None)
    assert "### Lamp\n\nThe lamp was renamed." in text
    assert "(https://www.home-assistant.io/blog/2030/01/02/release-20301/)" in text
    for absent in ("Shiny", "Boilerplate", "someone", "everything", "{%", "#123"):
        assert absent not in text


async def test_foreign_blog_address_is_ignored(hass, web) -> None:
    target = sources.Target("home-assistant", "core", "2030.1.0")
    web.routes[
        "https://api.github.com/repos/home-assistant/core/releases/tags/2030.1.0"
    ] = FakeResponse(
        {"body": "https://evil.example/blog/2030/01/02/release-20301/"}
    )
    assert await sources.ReleaseSource(hass).async_notes(target, None) is None
    assert len(web.requests) == 1


def test_clean_core_patch() -> None:
    text = sources.clean(
        "- Fix lamp ([@joe] - [#1]) ([lamp docs])\n"
        "- Bump lampy to 1.2 ([@joe] - [#2]) ([lamp docs]) (dependency)\n"
        "- Bump tls to fix CVE-2030-1 ([@joe] - [#3]) (dependency)\n"
        "\n[@joe]: https://github.com/joe\n[#1]: https://github.com/a/b/pull/1\n"
        "[lamp docs]: https://www.home-assistant.io/integrations/lamp/\n"
    )
    assert text == "- Fix lamp\n- Bump tls to fix CVE-2030-1"


def test_clean_supervisor_and_github_styles() -> None:
    text = sources.clean(
        "## :bug: Bug Fixes\n\n- #7605 Keep the password @someone\n"
        "- Add thing by @x in https://github.com/a/b/pull/9\n\n"
        "## :gear: CI\n\n- #1 Tune workflow @someone\n\n"
        "## :arrow_up: Dependency Updates\n\n<details>\n<summary>2 changes</summary>\n\n"
        "- #2 Update x @[renovate[bot]](https://github.com/apps/renovate)\n</details>\n\n"
        "<details>\n<summary>Dependency updates</summary>\n\n* Update y\n</details>\n\n"
        "**Full Changelog**: https://github.com/a/b/compare/1...2\n"
    )
    assert text == "## Bug Fixes\n\n- Keep the password\n- Add thing"


def test_clean_removes_everything_active() -> None:
    text = sources.clean(
        "![a](https://evil.example/p.png)\n"
        "[![b](https://evil.example/b.svg)](https://evil.example)\n"
        '<img src="x" onerror="alert(1)"> <script>alert(2)</script>\n'
        "![c][ref]\n[ref]: https://evil.example/c.png\n"
        "[click](javascript:alert) [rel](/local) [ok](https://example.com/a)\n"
        "<ha-alert alert-type='error'>Reinstall</ha-alert> <!-- hidden -->\n"
        "<javascript:alert> <video src=x> <unknown onload=y>\n"
        "`a ` <img src=z> \\` <b>\n"
        "[x](javascript:alert(1)) [y](\n javascript:z) [z]: javascript:w\n"
        "```\n<kept-inside-code>\n```\n"
    )
    outside = text.split("```")[0]
    for absent in ("![", "<", "](javascript", "]:", "(/local)", "hidden", "evil.example/p"):
        assert absent not in outside
    assert "[ok](https://example.com/a)" in outside
    assert "<kept-inside-code>" in text


def test_clean_is_not_slow_with_hostile_text() -> None:
    hostile = ("<!--" * 20000) + ("[" * 50000) + "\n" + ("`a" * 50000)
    sources.clean(hostile)


async def test_huge_notes_are_cut_at_a_section(hass, web) -> None:
    body = "\n\n".join(
        f"## Part {n}\n\n" + "- plain words here\n" * 300 for n in range(12)
    )
    web.routes[f"{API}/tags/v1.3.0"] = FakeResponse({"body": body})
    text = await sources.ReleaseSource(hass).async_notes(TARGET, None)
    assert len(text) <= const.MAX_NOTE_CHARS
    assert const.NOTICE_CONTINUES in text
    assert TARGET.page in text
    counts = Counter(line for line in text.split("\n") if line.startswith("- plain"))
    assert counts["- plain words here"] % 300 == 0


def test_split_without_blank_lines() -> None:
    text = "\n".join(f"- item number {n}" for n in range(400))
    blocks = translator.split_blocks(text, 500)
    assert len(blocks) > 1
    assert all(len(block) <= 500 for block in blocks)
    assert "\n".join(blocks) == text


def test_split_keeps_tables_whole() -> None:
    table = "\n".join(["| a | b |", "|---|---|"] + ["| 1 | 2 |"] * 50)
    assert translator.split_blocks(table, 100) == [table]


@pytest.mark.parametrize(
    "original",
    [
        "Run this:\n\n```\ncurl https://example.com/x\n```",
        "Run `curl https://example.com/x` now.",
        "Run this:\n\n    curl https://example.com/x",
    ],
)
def test_url_in_code_cannot_become_link(original) -> None:
    assert translator.validate(original, original)
    with pytest.raises(translator.InvalidTranslation, match="link novo"):
        translator.validate(original, original + "\n\nVeja https://example.com/x")


async def test_real_session_keeps_no_cookies(hass) -> None:
    """A sessão de verdade, que os outros testes trocam pela falsa."""
    session = REAL_CLIENT(sources.ReleaseSource(hass))
    assert isinstance(session.cookie_jar, aiohttp.DummyCookieJar)
    assert not session.trust_env


ACTIVE = "<img src=x onerror=alert(1)>"


def _active(text: str) -> list[str]:
    """O que um renderizador CommonMark de verdade faria ativo."""
    parser = MarkdownIt("commonmark", {"html": True}).enable("table")
    found: list[str] = []

    def walk(tokens) -> None:
        for token in tokens:
            if token.type in ("html_block", "html_inline", "image"):
                found.append(f"{token.type}: {token.content}")
            if token.type == "link_open":
                href = token.attrGet("href")
                if not href.startswith("https://"):
                    found.append(href)
            walk(token.children or [])

    walk(parser.parse(text))
    return found


@pytest.mark.parametrize(
    "body",
    [
        # Bloco dentro de item de lista, que termina junto com o item.
        f"- item\n  ```\n  code\n{ACTIVE}\n",
        f"- ```\n  ```\n{ACTIVE}\n",
        f"> ```\n```\n{ACTIVE}\n",
        # Cerca recuada dentro de lista.
        f"1. item\n\n   ```\n{ACTIVE}\n   ```\n{ACTIVE}\n",
        f"- a\n\n    ```\n    x\n```\n{ACTIVE}\n",
        # Célula de tabela.
        f"| a | b |\n|---|---|\n| `x | {ACTIVE} ` |\n",
        f"a | b\n--|--\n`x | {ACTIVE} `\n",
        # Cerca que só aparece depois da limpeza.
        f"<b></b>```\n```\n{ACTIVE}\n",
        f"- ```{ACTIVE}```\n",
        # Crases que se juntariam.
        f"`a`<b></b>`{ACTIVE}`\n",
        f"\\<b></b>`{ACTIVE}`\n",
        # O navegador aceita fechar com crase e til misturados.
        f"```\n```~\n{ACTIVE}\n",
        f"- x\n\u2028```\n{ACTIVE}",
    ],
)
def test_nothing_active_survives(body) -> None:
    assert _active(sources.clean(body)) == []


def test_mixed_closing_fence_is_neutralized() -> None:
    assert sources.clean("```\n```~\ncode\n```") == "```\n'''~\ncode\n```"


def test_fences_are_written_at_column_zero() -> None:
    assert sources.clean("- item\n  ```yaml\n  a: 1\n  ```\n") == (
        "- item\n```yaml\n  a: 1\n```"
    )


def test_random_text_never_becomes_active() -> None:
    pieces = [
        "```", "~~~", "````", "`", "``", "- ", "1. ", "> ", "  ", "    ", "\n", "\n",
        "\n", ACTIVE, "<b>", "</b>", "|", "---", "\\", "!", "<", "img src=x>", "x",
        " ", "![a](https://e.example/x.png)", "[l](javascript:y)", "[", "](", ")",
        "[r]: https://e.example/i.png", "![r]", "# ", "<details>", "</details>",
        "<!--", "-->", "@a", "#1 ", "{% details \"q\" %}",
    ]
    rng = random.Random(2027)
    for _ in range(6000):
        body = "".join(rng.choice(pieces) for _ in range(rng.randint(2, 24)))
        cleaned = sources.clean(body)
        assert _active(cleaned) == [], (body, cleaned)


@pytest.mark.parametrize(
    "line",
    [
        "a" + " " * 3990 + "b",
        " " * 3999,
        "a" + "\t \t " * 990 + "b",
        "x" + "        y" * 440,
        "[" * 3999,
        "<a " * 1300,
        "@a " * 1300,
        "`a``b" * 700,
    ],
)
def test_clean_cost_is_bounded(line) -> None:
    start = time.monotonic()
    sources.clean("\n".join([line] * 50))
    assert time.monotonic() - start < 5


async def test_cleaning_runs_outside_the_event_loop(hass, web, monkeypatch) -> None:
    threads: list[int] = []
    original = sources.clean

    def spy(body):
        threads.append(threading.get_ident())
        return original(body)

    monkeypatch.setattr(sources, "clean", spy)
    web.routes[f"{API}/tags/v1.3.0"] = FakeResponse({"body": "- x"})
    await sources.ReleaseSource(hass).async_notes(TARGET, None)
    assert threads and threading.get_ident() not in threads


def _page(number: int) -> str:
    url = f"{API}?per_page={const.RELEASES_PER_PAGE}"
    return url if number == 1 else f"{url}&page={number}"


def _releases(first: int, count: int) -> list[dict]:
    return [
        {"tag_name": f"v1.{n}.0", "body": f"- change {n}"}
        for n in range(first, first - count, -1)
    ]


async def test_pages_until_the_installed_version(hass, web) -> None:
    target = sources.Target("dono", "projeto", "v1.100.0")
    web.routes[_page(1)] = FakeResponse(_releases(100, 30))
    web.routes[_page(2)] = FakeResponse(_releases(70, 30))
    web.routes[_page(3)] = FakeResponse(_releases(40, 30))
    text = await sources.ReleaseSource(hass).async_notes(target, "1.60.0")
    assert "- change 61\n" in text
    assert "- change 60\n" not in text
    assert const.NOTICE_CONTINUES not in text
    assert len(web.requests) == 3


async def test_page_limit_is_announced(hass, web) -> None:
    target = sources.Target("dono", "projeto", "v1.200.0")
    for number in range(1, 5):
        web.routes[_page(number)] = FakeResponse(_releases(230 - 30 * number, 30))
    text = await sources.ReleaseSource(hass).async_notes(target, "1.1.0")
    assert const.NOTICE_CONTINUES in text
    assert len(web.requests) == const.MAX_RELEASE_PAGES


@pytest.mark.parametrize("listing", [None, [{"tag_name": "v9.0.0", "body": "- z"}]])
async def test_single_tag_fallback_is_announced(hass, web, listing) -> None:
    if listing:
        web.routes[_page(1)] = FakeResponse(listing)
    web.routes[f"{API}/tags/v1.3.0"] = FakeResponse({"body": "- only this"})
    text = await sources.ReleaseSource(hass).async_notes(TARGET, "1.0.0")
    assert "only this" in text
    assert const.NOTICE_CONTINUES in text


async def test_every_major_keeps_its_breaking_changes(hass, web) -> None:
    core = "https://api.github.com/repos/home-assistant/core/releases"
    blog = "https://www.home-assistant.io/blog/2030/0{m}/02/release-2030{m}/"
    releases = [
        {"tag_name": f"2030.3.{n}", "body": "- patch fix\n" * 900} for n in (2, 1)
    ] + [
        {"tag_name": f"2030.{m}.0", "body": blog.format(m=m)} for m in (3, 2)
    ]
    releases.insert(3, {"tag_name": "2030.2.1", "body": "- older fix"})
    releases.append({"tag_name": "2030.1.0", "body": ""})
    web.routes[f"{core}?per_page={const.RELEASES_PER_PAGE}"] = FakeResponse(releases)
    for m in (2, 3):
        web.routes[
            "https://raw.githubusercontent.com/home-assistant/home-assistant.io/"
            f"current/source/_posts/2030-0{m}-02-release-2030{m}.markdown"
        ] = FakeResponse(
            body=(
                f"## Breaking changes\n\n- month {m} broke\n" + "- more\n" * 5000
            ).encode()
        )
    target = sources.Target("home-assistant", "core", "2030.3.2")
    text = await sources.ReleaseSource(hass).async_notes(target, "2030.1.0")
    assert "month 3 broke" in text
    assert "month 2 broke" in text
    assert const.NOTICE_CONTINUES in text
    assert len(text) <= const.MAX_NOTE_CHARS


def test_email_pattern_is_bounded() -> None:
    start = time.monotonic()
    translator._urls("a" * 60000)  # noqa: SLF001
    assert time.monotonic() - start < 5


async def test_recent_backport_does_not_hide_versions(hass, web) -> None:
    target = sources.Target("dono", "projeto", "v1.100.0")
    first = _releases(100, 29)
    first.insert(1, {"tag_name": "v1.40.1", "body": "- backport"})
    web.routes[_page(1)] = FakeResponse(first)
    web.routes[_page(2)] = FakeResponse(_releases(71, 12))
    text = await sources.ReleaseSource(hass).async_notes(target, "1.60.0")
    assert "- change 61\n" in text
    assert "backport" not in text
    assert const.NOTICE_CONTINUES not in text


MISPAIRED = [
    f"`https://a.com/` {ACTIVE} `",
    f"`www.a.com/` {ACTIVE} `",
    f"[x](https://a.com/`) {ACTIVE} `",
    f'[x](https://a.com "`") {ACTIVE} `',
    f"`<https://a.com/`> {ACTIVE} `",
    "`see https://a.com/` ![i](https://evil.example/t.png) `",
    "`https://a.com/` [y](javascript:alert(1)) <javascript:alert(2)> `",
    "`<~img src=x> !~[i](https://evil.example/t.png)` `",
    f"``` `https://a.com/` {ACTIVE} ` ```",
]


def _outside_fences(text: str) -> str:
    lines = text.split("\n")
    marks = sources._in_code(lines)  # noqa: SLF001
    return "\n".join(line for line, code in zip(lines, marks) if not code)


def _assert_inert(text: str) -> None:
    outside = _outside_fences(text)
    assert not re.search(r"<[A-Za-z!/?]", outside), text
    assert "![" not in outside, text
    assert not re.search(r"\]\((?!https://)|\]:", outside), text


@pytest.mark.parametrize("body", MISPAIRED)
def test_inline_code_protects_nothing(body) -> None:
    _assert_inert(sources.clean(body))
    assert _active(sources.clean(body)) == []


def test_nothing_raw_outside_fences_in_random_text() -> None:
    pieces = [
        "`", "``", "https://a.com/", "www.a.com/", "[x](", ") ", ' "', "<", ">",
        "img src=x", "!", "[", "]", "(", ":", "~", "```", "\n", " ", "|", "\\",
        "javascript:y", "<https://a.com/", "see ", "- ",
    ]
    rng = random.Random(2028)
    for _ in range(6000):
        body = "".join(rng.choice(pieces) for _ in range(rng.randint(2, 20)))
        _assert_inert(sources.clean(body))


@pytest.mark.parametrize("space", ["\xa0", "\u3000", "\u2003"])
def test_unicode_spaces_are_cheap(space) -> None:
    start = time.monotonic()
    sources.clean("\n".join(["a" + space * 3990 + "b"] * 50))
    assert time.monotonic() - start < 2
