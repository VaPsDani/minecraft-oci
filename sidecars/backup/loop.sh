#!/bin/bash
INTERVALO_SEGUNDOS=14400   # 4 horas entre backups
ESPERA_INICIAL=3600        # 1 hora antes del primero

echo "[$(date)] Watcher de backup iniciado. Primer backup en ${ESPERA_INICIAL}s."
sleep "$ESPERA_INICIAL"

while true; do
    echo "[$(date)] Ejecutando backup..."
    /backup.sh
    echo "[$(date)] Esperando ${INTERVALO_SEGUNDOS}s hasta el proximo backup..."
    sleep "$INTERVALO_SEGUNDOS"
done
