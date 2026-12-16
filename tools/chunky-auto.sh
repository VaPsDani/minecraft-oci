#!/bin/bash
# Pausa Chunky cuando entra alguien y lo retoma cuando el servidor queda vacio.
# Cuando terminan las 3 dimensiones, reactiva backup y autoshutdown y hace un backup.
cd "${MC_DIR:-$HOME/mc-mods}"
r(){ docker exec mc-mods rcon-cli "$@" 2>/dev/null; }
estado=corriendo; vuelta=0
echo "$(date '+%F %T') Vigilante iniciado"
while true; do
  n=$(r list | grep -oP 'There are \K[0-9]+')
  if [ -n "$n" ]; then
    if [ "$n" -gt 0 ] && [ "$estado" = corriendo ]; then
      r chunky pause >/dev/null; estado=pausado; echo "$(date '+%F %T') Entro alguien ($n): Chunky pausado"
    elif [ "$n" -eq 0 ] && [ "$estado" = pausado ]; then
      r chunky continue >/dev/null; estado=corriendo; echo "$(date '+%F %T') Servidor vacio: Chunky retomado"
    fi
  fi
  vuelta=$((vuelta + 1))
  if [ $((vuelta % 10)) -eq 0 ] && [ "$(docker logs mc-mods 2>&1 | grep -c 'Task finished for')" -ge 3 ]; then
    echo "$(date '+%F %T') Pregeneracion terminada"
    docker compose start backup autoshutdown && docker compose exec -T backup /backup.sh
    exit 0
  fi
  sleep 30
done
