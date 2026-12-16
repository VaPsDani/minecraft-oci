import os
import time
import json
import re
import base64
import oci
from mcrcon import MCRcon

STREAM_OCID = os.environ["STREAM_OCID"]
STREAM_ENDPOINT = os.environ.get("STREAM_ENDPOINT", "https://cell-1.streaming.us-ashburn-1.oci.oraclecloud.com")
LOG_PATH = "/data/logs/latest.log"

RCON_HOST = os.environ.get("RCON_HOST", "localhost")
RCON_PORT = int(os.environ.get("RCON_PORT", "25575"))
RCON_PASSWORD = os.environ.get("RCON_PASSWORD", "")

KEYWORDS = [k.strip().lower() for k in os.environ.get("KEYWORDS", "").split(",") if k.strip()]
KEYWORD_RESPONSE = os.environ.get("KEYWORD_RESPONSE", "¡{jugador}, mencionaste una palabra especial!")

PATTERNS = {
    "login": re.compile(r"(\w+)\[/[\d.:]+\] logged in with entity id"),
    "logout": re.compile(r"(\w+) (left the game|lost connection)"),
    "death": re.compile(r"(\w+) (was slain by|was shot by|drowned|fell|blew up|burned to death|died|was killed|starved to death|suffocated|withered away|hit the ground too hard|went up in flames|walked into a cactus|discovered floor was lava|fell out of the world)"),
    "achievement": re.compile(r"(\w+) has (made the advancement|completed the challenge|reached the goal) \[(.+?)\]"),
    "chat": re.compile(r"<(\w+)> (.+)$"),
}

def clasificar_linea(linea):
    for tipo, patron in PATTERNS.items():
        match = patron.search(linea)
        if match:
            evento = {
                "event_type": tipo,
                "player_name": match.group(1),
                "raw_message": linea.strip(),
                "server": os.environ.get("SERVER_NAME", "paper"),
            }
            if tipo == "achievement" and len(match.groups()) >= 3:
                evento["achievement_name"] = match.group(3)
            if tipo == "chat":
                evento["chat_text"] = match.group(2)
            return evento
    return None

def detectar_keyword(mensaje_chat):
    mensaje_lower = mensaje_chat.lower()
    for palabra in KEYWORDS:
        if palabra in mensaje_lower:
            return palabra
    return None

def responder_en_juego(mensaje):
    try:
        with MCRcon(RCON_HOST, RCON_PASSWORD, port=RCON_PORT) as mcr:
            mcr.command(f"say {mensaje}")
    except Exception as e:
        print(f"Error enviando respuesta RCON: {e}")

def get_stream_client():
    signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
    return oci.streaming.StreamClient(config={}, signer=signer, service_endpoint=STREAM_ENDPOINT)

def publicar_evento(client, evento):
    mensaje = {
        "key": base64.b64encode(evento["player_name"].encode()).decode(),
        "value": base64.b64encode(json.dumps(evento).encode()).decode(),
    }
    put_details = oci.streaming.models.PutMessagesDetails(messages=[mensaje])
    client.put_messages(stream_id=STREAM_OCID, put_messages_details=put_details)
    print(f"Publicado: {evento['event_type']} - {evento['player_name']}")

def seguir_log(client):
    inode_actual = None
    f = None
    try:
        while True:
            try:
                stat_actual = os.stat(LOG_PATH)
            except FileNotFoundError:
                time.sleep(2)
                continue

            if inode_actual != stat_actual.st_ino:
                if f:
                    f.close()
                f = open(LOG_PATH, "r")
                if inode_actual is not None:
                    f.seek(0)
                else:
                    f.seek(0, 2)
                inode_actual = stat_actual.st_ino
                print(f"[INFO] Archivo de log (re)abierto, inode={inode_actual}")

            linea = f.readline()
            if not linea:
                time.sleep(0.5)
                continue

            evento = clasificar_linea(linea)
            if evento:
                try:
                    publicar_evento(client, evento)
                except Exception as e:
                    print(f"Error publicando evento: {e}")

                if evento["event_type"] == "chat" and KEYWORDS:
                    palabra_detectada = detectar_keyword(evento["chat_text"])
                    if palabra_detectada:
                        evento_keyword = {
                            "event_type": "keyword",
                            "player_name": evento["player_name"],
                            "raw_message": evento["raw_message"],
                            "keyword_matched": palabra_detectada,
                            "server": os.environ.get("SERVER_NAME", "paper"),
                        }
                        try:
                            publicar_evento(client, evento_keyword)
                        except Exception as e:
                            print(f"Error publicando evento keyword: {e}")

                        respuesta = KEYWORD_RESPONSE.format(
                            jugador=evento["player_name"], palabra=palabra_detectada
                        )
                        responder_en_juego(respuesta)
    finally:
        if f:
            f.close()

if __name__ == "__main__":
    print("Productor iniciado, esperando eventos...")
    print(f"Keywords configuradas: {KEYWORDS}")
    client = get_stream_client()
    while True:
        try:
            seguir_log(client)
        except FileNotFoundError:
            print(f"Esperando a que exista {LOG_PATH}...")
            time.sleep(5)
        except Exception as e:
            print(f"Error inesperado: {e}, reintentando en 5s...")
            time.sleep(5)
