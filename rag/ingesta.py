"""Ingesta del RAG v2: libros y descripciones de los mods + Modrinth + guia
-> fragmentos -> embeddings -> Autonomous Database.
Con VISTA_PREVIA=1 solo muestra que encontraria, sin gastar en embeddings."""
import array
import glob
import html
import json
import os
import re
import zipfile

import oci
import oracledb
import requests

COMPARTMENT = os.environ.get("COMPARTMENT_OCID", "")
WALLET = "/rag/wallet"
MODS_DIR = "/mods"
ENDPOINT = "https://inference.generativeai.us-ashburn-1.oci.oraclecloud.com"
EMBED_MODEL = "cohere.embed-v4.0"
UA = {"User-Agent": "daniel/mc-rag (personal)"}
IDIOMAS = ["es_es", "es_mx", "en_us"]  # orden de preferencia

# Mods con contenido en Modrinth (descripcion general)
MODRINTH = ["tinkers-construct", "evilcraft", "l_enders-cataclysm", "mowzies-mobs",
            "when-dungeons-arise", "yungs-better-end-island", "relics-mod", "artifacts",
            "waystones", "security-craft", "lootr", "jei", "jade"]

# Archivos .jar de los que se leen textos de idioma (los demas son interfaz o librerias)
JARS_TEXTO = {"NeoTinkers": "Tinkers' Construct", "SecurityCraft": "SecurityCraft",
              "artifacts": "Artifacts", "evilcraft": "EvilCraft", "relics": "Relics",
              "Cataclysm": "L_Ender's Cataclysm", "mowziesmobs": "Mowzie's Mobs",
              "waystones": "Waystones", "lootr": "Lootr", "DungeonsArise": "When Dungeons Arise",
              "BetterEndIsland": "YUNG's Better End Island"}
CLAVE_DESCRIPTIVA = re.compile(r"desc|tooltip|info|lore|ability|page|text|hint|guide", re.I)

GUIA = """Guia del servidor con mods (Minecraft 1.21.1 con NeoForge).
La IP del servidor es {ip}. El servidor se enciende escribiendo /prender-mods en el Discord y tarda 2 o 3 minutos en arrancar. Se apaga solo cuando pasa 15 minutos sin jugadores. Tambien se puede apagar con /apagar-mods.

Para jugar se usa TLauncher con NeoForge 21.1.268. Los mods se descargan en un zip y los archivos .jar de base/mods se copian a la carpeta mods. Los shaders (Iris y Complementary) y Distant Horizons son opcionales. Se recomienda asignar entre 6 y 8 GB de memoria.

Mods de aventura y jefes: L_Ender's Cataclysm, Mowzie's Mobs, When Dungeons Arise y YUNG's Better End Island. Mods de equipo: Tinkers' Construct, Relics, Artifacts y EvilCraft. Utilidades: Waystones para teletransportarse, SecurityCraft para proteger bases y Lootr, que da a cada jugador su propio botin en los cofres. JEI muestra las recetas (tecla R sobre un objeto para ver como se fabrica y U para ver para que sirve). Jade muestra que bloque o criatura estas mirando. Para preguntarle algo al bot se escribe !Tincopa seguido de la pregunta."""


GUIA = GUIA.format(ip=os.environ.get("SERVER_IP", "la que se comparte en el Discord"))


def limpiar(txt):
    """Quita lo que no es texto util: HTML, imagenes, enlaces, codigos de color y formato."""
    txt = html.unescape(txt)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", txt)
    txt = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", txt)
    txt = re.sub(r"https?://\S+", "", txt)
    txt = re.sub(r"§.", "", txt)
    txt = re.sub(r"&[0-9a-fk-or]", "", txt)                       # colores de Minecraft
    txt = re.sub(r"%(\d+\$)?[sd]", "X", txt)            # marcadores como %s o %1$s
    txt = re.sub(r"[*_`>#|]+", " ", txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n\n", txt)
    return txt.strip()


def fragmentar(texto, max_chars=1200, solape=200):
    """Junta parrafos hasta ~1200 caracteres. Cada fragmento nuevo repite el final
    del anterior (solape), cortando en un espacio para no partir palabras."""
    parrafos = []
    for p in texto.split("\n\n"):
        p = p.strip()
        if len(p) < 25:
            continue
        while len(p) > max_chars:
            corte = p.rfind(" ", 0, max_chars)
            corte = corte if corte > max_chars // 2 else max_chars
            parrafos.append(p[:corte])
            p = p[corte:].strip()
        parrafos.append(p)
    fragmentos, actual = [], ""
    for p in parrafos:
        if actual and len(actual) + len(p) + 2 > max_chars:
            fragmentos.append(actual)
            cola = actual[-solape:]
            cola = cola[cola.find(" ") + 1:] if " " in cola else cola
            actual = cola + "\n\n" + p
        else:
            actual = (actual + "\n\n" + p).strip()
    if actual:
        fragmentos.append(actual)
    return fragmentos


def humanizar(clave):
    partes = [p for p in clave.split(".") if p not in ("item", "block", "tooltip", "desc", "description",
                                                       "info", "entity", "effect", "lore", "text")]
    return " ".join(partes[1:] if len(partes) > 1 else partes).replace("_", " ")


def textos_de_idioma(z, nombres):
    """Lee los archivos de idioma y agrupa las descripciones por objeto: cada objeto es un
    documento propio ('Bota anfibia: Aletas..., Branquias...'). Se genera en espanol (si hay)
    y en ingles, para que funcionen preguntas con terminos en cualquiera de los dos."""
    langs = {}
    for n in nombres:
        m = re.search(r"assets/[^/]+/lang/(\w+)\.json$", n)
        if m and m.group(1) in IDIOMAS:
            try:
                langs.setdefault(m.group(1), {}).update(json.loads(z.read(n)))
            except Exception:
                pass
    if "en_us" not in langs:
        return []
    def valor(clave, orden):
        for idi in orden:
            v = langs.get(idi, {}).get(clave)
            if isinstance(v, str) and v.strip():
                return v
        return None
    grupos = {}
    for clave, v in langs["en_us"].items():
        if isinstance(v, str) and len(v) >= 40 and CLAVE_DESCRIPTIVA.search(clave):
            segs = clave.split(".")
            grupos.setdefault(segs[2] if len(segs) > 2 else segs[-1], []).append(clave)
    esp = next((i for i in ("es_es", "es_mx") if i in langs), None)
    ordenes = ([[esp, "en_us"]] if esp else []) + [["en_us"]]
    docs, vistos = [], set()
    for orden in ordenes:
        for ent, claves in grupos.items():
            ns = claves[0].split(".")[1] if claves[0].count(".") >= 1 else ""
            titulo = next((t for t in (valor(f"{p}.{ns}.{ent}", orden) for p in ("item", "block", "entity", "effect"))
                           if t and len(t) < 60), ent.replace("_", " "))
            lineas = []
            for c in claves:
                partes, nombre = c.split("."), None
                for i in range(len(partes) - 1, 1, -1):
                    nombre = valor(".".join(partes[:i]), orden)
                    if nombre and len(nombre) < 60:
                        break
                    nombre = None
                lineas.append(f"{nombre or humanizar(c)}: {valor(c, orden)}")
            texto = "\n".join(lineas)
            if texto not in vistos:  # si no hay traduccion, no se repite el texto en ingles
                vistos.add(texto)
                docs.append((titulo, orden[0], texto))
    return docs


def strings_utiles(o, acc):
    """Junta los textos legibles de un JSON de libro (ignora ids, rutas y numeros)."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("type", "id", "item", "image", "icon", "file", "link", "name_key", "recipe"):
                continue
            strings_utiles(v, acc)
    elif isinstance(o, list):
        for v in o:
            strings_utiles(v, acc)
    elif isinstance(o, str):
        s = o.strip()
        if len(s) > 3 and " " in s and not re.match(r"^[a-z0-9_.:/-]+$", s):
            acc.append(s)


def textos_de_libros(z, nombres, modulo):
    """Libros dentro del juego (por ejemplo los de Tinkers): una pagina por documento,
    en espanol (si hay) y en ingles."""
    paginas = {}
    for n in nombres:
        if not (re.search(r"/(book|books|guide)/", n) and n.endswith(".json")):
            continue
        segs = n.split("/")
        idi = next((s for s in segs if re.fullmatch(r"[a-z]{2}_[a-z]{2}", s)), None)
        if idi and idi not in IDIOMAS:
            continue
        clave = "/".join("{L}" if s == idi else s for s in segs)
        paginas.setdefault(clave, {})[idi or "-"] = n
    docs = []
    for clave, por_idi in sorted(paginas.items()):
        esp = next((i for i in ("es_es", "es_mx") if i in por_idi), None)
        elegidos = ([esp] if esp else []) + [i for i in ("en_us", "-") if i in por_idi]
        m = re.search(r"/book/([^/]+)/", clave)
        libro = m.group(1).replace("_", " ") if m else "libro"
        pagina = os.path.splitext(clave.split("/")[-1])[0].replace("_", " ")
        for idi in elegidos:
            try:
                acc = []
                strings_utiles(json.loads(z.read(por_idi[idi])), acc)
            except Exception:
                continue
            texto = "\n\n".join(acc)
            if len(texto) > 40:
                docs.append((modulo, f"libro {libro}: {pagina} ({idi})",
                             f"Libro {libro}, pagina {pagina}.\n\n{texto}"))
    return docs


def documentos():
    """Devuelve (mod, fuente, texto) de cada documento."""
    docs = [("Servidor", "guia del servidor", GUIA)]
    for jar in sorted(glob.glob(f"{MODS_DIR}/*.jar")):
        nombre = next((v for k, v in JARS_TEXTO.items() if k.lower() in os.path.basename(jar).lower()), None)
        if not nombre:
            continue
        z = zipfile.ZipFile(jar)
        nombres = z.namelist()
        docs += textos_de_libros(z, nombres, nombre)
        for titulo, idi, texto in textos_de_idioma(z, nombres):
            docs.append((nombre, f"descripcion: {titulo} ({idi})", f"{titulo}\n{texto}"))
    if os.path.exists("/rag/wiki_cache.json"):
        for pg in json.load(open("/rag/wiki_cache.json")):
            docs.append((pg["mod"], pg["url"][:500], f"{pg['titulo']} (wiki)\n\n{pg['texto']}"))
    for slug in MODRINTH:
        r = requests.get(f"https://api.modrinth.com/v2/project/{slug}", headers=UA, timeout=30)
        if r.status_code == 200:
            p = r.json()
            docs.append((p["title"], f"https://modrinth.com/mod/{slug}",
                         f"{p['title']}: {p['description']}\n\n{p.get('body') or ''}"))
    return docs


def embeddings(client, textos, tipo):
    """Convierte textos en vectores, de a 96 por llamada (limite del modelo)."""
    vectores = []
    for i in range(0, len(textos), 96):
        det = oci.generative_ai_inference.models.EmbedTextDetails(
            inputs=textos[i:i + 96],
            serving_mode=oci.generative_ai_inference.models.OnDemandServingMode(model_id=EMBED_MODEL),
            compartment_id=COMPARTMENT, input_type=tipo, truncate="END")
        vectores += client.embed_text(det).data.embeddings
        print(f"   {min(i + 96, len(textos))}/{len(textos)}", end="\r")
    print()
    return vectores


def alias_low():
    tns = open(f"{WALLET}/tnsnames.ora").read()
    return next(a for a in re.findall(r"^(\w+)\s*=", tns, re.M) if a.endswith("_low"))


def main():
    print("1) Leyendo documentacion...")
    filas, por_mod = [], {}
    for mod, fuente, texto in documentos():
        frags = fragmentar(limpiar(texto))
        por_mod[mod] = por_mod.get(mod, 0) + len(frags)
        filas += [(mod, fuente[:500], f"Mod: {mod}\n{f}") for f in frags]
    for mod, n in sorted(por_mod.items(), key=lambda x: -x[1]):
        print(f"  {mod}: {n} fragmentos")
    print(f"  TOTAL: {len(filas)} fragmentos")

    if os.environ.get("VISTA_PREVIA"):
        import random
        random.seed(1)
        for mod, fuente, txt in random.sample(filas, min(4, len(filas))):
            print(f"\n   --- [{fuente}]\n{txt[:400]}")
        for mod, fuente, txt in filas:
            if "smeltery" in txt.lower() or "fundici" in txt.lower():
                print(f"\n   --- ejemplo smeltery [{fuente}]\n{txt[:500]}")
                break
        print("\n(Vista previa: no se calcularon embeddings ni se guardo nada.)")
        return

    signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
    genai = oci.generative_ai_inference.GenerativeAiInferenceClient(
        config={}, signer=signer, service_endpoint=ENDPOINT,
        retry_strategy=oci.retry.DEFAULT_RETRY_STRATEGY)

    print(f"\n2) Calculando {len(filas)} embeddings con {EMBED_MODEL}...")
    vecs = embeddings(genai, [f[2] for f in filas], "SEARCH_DOCUMENT")

    print("3) Guardando en la base de datos...")
    con = oracledb.connect(user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
                           dsn=alias_low(), config_dir=WALLET, wallet_location=WALLET,
                           wallet_password=os.environ["WALLET_PASSWORD"])
    cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS mod_docs (
                     id NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                     mod_name VARCHAR2(200), source VARCHAR2(500),
                     chunk CLOB, embedding VECTOR(%d, FLOAT32))""" % len(vecs[0]))
    cur.execute("TRUNCATE TABLE mod_docs")
    for i in range(0, len(filas), 500):
        cur.executemany("INSERT INTO mod_docs (mod_name, source, chunk, embedding) VALUES (:1, :2, :3, :4)",
                        [(m, s, c, array.array("f", v)) for (m, s, c), v in zip(filas[i:i + 500], vecs[i:i + 500])])
    con.commit()
    print(f"   {len(filas)} filas guardadas en MOD_DOCS")

    print("\n4) Prueba de busqueda:")
    for pregunta in ["como hago una smeltery", "para que sirven las aletas", "como invoco al ignis",
                     "como protejo mi base con contrasena"]:
        q = array.array("f", embeddings(genai, [pregunta], "SEARCH_QUERY")[0])
        cur.execute("""SELECT mod_name, source, VECTOR_DISTANCE(embedding, :q, COSINE) d
                       FROM mod_docs ORDER BY d FETCH FIRST 3 ROWS ONLY""", q=q)
        print(f"   '{pregunta}'")
        for mod, fuente, d in cur:
            print(f"     {d:.3f}  [{mod}] {fuente[:70]}")
    con.close()


if __name__ == "__main__":
    main()
