# Instalación en el Synology DS218 — notas reales (dic 2026)

Lo que se aprendió al instalar zMiSter 2.0 con los datos reales. Complementa la guía de `CLAUDE.md`.

## Rutas
| NAS | Contenedor | Para qué |
|---|---|---|
| `/volumeUSB1/usbshare/MiSTer_NEO` | `/data` | SD de la MiSTer (datos) |
| `/volumeUSB1/usbshare/_ROMS` | `/_ROMS` | destino de los symlinks `games/* -> ../../_ROMS/...` (sin este volumen quedan rotos) |
| `/volume1/docker/zmister/config` | `/config` | estado del motor: cachés, listas, `jd_deluge.ini`, `torrents/`, `logs/`, `secrets.env` |

- El motor lee los `.torrent` de `/config/torrents` (no hay volumen `/torrents` aparte).
- Docker en DSM: `sudo /usr/local/bin/docker-compose ...` (el usuario `admin` no tiene `docker` en el PATH sin sudo).
- La imagen se baja de `ghcr.io/jemaeld/zmister` (pública, multi-arch); no hace falta construir en el NAS.

## Traer el estado de una instalación anterior (jd_update.py corriendo en el NAS)
El estado vivía junto al script, en `MiSTer_NEO/jd_update/`. Se **copia** (nunca se mueve) a `/config`:

```sh
rsync -a --ignore-existing --exclude=jd_update.py --exclude=jd_update.py.bak --exclude=backup/ \
  /volumeUSB1/usbshare/MiSTer_NEO/jd_update/ /volume1/docker/zmister/config/
```

**Importante — la raíz cambia de `/volumeUSB1/usbshare/MiSTer_NEO` a `/data`.** El motor solo acepta un archivo de
estado si su campo `root` coincide con la raíz actual; si no, lo ignora como si estuviera vacío:

| Archivo | Si no se corrige |
|---|---|
| `JD_Update_history.json` | `_DEBUT`, `_UPDATED`, `_PAST DEBUT`, `_PAST UPDATED` se vacían y el historial de updates se reinicia |
| `JD_Organizer_moves.json` | se pierde el "deshacer" del organizador |
| `JD_Update.cache.json`, `JD_Check.cache.json` | se releen todos los archivos (≈22 min); el primer simulacro las regenera solas |

Los dos primeros guardan rutas relativas, así que basta cambiar el campo `root` (dejando respaldo):

```sh
cd /volume1/docker/zmister/config
for f in JD_Update_history.json JD_Organizer_moves.json; do cp -p "$f" "$f.host.bak"; done
python3 - <<'EOF'
import json, os
for f in ("JD_Update_history.json", "JD_Organizer_moves.json"):
    d = json.load(open(f, encoding="utf-8")); d["root"] = "/data"
    json.dump(d, open(f + ".tmp", "w", encoding="utf-8"), indent=1, ensure_ascii=False); os.replace(f + ".tmp", f)
EOF
chmod 600 JD_Update_history.json JD_Organizer_moves.json
```

Comprobación: en el simulacro, la línea `Carpetas especiales -> ...` debe mostrar `_DEBUT`, `_UPDATED`, etc. con números
y `por quitar` cerca de 0.

## Orden seguro
1. `ZM_CRON` vacío hasta que el simulacro salga bien.
2. `secrets.env` con `MQTT_HOST` vacío = MQTT apagado (nada externo puede lanzar corridas mientras se prueba).
3. Simulacro → revisar resumen (descargas, `por quitar`, caché) → corrida real → segunda corrida (debe bajar 0).
