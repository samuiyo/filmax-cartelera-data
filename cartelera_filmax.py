#!/usr/bin/env python3
"""Scraper de una sola petición para https://cinesfilmax.com."""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
import ssl
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag
import requests
from requests.adapters import HTTPAdapter

CARTELERA_URL = "https://cinesfilmax.com"

SPANISH_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
    "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
    "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}

class BrowserTLSAdapter(HTTPAdapter):
    """Fuerza cifrados TLS de navegador usando solo librerías nativas de Python."""

    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
        ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20:DHE+AESGCM:DHE+CHACHA20:!aNULL:!MD5:!DSS")
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)

def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()

def split_people(raw: str) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"\s*(?:,|;|/|\sy\s)\s*", clean_text(raw))
    return list(dict.fromkeys(p for p in parts if p))

def parse_date_to_iso(raw: str) -> str | None:
    text = clean_text(raw).lower()
    if not text:
        return None

    slash_match = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", text)
    if slash_match:
        d, m, y = map(int, slash_match.groups())
        return f"{y:04d}-{m:02d}-{d:02d}"

    es_match = re.search(r"\b(\d{1,2})\s+de\s+([a-záéíóú]+)(?:\s+de\s+(20\d{2}))?\b", text)
    if es_match:
        day = int(es_match.group(1))
        month = SPANISH_MONTHS.get(es_match.group(2))
        if month:
            now = datetime.now()
            year = int(es_match.group(3)) if es_match.group(3) else now.year
            if not es_match.group(3) and (month, day) < (now.month - 1, 1):
                year += 1
            return f"{year:04d}-{month:02d}-{day:02d}"

    return None

def parse_metadata_block(text: str) -> dict[str, Any]:
    """Extrae ESTRENO, AÑO, DURACIÓN, DIRECCIÓN, GÉNERO y REPARTO del texto de la ficha."""
    patterns = {
        "fecha_estreno": r"ESTRENO\s+(.+?)(?=\s+(?:AÑO|DURACIÓN|DIRECCIÓN|MÚSICA|LIBRETO|GÉNERO|REPARTO|Valorar|$))",
        "anio": r"AÑO\s+(\d{4})",
        "duracion": r"DURACIÓN\s+(.+?)(?=\s+(?:DIRECCIÓN|MÚSICA|LIBRETO|GÉNERO|REPARTO|Valorar|$))",
        "directores": r"DIRECCIÓN\s+(.+?)(?=\s+(?:MÚSICA|LIBRETO|DIRECTOR|GÉNERO|REPARTO|Valorar|$))",
        "genero": r"GÉNERO\s+(.+?)(?=\s+(?:REPARTO|Valorar|$))",
        "actores": r"REPARTO\s+(.+?)(?=\s+(?:Valorar|Más información|$))",
    }
    meta: dict[str, Any] = {}
    for key, pat in patterns.items():
        m = re.search(pat, text)
        meta[key] = clean_text(m.group(1)) if m else ""

    meta["fecha_estreno"] = parse_date_to_iso(meta["fecha_estreno"]) or meta["fecha_estreno"]
    meta["directores"] = split_people(meta["directores"])
    meta["actores"] = split_people(meta["actores"])
    return meta

def parse_card_showtimes(card: Tag) -> dict[str, list[dict[str, str]]]:
    """Extrae los horarios agrupados por fecha dentro de la tarjeta de una película."""
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen: set[tuple[str, str, str]] = set()
    current_date: str | None = None

    for el in card.find_all(["h5", "h6", "dt", "dd", "li", "tr", "div", "span", "p", "button", "a"]):
        if el.find(["h3", "h4"]):
            continue
        txt = clean_text(el.get_text(" "))
        if not txt or len(txt) > 140:
            continue

        maybe_date = parse_date_to_iso(txt)
        if maybe_date and not re.search(r"\b([01]?\d|2[0-3]):[0-5]\d\b", txt):
            current_date = maybe_date
            continue

        if current_date:
            hours = re.findall(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", txt)
            if len(hours) == 1:
                hh, mm = hours[0]
                hour_str = f"{int(hh):02d}:{mm}"
                agotadas = "AGOTADAS" in txt.upper()
                detail = "AGOTADAS" if agotadas else ""
                key = (current_date, hour_str, detail)
                if key not in seen:
                    seen.add(key)
                    item: dict[str, str] = {"hora": hour_str}
                    if detail:
                        item["estado"] = detail
                    grouped[current_date].append(item)

    return {d: grouped[d] for d in sorted(grouped.keys())}

def scrape_cartelera(html: str, base_url: str) -> dict[str, list[dict[str, Any]]]:
    soup = BeautifulSoup(html, "html.parser")
    en_cartelera: list[dict[str, Any]] = []
    proximos_estrenos: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for h3 in soup.find_all("h3"):
        titulo = clean_text(h3.get_text(" "))
        if not titulo or titulo.lower().startswith(("el formulario", "bregala", "ahazte")):
            continue
        if titulo in seen_titles:
            continue

        # Sube hasta 5 niveles desde el <h3> buscando el contenedor de la ficha completa
        card = None
        curr = h3.parent
        for _ in range(5):
            if not curr or curr.name in ("body", "main", "section"):
                break
            txt = curr.get_text(" ")
            # Si este bloque contiene los metadatos de la película pero NO otras películas (solo un h3)
            if ("ESTRENO" in txt or "DURACIÓN" in txt or "Comprar entradas" in txt) and len(curr.find_all("h3")) == 1:
                card = curr
                break
            curr = curr.parent

        if not card:
            continue

        seen_titles.add(titulo)

        img = card.find("img")
        caratula = ""
        if img:
            src = img.get("data-src") or img.get("src") or ""
            if src:
                caratula = urljoin(base_url, src)

        info_link = card.find("a", string=re.compile(r"Más información", re.I))
        if not info_link:
            info_link = card.find("a", href=True)
        url_ficha = urljoin(base_url, info_link["href"]) if info_link and info_link.get("href") else base_url

        sinopsis_parts: list[str] = []
        for p in card.find_all("p"):
            p_txt = clean_text(p.get_text(" "))
            if p_txt and not p_txt.startswith(("ESTRENO", "NO HAY ENTRADAS", "Comprar entradas")):
                sinopsis_parts.append(p_txt)
        sinopsis = " ".join(sinopsis_parts)

        full_text = clean_text(card.get_text(" "))
        meta = parse_metadata_block(full_text)
        horarios = parse_card_showtimes(card)

        item = {
            "titulo": titulo,
            "url": url_ficha,
            "caratula": caratula,
            "sinopsis": sinopsis,
            **meta,
            "horarios": horarios,
        }

        if horarios:
            en_cartelera.append(item)
        else:
            proximos_estrenos.append(item)

    return {
        "en_cartelera": en_cartelera,
        "proximos_estrenos": proximos_estrenos,
    }

def main() -> None:
    parser = argparse.ArgumentParser(description="Extrae cartelera y próximos estrenos en una sola petición")
    parser.add_argument("--url", default=CARTELERA_URL, help="URL de cartelera")
    parser.add_argument("--output", default="cartelera_filmax.json", help="Archivo JSON de salida")
    args = parser.parse_args()

    session = requests.Session()
    session.mount("https://", BrowserTLSAdapter())
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-ES,es;q=0.9",
        "Referer": "https://google.es",
    })

    session.get("https://cinesfilmax.com", timeout=20)
    session.headers.update({"Referer": "https://cinesfilmax.com"})
    resp = session.get(args.url, timeout=20)
    resp.raise_for_status()

    resultado = scrape_cartelera(resp.text, resp.url)
    out_path = Path(args.output)
    out_path.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"Guardadas {len(resultado['en_cartelera'])} películas en cartelera "
        f"y {len(resultado['proximos_estrenos'])} próximos estrenos en {out_path}"
    )

if __name__ == "__main__":
    main()
