#!/bin/bash
# Descarga los mods que no estan en Modrinth (Neo Tinkers y Neo Mantle, ports a NeoForge 1.21.1)
# a la carpeta mods-extra del servidor. Toma la ultima version estable publicada en GitHub.
set -e
DESTINO="${1:-$HOME/mc-mods/mods-extra}"
mkdir -p "$DESTINO" && cd "$DESTINO"
for repo in vancevoj/neotinkers vancevoj/neomantle; do
  url=$(curl -s "https://api.github.com/repos/$repo/releases" | python3 -c "
import sys, json
for r in json.load(sys.stdin):
    if r['prerelease'] or 'exp' in r['tag_name'] or 'dev' in r['tag_name']: continue
    for a in r['assets']:
        n = a['name']
        if n.endswith('.jar') and '1.21.1' in n and 'sources' not in n:
            print(a['browser_download_url']); sys.exit()")
  echo "$repo -> $url"
  curl -sLO "$url"
done
ls -1 "$DESTINO"
