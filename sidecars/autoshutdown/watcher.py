import os
import re
import time
import oci
from mcrcon import MCRcon

RCON_HOST = os.environ.get("RCON_HOST", "localhost")
RCON_PORT = int(os.environ.get("RCON_PORT", "25575"))
RCON_PASSWORD = os.environ.get("RCON_PASSWORD")
INSTANCE_ID = os.environ.get("INSTANCE_OCID")

CHECK_INTERVAL_SECONDS = int(os.environ.get("CHECK_INTERVAL_SECONDS", "120"))
EMPTY_THRESHOLD_SECONDS = int(os.environ.get("EMPTY_THRESHOLD_SECONDS", "900"))  # 15 min

def get_player_count():
    with MCRcon(RCON_HOST, RCON_PASSWORD, port=RCON_PORT, timeout=10) as mcr:
        resp = mcr.command("list")
        match = re.search(r"There are (\d+) of a max", resp)
        if match:
            return int(match.group(1))
    return None

def apagar_vm():
    signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
    compute_client = oci.core.ComputeClient(config={}, signer=signer)
    compute_client.instance_action(instance_id=INSTANCE_ID, action="SOFTSTOP")

def main():
    print(f"Auto-shutdown watcher iniciado. Umbral: {EMPTY_THRESHOLD_SECONDS}s vacio.")
    empty_since = None

    while True:
        try:
            count = get_player_count()
            if count is None:
                print("No se pudo leer el conteo de jugadores (respuesta inesperada de RCON).")
            else:
                print(f"Jugadores conectados: {count}")
                if count == 0:
                    if empty_since is None:
                        empty_since = time.time()
                    elapsed = time.time() - empty_since
                    print(f"Servidor vacio hace {int(elapsed)}s de {EMPTY_THRESHOLD_SECONDS}s")
                    if elapsed >= EMPTY_THRESHOLD_SECONDS:
                        print("Umbral alcanzado. Apagando la VM...")
                        apagar_vm()
                        print("Orden de apagado enviada. Deteniendo el watcher.")
                        return
                else:
                    empty_since = None
        except Exception as e:
            # Si RCON falla (server crasheado/reiniciando), NO asumimos 0 jugadores.
            print(f"Error consultando RCON (probablemente el server no esta listo aun): {e}")

        time.sleep(CHECK_INTERVAL_SECONDS)

if __name__ == "__main__":
    main()
