import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from cartelera_filmax import scrape_cartelera, CARTELERA_URL

def try_firefox(p, url: str) -> str:
    print("Intentando con Firefox (TLS NSS + HTTP/1.1)...")
    browser = p.firefox.launch(
        headless=True,
        firefox_user_prefs={
            "network.http.http2.enabled": False,
        },
    )
    try:
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) "
                "Gecko/20100101 Firefox/133.0"
            ),
            locale="es-ES",
        )
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_selector("h3", timeout=25000)
        page.wait_for_timeout(1500)
        return page.content()
    finally:
        browser.close()

def try_chromium_http1(p, url: str) -> str:
    print("Intentando con Chromium (--disable-http2 + Stealth)...")
    browser = p.chromium.launch(
        headless=True,
        args=[
            "--disable-http2",
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
        ],
    )
    try:
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="es-ES",
        )
        page = context.new_page()
        Stealth().apply_stealth_sync(page)
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_selector("h3", timeout=25000)
        page.wait_for_timeout(1500)
        return page.content()
    finally:
        browser.close()

def main() -> None:
    html = ""
    with sync_playwright() as p:
        for strategy in (try_firefox, try_chromium_http1):
            try:
                html = strategy(p, CARTELERA_URL)
                if "ESTRENO" in html:
                    print("¡Cartelera descargada con éxito!")
                    break
            except Exception as exc:
                print(f"Fallo en {strategy.__name__}: {exc}")

    if not html:
        raise RuntimeError("Ninguna estrategia logró descargar la cartelera desde GitHub Actions.")

    # Guarda el HTML crudo descargado para inspeccionar su estructura real
    Path("debug_cartelera.html").write_text(resp.text, encoding="utf-8")

    resultado = scrape_cartelera(html, CARTELERA_URL)
    Path("cartelera_filmax.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"OK: {len(resultado['en_cartelera'])} en cartelera, "
        f"{len(resultado['proximos_estrenos'])} próximos estrenos."
    )

if __name__ == "__main__":
    main()
