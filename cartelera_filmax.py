#!/usr/bin/env python3
"""Parser exacto para la estructura de https://cinesfilmax.com/cartelera."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

CARTELERA_URL = "https://www.cinesfilmax.com/cartelera"

SPANISH_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
    "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
    "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12
}

KNOWN_FORMATS = ("4DX 3D", "4DX", "SCREENX", "VOSE", "VOSI", "DIGITAL", "3D", "BALLET")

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
            # Si estamos en diciembre y el pase es de enero/febrero/marzo, suma 1 año
            if not es_match.group(3) and now.month >= 10 and month <= 4:
                year += 1
            return f"{year:04d}-{month:02d}-{day:02d}"

    return None

def parse_metadata_block(text: str) -> dict[str, Any]:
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

def extract_version_from_text(txt: str, card: Tag) -> str:
    upper = txt.upper()
    for fmt in KNOWN_FORMATS:
        if re.search(rf"\b{re.escape(fmt)}\b", upper):
            return fmt
    # Si solo hay una categoría/versión disponible en esa película, la hereda
    filter_btns = [
        clean_text(b.get_text(" ")).upper()
        for b in card.find_all(["button", "label", "span", "a"])
        if clean_text(b.get_text(" ")).upper() in KNOWN_FORMATS
    ]
    unique_btns = list(dict.fromkeys(filter_btns))
    if len(unique_btns) == 1:
        return unique_btns[0]
    return ""

def parse_card_showtimes(card: Tag) -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen: set[tuple[str, str, str, str]] = set()
    current_date: str | None = None

    # Recorre encabezados de fecha y botones/enlaces de compra de entradas
    for el in card.find_all(["dt", "dd", "th", "td", "h5", "h6", "p", "div", "span", "a", "button"]):
        if el.find(["h3", "h4", "table", "ol", "ul"]):
            continue

        visible = clean_text(el.get_text(" "))
        if not visible or len(visible) > 120:
            continue

        has_time = re.search(r"\b([01]?\d|2[0-3]):[0-5]\d\b", visible)

        # 1) Detecta cambio de fecha
        if not has_time:
            maybe_date = parse_date_to_iso(visible)
            if maybe_date:
                current_date = maybe_date
            continue

        # 2) Para horas, solo procesa etiquetas interactivas (<a> o <button>) o sin hijos
        if el.name not in ("a", "button") and el.find(["a", "button", "span"]):
            continue

        if current_date and has_time:
            hours = re.findall(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", visible)
            if len(hours) == 1:
                hh, mm = hours[0]
                hour_str = f"{int(hh):02d}:{mm}"
                aria = clean_text(el.get("aria-label") or el.get("title") or "")
                combined = f"{visible} {aria}".strip()
                agotadas = "AGOTADAS" in combined.upper()
                version = extract_version_from_text(combined, card)

                key = (current_date, hour_str, version, str(agotadas))
                if key not in seen:
                    seen.add(key)
                    session_obj: dict[str, str] = {"hora": hour_str}
                    if version:
                        session_obj["version"] = version
                    if agotadas:
                        session_obj["estado"] = "AGOTADAS"
                    grouped[current_date].append(session_obj)

    # Limpieza extra: si para una misma hora existe entrada con versión y otra vacía, elimina la vacía
    cleaned: dict[str, list[dict[str, str]]] = {}
    for date_iso in sorted(grouped.keys()):
        sessions = grouped[date_iso]
        hours_with_version = {s["hora"] for s in sessions if s.get("version")}
        filtered = [
            s for s in sessions
            if s.get("version") or s["hora"] not in hours_with_version
        ]
        cleaned[date_iso] = filtered

    return cleaned

def extract_sinopsis(card: Tag, h3: Tag) -> str:
    """Recoge todo el texto descriptivo situado entre el <h3> y el <h4> ('Comprar entradas')."""
    parts: list[str] = []
    h4 = card.find("h4")
    for el in h3.find_all_next(["p", "div"]):
        if h4 and el in h4.find_all_next():
            break
        if el == h4 or el.find(["h3", "h4", "img", "table", "ol", "ul"]):
            continue
        txt = clean_text(el.get_text(" "))
        if txt and txt not in parts and not txt.startswith(("ESTRENO", "NO HAY ENTRADAS")):
            parts.append(txt)
    return " ".join(parts)

def extract_media_from_imdb(card: Tag, caratula: str) -> dict[str, str]:
    """Extrae el atributo imdbid desde .movie-actions (o sus hijos) y genera trailer y fanart."""
    imdb_id = ""

    # 1) Revisa el propio contenedor .movie-actions y sus elementos internos
    actions = card.find(class_="movie-actions")
    candidates = [actions] + list(actions.find_all(True)) if actions else list(card.find_all(True))

    for el in candidates:
        if not el:
            continue
        raw_id = str(el.get("imdbid") or el.get("data-imdbid") or "").strip()
        if raw_id:
            imdb_id = raw_id if raw_id.startswith("tt") else f"tt{raw_id}"
            break

    # 2) Respaldo: busca el patrón ttXXXXXXX en cualquier texto/atributo de la tarjeta o carátula
    if not imdb_id:
        match = re.search(r"\b(tt\d{7,9})\b", f"{caratula} {card}")
        if match:
            imdb_id = match.group(1)

    if not imdb_id:
        return {"imdb_id": "", "trailer": "", "fanart": ""}

    base_bizcochito = "https://www.bizcochito.es/Films"
    return {
        "imdb_id": imdb_id,
        "trailer": f"{base_bizcochito}/Trailer/{imdb_id}.mp4",
        "fanart": f"{base_bizcochito}/Gallery01/{imdb_id}.webp"
    }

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

        # Sube hasta encontrar el <li> o contenedor de tarjeta que incluye tanto la <img> como "ESTRENO"
        card = None
        curr = h3.parent
        for _ in range(7):
            if not curr or curr.name in ("body", "main", "section"):
                break
            if len(curr.find_all("h3")) == 1 and "ESTRENO" in curr.get_text(" ") and curr.find("img"):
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

        media = extract_media_from_imdb(card, caratula)

        info_link = card.find("a", string=re.compile(r"Más información", re.I))
        url_ficha = urljoin(base_url, info_link["href"]) if info_link and info_link.get("href") else base_url

        sinopsis = extract_sinopsis(card, h3)
        meta = parse_metadata_block(clean_text(card.get_text(" ")))
        horarios = parse_card_showtimes(card)

        item = {
            "titulo": titulo,
            "url": url_ficha,
            "caratula": caratula,
            **media,
            "sinopsis": sinopsis,
            **meta,
            "horarios": horarios
        }

        if horarios:
            en_cartelera.append(item)
        else:
            proximos_estrenos.append(item)

    return {
        "en_cartelera": en_cartelera,
        "proximos_estrenos": proximos_estrenos
    }
