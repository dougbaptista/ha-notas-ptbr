"""Abre a janela de atualização em português e salva os prints.

Uso (no container do Playwright, com a rede do host):
  python prints.py <pasta de saída>
"""

import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8125"
account = json.loads(
    (Path(__file__).parent / "conta-teste.exemplo.json").read_text("utf-8")
)
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

SCREENS = {
    "desktop": {"viewport": {"width": 1280, "height": 900}},
    "celular": {
        "viewport": {"width": 390, "height": 844},
        "is_mobile": True,
        "has_touch": True,
    },
}


def shot(page, name):
    page.wait_for_timeout(1200)
    page.screenshot(path=out / f"{name}.png")


def open_dialog(page, slug):
    # O login volta para o endereço pedido, já com a janela aberta.
    page.goto(f"{URL}/profile?more-info-entity-id=update.{slug}_de_teste")
    page.locator("input[name=username]").fill(account["usuario"])
    page.locator("input[name=password]").fill(account["senha"])
    page.keyboard.press("Enter")
    page.wait_for_url(lambda url: "/auth/" not in url)


with sync_playwright() as p:
    browser = p.chromium.launch()
    for screen, options in SCREENS.items():
        for slug, text in (
            ("fechadura", "Traduzido automaticamente"),
            ("camera", "Não foi possível traduzir"),
        ):
            context = browser.new_context(locale="pt-BR", **options)
            page = context.new_page()
            errors = []
            page.on("console", lambda m: m.type == "error" and errors.append(m.text))
            page.on("pageerror", lambda e: errors.append(str(e)))

            open_dialog(page, slug)
            notice = page.get_by_text(text)
            try:
                notice.wait_for(timeout=30000)
            except Exception:
                shot(page, f"{screen}-{slug}-erro")
                print("url:", page.url, "erros:", errors)
                raise
            shot(page, f"{screen}-{slug}-1-topo")

            if slug == "fechadura":
                details = page.locator("details")
                summary = page.get_by_text("Ver original em inglês")
                print(screen, "original recolhido:", details.get_attribute("open") is None)
                summary.click()
                print(screen, "abriu no clique:", details.get_attribute("open") is not None)
                details.evaluate("e => e.scrollIntoView({block: 'start'})")
                shot(page, f"{screen}-{slug}-2-original-aberto")
                details.evaluate("e => e.scrollIntoView({block: 'end'})")
                shot(page, f"{screen}-{slug}-3-original-fim")

            overflow = page.evaluate(
                "document.documentElement.scrollWidth > window.innerWidth"
            )
            print(screen, slug, "rolagem lateral na página:", overflow)
            print(screen, slug, "erros no console:", errors)
            context.close()
    browser.close()
