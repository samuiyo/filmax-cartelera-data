import json
from pathlib import Path
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from cartelera_filmax import scrape_cartelera

def fetch_cartelera_firefox() -> tuple[str, str]:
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

            # 1) Abre la portada para resolver el reto sgcaptcha
            page.goto("https://www.cinesfilmax.com/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_selector("h3", timeout=25000)
            page.wait_for_timeout(1500)

            # 2) Navega a /cartelera desde el propio navegador y espera a que cambie la URL
            with page.expect_navigation(url="**/cartelera*", timeout=30000):
                page.evaluate("window.location.href = '/cartelera'")

            page.wait_for_load_state("domcontentloaded")
            page.wait_for_timeout(2000)

            print("URL final alcanzada:", page.url)
            return page.content(), page.url
        finally:
            browser.close()

def main() -> None:
    html, final_url = fetch_cartelera_firefox()

    soup = BeautifulSoup(html, "html.parser")
    h3_list = [h.get_text(strip=True) for h in soup.find_all("h3")]
    print("H3 encontrados en cartelera:", h3_list[:15])


    from bs4 import BeautifulSoup
    soup_dbg = BeautifulSoup(html, "html.parser")
    h3_doom = soup_dbg.find("h3", string=lambda t: t and "Doomsday" in t)
    if h3_doom:
        # Sube 4 niveles para ver carátula, sinopsis, horarios y formatos juntos
        bloque = h3_doom.parent.parent.parent.parent
        print("=== HTML COMPLETO FICHA ===")
        print(bloque.prettify()[:6000])


    resultado = scrape_cartelera(html, final_url)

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
