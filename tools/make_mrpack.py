#!/usr/bin/env python3
import hashlib, json, os, sys, urllib.parse, urllib.request, zipfile

MODS_DIR = os.path.expanduser(os.environ.get("MC_DIR", "~/mc-mods") + "/data/mods")
OUT = os.path.expanduser(os.environ.get("MC_DIR", "~/mc-mods") + "/ModsServer-1.1.0.mrpack")
API = "https://api.modrinth.com/v2"
UA = {"User-Agent": "daniel/mc-mods-pack (personal)"}
SERVER_ONLY = {"chunky"}
CLIENT_EXTRAS = [
    ("sodium", "mods", False),
    ("iris", "mods", True),
    ("distanthorizons", "mods", True),
    ("complementary-reimagined", "shaderpacks", True),
]

def api(path, data=None):
    req = urllib.request.Request(API + path, headers=dict(UA, **({"Content-Type": "application/json"} if data else {})),
                                 data=json.dumps(data).encode() if data else None)
    return json.load(urllib.request.urlopen(req, timeout=30))

def entry(f, folder, client, server):
    return {"path": f"{folder}/{f['filename']}", "hashes": {"sha1": f["hashes"]["sha1"], "sha512": f["hashes"]["sha512"]},
            "env": {"client": client, "server": server}, "downloads": [f["url"]], "fileSize": f["size"]}

jars = {}
for n in sorted(os.listdir(MODS_DIR)):
    if n.endswith(".jar"):
        p = os.path.join(MODS_DIR, n)
        jars[hashlib.sha1(open(p, "rb").read()).hexdigest()] = (n, p)

found = api("/version_files", {"hashes": list(jars), "algorithm": "sha1"})
proj_ids = list({v["project_id"] for v in found.values()})
slugs = {p["id"]: p["slug"] for p in api("/projects?ids=" + urllib.parse.quote(json.dumps(proj_ids)))}

files, overrides = [], []
for sha1, (name, path) in jars.items():
    v = found.get(sha1)
    if not v:
        overrides.append((name, path)); print("override  ", name); continue
    f = next(x for x in v["files"] if x["hashes"]["sha1"] == sha1)
    slug = slugs.get(v["project_id"], "?")
    files.append(entry(f, "mods", "unsupported" if slug in SERVER_ONLY else "required", "required"))
    print("modrinth  ", name, "(cliente NO)" if slug in SERVER_ONLY else "")

for slug, folder, optional in CLIENT_EXTRAS:
    q = '?game_versions=%5B%221.21.1%22%5D' + ('' if folder == "shaderpacks" else '&loaders=%5B%22neoforge%22%5D')
    vs = [v for v in api(f"/project/{slug}/version{q}") if v["version_type"] == "release"] or api(f"/project/{slug}/version{q}")
    if not vs:
        print("SIN VERSION", slug); continue
    f = next((x for x in vs[0]["files"] if x["primary"]), vs[0]["files"][0])
    files.append(entry(f, folder, "optional" if optional else "required", "unsupported"))
    print("cliente   ", f["filename"], "(opcional)" if optional else "")

neo = sorted(os.listdir(os.path.expanduser(os.environ.get("MC_DIR", "~/mc-mods") + "/data/libraries/net/neoforged/neoforge")))[-1]
index = {"formatVersion": 1, "game": "minecraft", "versionId": "1.1.0", "name": "Servidor con mods",
         "summary": "NeoForge 1.21.1", "files": files, "dependencies": {"minecraft": "1.21.1", "neoforge": neo}}

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("modrinth.index.json", json.dumps(index, indent=2))
    for name, path in overrides:
        z.write(path, f"client-overrides/mods/{name}")
print(f"\nNeoForge {neo}. Listo: {OUT} ({os.path.getsize(OUT)//1024} KB)")
