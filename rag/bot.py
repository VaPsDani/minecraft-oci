"""Tincopa: bot RAG del chat de Minecraft. Escucha '!Tincopa <pregunta>' en el log."""
import array
import json
import os
import re
import time

import anthropic
import oci
import oracledb
from mcrcon import MCRcon

LOG = "/data/logs/latest.log"
WALLET = "/rag/wallet"
COMPARTMENT = os.environ["COMPARTMENT_OCID"]
ENDPOINT = "https://inference.generativeai.us-ashburn-1.oci.oraclecloud.com"
EMBED_MODEL = "cohere.embed-v4.0"
CHAT_MODEL = os.environ.get("CHAT_MODEL", "claude-haiku-5-5")
TOP_K = 4               # cuantos fragmentos se le pasan a Gemini
MAX_DISTANCIA = 0.80    # si el mejor fragmento esta mas lejos, no hay info suficiente
COOLDOWN = 15           # segundos entre preguntas del mismo jugador
PATRON = re.compile(r"<(\w+)> !tincopa\s+(.+)$", re.I)

SISTEMA = ("Eres Tincopa, el asistente del servidor de Minecraft con mods. Responde en espanol, "
           "en maximo 3 frases cortas, usando SOLO la informacion de los fragmentos que te doy. "
           "Si los fragmentos no contienen la respuesta, responde exactamente: "
           "'No tengo esa informacion todavia.' No inventes recetas, numeros ni nombres.")

signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
genai = oci.generative_ai_inference.GenerativeAiInferenceClient(
    config={}, signer=signer, service_endpoint=ENDPOINT, retry_strategy=oci.retry.DEFAULT_RETRY_STRATEGY)
M = oci.generative_ai_inference.models
con = None
claude = anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno


def conectar():
    global con
    tns = open(f"{WALLET}/tnsnames.ora").read()
    alias = next(a for a in re.findall(r"^(\w+)\s*=", tns, re.M) if a.endswith("_low"))
    con = oracledb.connect(user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"], dsn=alias,
                           config_dir=WALLET, wallet_location=WALLET,
                           wallet_password=os.environ["WALLET_PASSWORD"])


def buscar(pregunta):
    """R de RAG: vector de la pregunta y los fragmentos mas cercanos."""
    det = M.EmbedTextDetails(inputs=[pregunta], serving_mode=M.OnDemandServingMode(model_id=EMBED_MODEL),
                             compartment_id=COMPARTMENT, input_type="SEARCH_QUERY", truncate="END")
    q = array.array("f", genai.embed_text(det).data.embeddings[0])
    if con is None:
        conectar()
    try:
        cur = con.cursor()
    except Exception:
        conectar()
        cur = con.cursor()
    cur.execute("""SELECT mod_name, chunk, VECTOR_DISTANCE(embedding, :q, COSINE) d
                   FROM mod_docs ORDER BY d FETCH FIRST :k ROWS ONLY""", q=q, k=TOP_K)
    return [(m, c.read() if hasattr(c, "read") else c, d) for m, c, d in cur]


def generar(jugador, pregunta, fragmentos):
    """A y G de RAG: se arma el prompt con los fragmentos y Claude responde."""
    contexto = "\n\n".join(f"[{i + 1}] ({m})\n{c}" for i, (m, c, _) in enumerate(fragmentos))
    r = claude.messages.create(
        model=CHAT_MODEL, max_tokens=1500, system=SISTEMA,
        messages=[{"role": "user", "content": f"Fragmentos:\n{contexto}\n\nPregunta de {jugador}: {pregunta}"}])
    print(f"    tokens: entrada {r.usage.input_tokens}, salida {r.usage.output_tokens}, fin: {r.stop_reason}")
    return "".join(b.text for b in r.content if b.type == "text").strip()


def decir(texto, color="aqua"):
    """Manda texto al chat del juego por RCON, en lineas de hasta ~200 caracteres."""
    texto = re.sub(r"[*_`#]", "", texto).replace("\n", " ")
    lineas, actual = [], ""
    for palabra in texto.split():
        if len(actual) + len(palabra) > 200:
            lineas.append(actual)
            actual = ""
        actual = f"{actual} {palabra}".strip()
    lineas.append(actual)
    with MCRcon("localhost", os.environ["RCON_PASSWORD"], port=int(os.environ.get("RCON_PORT", "25575")),
                timeout=10) as m:
        for i, l in enumerate(lineas[:5]):
            msg = [{"text": "[Tincopa] " if i == 0 else "", "color": "gold"}, {"text": l, "color": color}]
            m.command("tellraw @a " + json.dumps(msg, ensure_ascii=False))


def responder(jugador, pregunta):
    print(f"[?] {jugador}: {pregunta}")
    decir("Buscando...", "gray")
    frags = buscar(pregunta)
    for m, _, d in frags:
        print(f"    {d:.3f} {m}")
    if not frags or frags[0][2] > MAX_DISTANCIA:
        decir("No tengo esa informacion todavia.")
        return
    respuesta = generar(jugador, pregunta, frags) or "No tengo esa informacion todavia."
    print(f"[!] {respuesta}")
    decir(respuesta)


def seguir_log():
    ultimo = {}
    f, inodo = None, None
    while True:
        try:
            st = os.stat(LOG)
        except FileNotFoundError:
            time.sleep(2)
            continue
        if st.st_ino != inodo:  # el log rota cada dia o al reiniciar el servidor
            if f:
                f.close()
            f = open(LOG, "r", encoding="utf-8", errors="ignore")
            f.seek(0, 0 if inodo else 2)
            inodo = st.st_ino
        linea = f.readline()
        if not linea:
            time.sleep(0.5)
            continue
        m = PATRON.search(linea)
        if not m:
            continue
        jugador, pregunta = m.group(1), m.group(2).strip()[:200]
        if time.time() - ultimo.get(jugador, 0) < COOLDOWN:
            continue
        ultimo[jugador] = time.time()
        try:
            responder(jugador, pregunta)
        except Exception as e:
            print(f"[x] Error: {e}")
            try:
                decir("Tuve un problema para responder, intenta de nuevo en un rato.", "red")
            except Exception:
                pass


if __name__ == "__main__":
    print(f"Tincopa listo. Modelo de chat: {CHAT_MODEL}")
    seguir_log()
