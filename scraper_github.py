import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from cartelera_filmax import scrape_cartelera, CARTELERA_URL

def fetch_with_playwright(url: str) -> str:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="es-ES",
        )
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=45000)

        # Espera hasta 15 segundos a que resuelva el sgcaptcha y cargue la cartelera
        page.wait_for_selector("h3", timeout=20000)
        page.wait_for_timeout(1500)

        html = page.content()
        browser.close()
        return html

def main() -> None:
    html = fetch_with_playwright(CARTELERA_URL)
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
