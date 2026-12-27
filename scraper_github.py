from curl_cffi import requests as cffi_requests
from pathlib import Path
import json

# Importa tu función scrape_cartelera del script anterior
from cartelera_filmax3 import scrape_cartelera, CARTELERA_URL

def main() -> None:
    resp = cffi_requests.get(CARTELERA_URL, impersonate="chrome", timeout=25)
    resp.raise_for_status()
    resultado = scrape_cartelera(resp.text, resp.url)
    Path("cartelera_filmax.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"OK: {len(resultado['en_cartelera'])} en cartelera, {len(resultado['proximos_estrenos'])} próximos.")

if __name__ == "__main__":
    main()
