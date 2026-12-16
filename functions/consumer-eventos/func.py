import io
import json
import base64
import logging
import os
import oracledb
import requests
from fdk import response

DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")
NOTIFY_CHANNEL_ID = os.environ.get("NOTIFY_CHANNEL_ID")
DB_USER = os.environ.get("DB_USER")
DB_PASSWORD = os.environ.get("DB_PASSWORD")
DB_DSN = os.environ.get("DB_DSN")
WALLET_PASSWORD = os.environ.get("WALLET_PASSWORD")
WALLET_DIR = "/function/wallet"


def handler(ctx, data: io.BytesIO = None):
    try:
        body_str = data.getvalue().decode("utf-8")
        mensajes = json.loads(body_str)

        connection = oracledb.connect(
            user=DB_USER,
            password=DB_PASSWORD,
            dsn=DB_DSN,
            config_dir=WALLET_DIR,
            wallet_location=WALLET_DIR,
            wallet_password=WALLET_PASSWORD,
        )
        cursor = connection.cursor()

        insertados = 0
        for msg in mensajes:
            try:
                value_b64 = msg.get("value")
                if not value_b64:
                    continue
                evento_json = base64.b64decode(value_b64).decode("utf-8")
                evento = json.loads(evento_json)

                cursor.execute(
                    """
                    INSERT INTO minecraft_events (event_type, player_name, raw_message, metadata_json, server_name)
                    VALUES (:event_type, :player_name, :raw_message, :metadata_json, :server_name)
                    """,
                    event_type=evento.get("event_type", "unknown"),
                    player_name=evento.get("player_name"),
                    raw_message=evento.get("raw_message"),
                    metadata_json=json.dumps(evento),
                    server_name=evento.get("server", "paper"),
                )
                insertados += 1

                mensaje_notif = evaluar_evento_interesante(evento)
                if mensaje_notif:
                    notificar_canal(("[Mods] " if evento.get("server") == "mods" else "") + mensaje_notif)

            except Exception as e:
                logging.getLogger().error(f"Error procesando mensaje individual: {e}")

        connection.commit()
        cursor.close()
        connection.close()

        return response.Response(
            ctx, status_code=200,
            response_data=json.dumps({"insertados": insertados})
        )
    except Exception as e:
        logging.getLogger().error(f"ERROR consumer: {e}")
        return response.Response(
            ctx, status_code=500,
            response_data=json.dumps({"error": str(e)})
        )


def notificar_canal(mensaje):
    if not NOTIFY_CHANNEL_ID or not DISCORD_BOT_TOKEN:
        return
    url = f"https://discord.com/api/v10/channels/{NOTIFY_CHANNEL_ID}/messages"
    headers = {"Authorization": f"Bot {DISCORD_BOT_TOKEN}"}
    try:
        requests.post(url, json={"content": mensaje}, headers=headers, timeout=5)
    except Exception as e:
        logging.getLogger().error(f"Error notificando canal: {e}")


def evaluar_evento_interesante(evento):
    tipo = evento.get("event_type")
    jugador = evento.get("player_name")

    if tipo == "achievement":
        nombre_logro = evento.get("achievement_name")
        if nombre_logro:
            return f"🏆 **{jugador}** consiguió el logro: **{nombre_logro}**"
        return f"🏆 **{jugador}** consiguió un logro!"
