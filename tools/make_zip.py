import json, os, shutil, urllib.request
SRC = os.path.expanduser(os.environ.get("MC_DIR", "~/mc-mods") + "/data/mods")
OUT = os.path.expanduser(os.environ.get("MC_DIR", "~/mc-mods") + "/pack-tlauncher")
UA = {"User-Agent": "daniel/mc-mods-pack (personal)"}
shutil.rmtree(OUT, ignore_errors=True)
for d in ("base/mods", "opcional/mods", "opcional/shaderpacks"):
    os.makedirs(f"{OUT}/{d}")

for n in os.listdir(SRC):
    if n.endswith(".jar") and not n.lower().startswith("chunky"):
        shutil.copy(f"{SRC}/{n}", f"{OUT}/base/mods/{n}")

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60)

EXTRAS = [("sodium", "base/mods", True), ("iris", "opcional/mods", True),
          ("distanthorizons", "opcional/mods", True),
          ("complementary-reimagined", "opcional/shaderpacks", False)]
for slug, dest, loader in EXTRAS:
    q = "?game_versions=%5B%221.21.1%22%5D" + ("&loaders=%5B%22neoforge%22%5D" if loader else "")
    vs = json.load(get(f"https://api.modrinth.com/v2/project/{slug}/version{q}"))
    vs = [v for v in vs if v["version_type"] == "release"] or vs
    f = next((x for x in vs[0]["files"] if x["primary"]), vs[0]["files"][0])
    with open(f"{OUT}/{dest}/{f['filename']}", "wb") as o:
        o.write(get(f["url"]).read())
    print("ok", dest, f["filename"])

shutil.make_archive(os.path.expanduser(os.environ.get("MC_DIR", "~/mc-mods") + "/Mods-TLauncher"), "zip", OUT)
print("Listo: ~/mc-mods/Mods-TLauncher.zip")
