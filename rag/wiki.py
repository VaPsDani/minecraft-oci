"""Descarga paginas de wikis no oficiales (Cataclysm y Mowzie's Mobs) y guarda su texto en
/rag/wiki_cache.json para que la ingesta lo use. Recorre solo las secciones de esos mods,
con una pausa entre paginas para no cargar al sitio."""
import json
import re
import sys
import time
from urllib.parse import urljoin, urldefrag

import requests
from bs4 import BeautifulSoup

BASE = "https://www.minecraft-guides.com"
FUENTES = {  # prefijo de URL -> mod
    f"{BASE}/wiki/cataclysm/": "L_Ender's Cataclysm",
    f"{BASE}/mod/cataclysm/wiki/": "L_Ender's Cataclysm",
    f"{BASE}/mod/mowzies-mobs/wiki/": "Mowzie's Mobs",
    f"{BASE}/wiki/mowzies-mobs/": "Mowzie's Mobs",
}
SEMILLAS = [f"{BASE}/wiki/cataclysm/", f"{BASE}/mod/cataclysm/wiki/", f"{BASE}/mod/mowzies-mobs/wiki/"]
MAX_PAGINAS = int(sys.argv[1]) if len(sys.argv) > 1 else 250
UA = {"User-Agent": "daniel/mc-rag (bot privado de un servidor de Minecraft)"}
SALIDA = "/rag/wiki_cache.json"


def mod_de(url):
    return next((m for p, m in FUENTES.items() if url.startswith(p)), None)


def contenido_principal(soup):
    """Elige el bloque con mas texto en parrafos (el articulo), sin menus ni barras laterales."""
    for t in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        t.decompose()
    candidatos = soup.find_all(["article", "main"]) + soup.find_all(
        "div", class_=re.compile(r"entry-content|post-content|doc-content|article|content", re.I))
    if not candidatos:
        return soup.body or soup
    return max(candidatos, key=lambda c: sum(len(p.get_text(" ", strip=True)) for p in c.find_all("p")))


def texto_de(bloque):
    """Convierte el articulo en texto con parrafos, titulos, listas y tablas (como 'drops')."""
    partes, vistos = [], set()
    for el in bloque.find_all(["h1", "h2", "h3", "h4", "p", "li", "tr"]):
        if el.name == "tr":
            t = " | ".join(c.get_text(" ", strip=True) for c in el.find_all(["td", "th"]))
        else:
            if el.find_parent("tr"):
                continue
            t = el.get_text(" ", strip=True)
        t = re.sub(r"\s+", " ", t).strip()
        if len(t) < 3 or t in vistos or re.fullmatch(r"(contents|estimated reading:.*|view details)", t, re.I):
            continue
        vistos.add(t)
        partes.append(t)
    return "\n\n".join(partes)


def main():
    pendientes, visitadas, paginas = list(SEMILLAS), set(), []
    while pendientes and len(visitadas) < MAX_PAGINAS:
        url = pendientes.pop(0)
        if url in visitadas:
            continue
        visitadas.add(url)
        try:
            r = requests.get(url, headers=UA, timeout=30)
        except requests.RequestException as e:
            print(f"  error {url}: {e}")
            continue
        if r.status_code != 200 or "text/html" not in r.headers.get("content-type", ""):
            print(f"  ({r.status_code}) {url}")
            continue
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):  # enlaces a otras paginas de las mismas wikis
            destino = urldefrag(urljoin(url, a["href"]))[0]
            if not destino.endswith("/"):
                destino += "/"
            if mod_de(destino) and destino not in visitadas and destino not in pendientes:
                pendientes.append(destino)
        titulo = (soup.find("h1") or soup.title or soup).get_text(" ", strip=True)
        texto = texto_de(contenido_principal(soup))
        if len(texto) > 200:
            paginas.append({"mod": mod_de(url), "url": url, "titulo": titulo, "texto": texto})
            print(f"  ok  {len(texto):6} car.  {url[len(BASE):]}")
        time.sleep(1)  # cortesia con el sitio
    json.dump(paginas, open(SALIDA, "w"), ensure_ascii=False, indent=1)
    print(f"\n{len(paginas)} paginas guardadas en {SALIDA} ({len(visitadas)} visitadas)")


if __name__ == "__main__":
    main()
