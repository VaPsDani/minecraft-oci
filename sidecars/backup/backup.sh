#!/bin/bash
set -e
DATE=$(date +%Y%m%d_%H%M%S)
FILENAME="minecraft-backup-${DATE}.tar.gz"
BUCKET="${BUCKET:-minecraft-backups}"
PREFIX="${BACKUP_PREFIX:-backups/}"
RETENCION="${RETENTION:-1 day ago}"
rcon() { python3 /rcon.py "$@" || echo "[$(date)] Aviso: RCON no respondio a '$*'"; }
trap 'rm -f /tmp/${FILENAME}; rcon save-on' EXIT

echo "[$(date)] Iniciando backup: ${FILENAME}"
rcon save-off
rcon save-all flush
sleep 5
tar czf /tmp/${FILENAME} -C /data --warning=no-file-changed world || [ $? -eq 1 ]
rcon save-on

oci os object put --bucket-name "$BUCKET" --file /tmp/${FILENAME} --name "${PREFIX}${FILENAME}" --auth instance_principal
echo "[$(date)] Backup subido: ${PREFIX}${FILENAME}"

echo "[$(date)] Borrando backups anteriores a: ${RETENCION}..."
CUTOFF_EPOCH=$(date -u -d "$RETENCION" +%s)
oci os object list --bucket-name "$BUCKET" --auth instance_principal --prefix "$PREFIX" --fields timeCreated --all --output json | \
jq -r '.data[] | "\(.name)|\(."time-created")"' | \
while IFS='|' read -r name created; do
    if [ "$(date -u -d "$created" +%s)" -lt "$CUTOFF_EPOCH" ]; then
        echo "Borrando: $name"
        oci os object delete --bucket-name "$BUCKET" --name "$name" --auth instance_principal --force
    fi
done
echo "[$(date)] Poda completada."
