from curl_cffi import requests as cffi_requests
from pathlib import Path
import json
from cartelera_filmax import scrape_cartelera, CARTELERA_URL

def main() -> None:
    resp = cffi_requests.get(CARTELERA_URL, impersonate="chrome", timeout=25)
    resp.raise_for_status()
    
    # Guarda el HTML crudo descargado para inspeccionar su estructura real
    Path("debug_cartelera.html").write_text(resp.text, encoding="utf-8")
    
    resultado = scrape_cartelera(resp.text, resp.url)
    Path("cartelera_filmax.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"HTML bytes: {len(resp.text)} | Cartelera: {len(resultado['en_cartelera'])}")

if __name__ == "__main__":
    main()
