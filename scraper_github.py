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


    print(f"Longitud HTML: {len(html)} caracteres")
    if "sgcaptcha" in html.lower():
        print("ALERTA: Sigue bloqueado en sgcaptcha")
    else:
        from bs4 import BeautifulSoup
        soup_dbg = BeautifulSoup(html, "html.parser")
        print("Título de la página:", soup_dbg.title.string if soup_dbg.title else "Sin título")
        print("H3 encontrados:", [h.get_text(strip=True) for h in soup_dbg.find_all("h3")][:10])
        
        # Muestra el HTML del primer bloque que mencione 'Doomsday' o 'Jumanji'
        for tag in soup_dbg.find_all(string=lambda t: t and ("Doomsday" in t or "Jumanji" in t)):
            parent = tag.parent
            for _ in range(3):
                if parent and parent.parent:
                    parent = parent.parent
            print("--- MUESTRA HTML PELÍCULA ---")
            print(str(parent)[:1500])
            break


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
