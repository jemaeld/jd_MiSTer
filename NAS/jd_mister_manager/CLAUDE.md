# JD MiSTer Manager — instrucciones para Claude Code

Objetivo: dejar instalado y funcionando el contenedor `jd-mister` en el Synology DS218 (arm64) del usuario (Jemael, español). Un solo botón "Ejecutar todo" = `POST /api/run/all` = `docker exec jd-mister jd all`.

## Reglas
- Responde en español.
- Cuando el usuario deba ejecutar algo en una terminal, da UN solo paso y espera el resultado antes del siguiente.
- Nunca guardes contraseñas ni tokens en el repo ni en logs. Viven en `/config/secrets.env` (chmod 600) y se redactan en la salida.
- No hay login en la interfaz (solo LAN). No expongas el puerto a Internet.
- Sube la versión (VERSION) en cada cambio y empuja a `jemaeld/jd_MiSTer`, rama main, carpeta `NAS/jd_mister_manager/`.
- El motor es `NAS/jd_update/jd_update.py` (v1.6.0+). No lo reescribas: envuélvelo.

## Decisiones ya tomadas
- Corre en el NAS (datos locales). La interfaz se enlaza desde CasaOS.
- Sin contraseña. Avisos por MQTT.
- Caché de hashes: ver "Hash" abajo.
- Documento de migración futura a CasaOS: `MIGRACION_NAS_A_CASAOS.md`.

## Arquitectura
- Imagen: python:3.12-slim, FastAPI + uvicorn, frontend estático, chdman estático (aarch64 y x86_64).
- Volúmenes: `/data` = MiSTer_NEO (en el NAS `/volumeUSB1/usbshare/MiSTer_NEO`), `/config` = estado, `/torrents`.
- La API ejecuta el CLI como subproceso y emite logs por SSE; un candado impide dos corridas a la vez.
- Variables: `JD_ROOT=/data`, `JD_CONFIG=/config`, `JD_TMP=/config/tmp`, `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASS`, `MQTT_TOPIC=jd_mister`, `TZ=America/Monterrey`, `JD_CRON=30 4 * * *`.

## Hash (cómo evitar recálculos)
1. La base de datos ya trae por archivo: ruta, tamaño y MD5.
2. Si tamaño del archivo local ≠ tamaño de la DB → bajar sin calcular MD5.
3. Si el tamaño coincide: buscar en `/config/hashcache.json` (clave = ruta RELATIVA a /data; valor = size, mtime, md5). Si size y mtime no cambiaron, se confía en el MD5 guardado: cero lectura de disco.
4. Si cambiaron: calcular MD5 UNA vez, en el NAS, y actualizar la caché.
5. Descarga: a `JD_TMP` (mismo volumen, para que el rename sea atómico), verificar MD5 contra la DB, mover encima del destino; el archivo anterior va a `backup/replaced/`.
6. `jd verify-all` (mensual, opcional): ignora la caché y revalida todo para detectar corrupción.
7. Si la caché crece (>50 000 archivos) migrar a SQLite.

## MQTT: iniciar sin ejecuciones falsas
Tópicos (prefijo `jd_mister`): `cmd` (entrada), `ack` (respuesta), `estado`, `resumen`, `aviso`, `disponible` (LWT online/offline, retenido).
Orden de inicio: publicar en `jd_mister/cmd` el JSON `{"action":"all","id":"<uuid>","ts":<epoch>}`. Acciones permitidas (lista blanca): `all`, `dry-run`, `cancel`. Cualquier otra se rechaza.
Protecciones, TODAS obligatorias:
1. Se ignoran los mensajes `retain=true` en `cmd` (un retenido se reentregaría en cada reconexión). Nadie debe publicar `cmd` con retain; el contenedor lo documenta y lo ignora.
2. Sesión limpia al conectar (`clean_session=True`): no se acumulan mensajes pendientes mientras estuvo caído.
3. Deduplicación por `id`: los últimos 200 ids se guardan en `/config/mqtt_ids.json`; un id repetido (QoS 1 puede duplicar, o el cliente reenvía) se descarta aunque el contenedor se reinicie.
4. Frescura: si `ts` tiene más de 60 s de antigüedad respecto al reloj del contenedor, se rechaza (repetición tardía).
5. Sin `id` (p. ej. botón de Home Assistant con carga fija `PRESS`): se acepta, pero con enfriamiento de 120 s por acción tras cualquier inicio.
6. Candado único compartido por botón web, API, cron y MQTT (`/config/run.lock` con pid y hora): si hay una corrida activa, la orden se rechaza con `ack` = `{"ok":false,"motivo":"ocupado"}`. Nunca se encola.
7. Una corrida fallida NO se reintenta sola. El enfriamiento también cuenta tras fallo.
8. Reconectar al broker, arrancar el contenedor o recibir el LWT jamás inician una corrida; solo un `cmd` válido y nuevo lo hace.
9. Cada orden recibida deja una línea en el log (`mqtt: orden all id=… aceptada|rechazada motivo`) y un `ack`.
Pruebas obligatorias antes de dar por listo: (a) mismo id dos veces → una sola corrida; (b) 5 órdenes seguidas sin id → una sola corrida; (c) orden retenida → ignorada; (d) reiniciar el contenedor con el broker reenviando → cero corridas; (e) orden durante una corrida → rechazada con `ocupado`; (f) ts viejo → rechazado.

## Tareas (en orden; marca cada una al terminar)
1. Crear `NAS/jd_mister_manager/` con: `Dockerfile`, `docker-compose.yml`, `app/` (api.py, scheduler.py, mqtt.py), `web/` (HTML/JS estático según el diseño: https://claude.ai/artifact/3yNtfNTDzaAo5zhtwfc43a), `jd` (script wrapper), `VERSION`.
2. Añadir a jd_update.py un modo `--json-events` (una línea JSON por evento: fase, archivo, progreso) sin quitar la salida normal.
3. Implementar API: `POST /api/run/{action}`, `GET /api/status`, `GET /api/logs/{id}` (SSE), `POST /api/cancel`, `GET/PUT /api/sources` (lee/escribe jd_update.list con respaldo), `POST /api/zip` (bajar un ZIP por nombre exacto), `POST /api/system-ok`.
4. Implementar MQTT (ver sección "MQTT: iniciar sin ejecuciones falsas" y `ESTANDAR_DISENO_Y_PROCESO.md`): publicar estado/resumen/aviso y recibir órdenes de inicio con las protecciones descritas.
5. Planificador interno con `JD_CRON`; respeta el candado.
6. Construir la imagen multi-arch con `docker buildx` o en GitHub Actions → `ghcr.io/jemaeld/jd-mister`.
7. Instalar en el NAS (ver abajo) y probar con `--dry-run` primero.
8. Escribir `README.md` corto con: URL, comandos (`docker exec jd-mister jd all`), cómo ver logs.

## Instalación en el NAS (guiar al usuario, un paso por vez)
1. Confirmar que Container Manager está instalado en DSM y que hay acceso SSH como root.
2. Confirmar ruta real de MiSTer_NEO (`/volumeUSB1/usbshare/MiSTer_NEO`) y carpeta de config (`/volume1/docker/jd-mister/config`).
3. Crear carpetas, copiar el compose, `docker compose up -d`.
4. Abrir `http://<IP-NAS>:8787`.
5. Pedir las credenciales de Deluge/FTP SOLO por la pantalla de Ajustes (no por chat) y MQTT por `secrets.env`.
6. Primera corrida: simulacro; revisar que la lista de descargas sea la esperada.
7. Corrida real; verificar mensaje MQTT.
8. En CasaOS: añadir enlace externo al panel.

## Criterios de "listo"
- El botón Ejecutar todo y `docker exec jd-mister jd all` producen el mismo resultado.
- Segunda corrida: 0 descargas y tiempo de revisión bajo (la caché funciona).
- MQTT publica estado y resumen.
- El log de cada corrida queda en `/config/logs/` sin secretos.
- Reinicio del NAS: el contenedor vuelve solo (`restart: unless-stopped`).
