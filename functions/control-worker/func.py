import io
import json
import os
import time
import logging
import requests
import oci
from fdk import response

INSTANCE_ID = os.environ.get("INSTANCE_OCID")
INSTANCE_ID_MODS = os.environ.get("INSTANCE_OCID_MODS")
DISCORD_APP_ID = os.environ.get("DISCORD_APP_ID")
SHARED_SECRET = os.environ.get("INTERNAL_SHARED_SECRET")

FAULT_DOMAINS = ["FAULT-DOMAIN-1", "FAULT-DOMAIN-2", "FAULT-DOMAIN-3"]
MAX_RETRY_SECONDS = 270
RETRY_INTERVAL_SECONDS = 25

def get_header(ctx, name):
    try:
        headers = ctx.Headers()
        if headers:
            return headers.get(name) or headers.get(name.title()) or ""
    except Exception:
        pass
    try:
        headers = ctx.headers
        if headers:
            return headers.get(name) or headers.get(name.title()) or ""
    except Exception:
        pass
    return ""

def handler(ctx, data: io.BytesIO = None):
    try:
        secret = get_header(ctx, "x-internal-secret")
        if secret != SHARED_SECRET:
            return response.Response(ctx, status_code=403, response_data=json.dumps({"error": "forbidden"}))

        body_bytes = data.getvalue()
        payload = json.loads(body_bytes.decode("utf-8"))
        command_name = payload["internal_action"]
        interaction_token = payload["interaction_token"]

        try:
            mensaje = ejecutar_accion(command_name)
        except Exception as e:
            logging.getLogger().error(f"ERROR accion: {e}")
            mensaje = f"⚠️ Error interno: {e}"
        enviar_followup(interaction_token, mensaje)

        return response.Response(ctx, status_code=200, response_data=json.dumps({"ok": True}))
    except Exception as e:
        logging.getLogger().error(f"ERROR worker: {e}")
        return response.Response(ctx, status_code=500, response_data=json.dumps({"error": str(e)}))

def resolver_servidor(command_name):
    # Los comandos que terminan en "-mods" apuntan a la VM del servidor con mods
    if command_name.endswith("-mods"):
        return INSTANCE_ID_MODS, "de mods", command_name[:-5]
    return INSTANCE_ID, "", command_name

def ejecutar_accion(command_name):
    instance_id, nombre, accion = resolver_servidor(command_name)
    if accion not in ("prender", "apagar"):
        return "Comando no reconocido."
    if not instance_id:
        return "⚠️ Ese servidor no está configurado en el worker."

    signer = oci.auth.signers.get_resource_principals_signer()
    compute_client = oci.core.ComputeClient(config={}, signer=signer)

    if accion == "prender":
        return prender_con_reintento(compute_client, instance_id, nombre)
    try:
        compute_client.instance_action(instance_id=instance_id, action="SOFTSTOP")
        return f"🔴 Servidor {nombre} apagándose (guardando el mundo)...".replace("  ", " ")
    except oci.exceptions.ServiceError as e:
        return f"⚠️ Error al apagar: {e.message}"

def prender_con_reintento(compute_client, instance_id, nombre):
    inicio = time.time()
    fd_index = 0
    ultimo_error = "desconocido"
    intentos = 0
    espera = "2-3 minutos" if nombre else "1-2 minutos"

    while time.time() - inicio < MAX_RETRY_SECONDS:
        intentos += 1
        try:
            compute_client.instance_action(instance_id=instance_id, action="START")
            return f"🟢 Servidor {nombre} encendido exitosamente (intento {intentos}). Dale {espera} antes de conectarte.".replace("  ", " ")
        except oci.exceptions.ServiceError as e:
            ultimo_error = e.message or str(e)
            if "capacity" in ultimo_error.lower():
                fd_index = (fd_index + 1) % len(FAULT_DOMAINS)
                try:
                    compute_client.update_instance(
                        instance_id=instance_id,
                        update_instance_details=oci.core.models.UpdateInstanceDetails(
                            fault_domain=FAULT_DOMAINS[fd_index]
                        )
                    )
                except Exception as upd_err:
                    logging.getLogger().error(f"No se pudo cambiar fault domain: {upd_err}")
                time.sleep(RETRY_INTERVAL_SECONDS)
                continue
            else:
                return f"⚠️ Error al ejecutar la acción: {ultimo_error}"

    return (f"⏱️ No se pudo encender el servidor tras {intentos} intentos "
            f"(~{MAX_RETRY_SECONDS//60} min) por falta de capacidad. Último error: {ultimo_error}.")

def enviar_followup(interaction_token, mensaje):
    url = f"https://discord.com/api/v10/webhooks/{DISCORD_APP_ID}/{interaction_token}/messages/@original"
    try:
        requests.patch(url, json={"content": mensaje}, timeout=10)
    except Exception as e:
        logging.getLogger().error(f"Error enviando followup: {e}")
