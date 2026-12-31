#!/bin/sh
# zmister-updater: el UNICO contenedor con acceso a Docker. Solo hace una cosa fija: cuando zMiSter deja
# /config/update.request, baja la imagen nueva y recrea el servicio zmister (pull + up -d). Nada mas.
# zMiSter copia este archivo a /config/updater.sh en cada arranque; si cambia, este proceso se recarga solo.
D=${ZM_DIR:-/volume1/docker/zmister}
C=$D/config
PROJECT=zmister
cd "$D" || exit 1
SELF=$(cksum < "$C/updater.sh" 2>/dev/null)
echo "zmister-updater listo (proyecto $PROJECT en $D)"
# Latido aparte: sigue aunque una descarga tarde minutos (zMiSter lo usa para saber si el ayudante vive).
( while :; do date +%s > "$C/updater.alive"; sleep 5; done ) &
BEAT=$!
trap 'kill $BEAT 2>/dev/null' EXIT
while :; do
  if [ -f "$C/update.request" ]; then
    rm -f "$C/update.request"
    echo "{\"estado\":\"actualizando\",\"desde\":$(date +%s)}" > "$C/update.status"
    {
      echo "== $(date '+%F %T') docker compose pull zmister"
      docker compose -p "$PROJECT" pull --quiet zmister && {
        echo "== $(date '+%F %T') docker compose up -d zmister"
        docker compose -p "$PROJECT" up -d zmister
      }
    } > "$C/update.log" 2>&1
    rc=$?
    if [ "$rc" = 0 ]; then st=ok; else st=error; fi
    echo "{\"estado\":\"$st\",\"rc\":$rc,\"fin\":$(date +%s)}" > "$C/update.status"
    echo "actualizacion: $st (rc=$rc)"
  fi
  NOW=$(cksum < "$C/updater.sh" 2>/dev/null)
  if [ -n "$NOW" ] && [ "$NOW" != "$SELF" ]; then
    echo "script nuevo: me recargo"
    kill $BEAT 2>/dev/null
    exec sh "$C/updater.sh"
  fi
  sleep 5
done
