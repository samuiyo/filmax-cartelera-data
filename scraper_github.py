import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from cartelera_filmax import scrape_cartelera

HOME_URL = "https://www.cinesfilmax.com/"
CARTELERA_URL = "https://cinesfilmax.com"

def fetch_cartelera_firefox() -> str:
    with sync_playwright() as p:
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

            # 1) Visita la portada para resolver el reto sgcaptcha y obtener cookie de sesión
            page.goto(HOME_URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_selector("h3", timeout=25000)

            # 2) Navega a /cartelera ya autenticado con la cookie de sesión
            page.goto(CARTELERA_URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_selector("h3", timeout=25000)
            page.wait_for_timeout(1500)

            return page.content()
        finally:
            browser.close()

def main() -> None:
    html = fetch_cartelera_firefox()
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

