# zMiSter 2.0 — instrucciones para Claude Code (instalar y depurar)

Objetivo: dejar `zmister` corriendo en el Synology DS218 (arm64) de Jemael, probado y depurado. El código ya está escrito y las pruebas unitarias pasan; falta construir la imagen, instalarla, verificarla con datos reales y arreglar lo que falle.

## Reglas
- Responde en español. Cuando el usuario deba ejecutar algo, da UN solo paso y espera el resultado.
- Nunca pidas ni guardes contraseñas en chat, repo o logs. Secretos solo en `/config/secrets.env` (chmod 600) o en la pantalla de Ajustes.
- Sin login (solo LAN). No expongas el puerto fuera de la red.
- Sube `VERSION` y `CHANGELOG.md` en cada cambio (ver `docs/VERSIONES_Y_LOGO.md`). **No cambies el logo dentro de la serie 2.x.**
- Antes de cada commit: `python3 -m unittest discover -s tests` debe pasar.
- El motor `engine/jd_update.py` se envuelve, no se reescribe. Si necesitas tocarlo, cambios mínimos y sube su VERSION.
- Repo: `jemaeld/jd_MiSTer`, rama main, carpeta `NAS/zmister/`.

## Estado real (2.1.0, 31-dic-2026)
Instalado en el DS218 desde ghcr.io (rutas y migración: `docs/INSTALACION_NAS.md`). Probado con datos reales: simulacro,
corrida real (640 archivos + 11 zips por Deluge/FTP), segunda corrida con 0 descargas y caché al 100 %, las 6 pruebas MQTT
con el broker real (10.0.0.99, MQTT 5) y descubrimiento en Home Assistant (botón y sensores; el botón llega y respeta el candado).
Hecho en 2.1.0: Biblioteca, números de Inicio, Ajustes con "Probar conexión", `--json-events` (motor 1.8.0), aviso MQTT de
Linux nuevo, canceladas, cron en hora local, botón Actualizar con el ayudante `zmister-updater`.
Pendiente: reinicio del NAS (el usuario decide cuándo).

## Estado al entregar (2.0.0)
Hecho y probado con motor falso: candado único, historial/logs sin secretos, SSE, reglas MQTT (guard), cron, versión/logo.
NO probado con datos reales (tu trabajo): motor real dentro del contenedor, conversión CHD con chdman del paquete `mame-tools`, Deluge/FTP, broker MQTT real, descubrimiento en Home Assistant, interfaz en un navegador real.
Pendientes de producto (F2/F3): pantalla Biblioteca (tabla de estados leyendo `JD_Discos.json`), modo `--json-events` del motor para progreso por etapas, KPIs de Inicio, pantalla Ajustes completa con "Probar conexión", botón "Marcar Linux/MiSTer/menu como hecho" con datos de `/api/system`, aviso MQTT `zmister/aviso` cuando hay Linux nuevo.

## Decisiones tomadas
- Corre en el NAS (datos locales); en CasaOS solo un enlace al panel.
- Sin contraseña. Avisos y órdenes por MQTT (prefijo `zmister`).
- Caché de hashes: ruta relativa + tamaño + mtime; MD5 solo si cambian; descarga a temporal, verifica contra la DB, reemplaza y el original va a backup. `verify-all` ignora la caché.
- Motor en `/app/engine`, estado en `/config` (variable `JD_CONFIG`), datos en `/data`.

## MQTT (obligatorio; ya implementado en `app/guard.py`)
Tópicos: `zmister/cmd` (entrada, nunca retenido), `ack`, `estado`, `progreso`, `resumen`, `aviso`, `disponible` (LWT).
Orden: `{"action":"all","id":"<uuid>","ts":<epoch>}`; acciones `all`, `dry-run`, `cancel`; también acepta la carga fija `PRESS` (botón de Home Assistant).
Reglas: ignorar retenidos · sesión limpia · id repetido descartado (persistente) · ts de más de 60 s rechazado · sin id: enfriamiento de 120 s · candado único (ocupado → rechazo, nunca cola) · sin reintentos · reconectar nunca inicia · cada orden deja log y `ack`.
Con el broker real, repite estas pruebas a mano: mismo id ×2 → 1 corrida; 5 `PRESS` seguidos → 1; publicar con retain → ignorado; reiniciar el contenedor con retenido en el broker → 0 corridas; orden durante una corrida → `ocupado`; `ts` viejo → rechazada.

## Tareas, en orden (marca cada una)
1. `python3 -m unittest discover -s tests` → todo verde.
2. Construir: `docker buildx build --platform linux/arm64 -t zmister:dev --load .` (en el NAS o en otra máquina; si el NAS no tiene buildx, deja que GitHub Actions publique la imagen y usa `ghcr.io/jemaeld/zmister`). Verificar `chdman` dentro: `docker run --rm zmister:dev chdman | head -2`.
3. Instalar en el NAS (guía abajo) y abrir `http://<IP-NAS>:8787`. Revisar pie: `v2.0.0 · motor 1.7.0`, pantalla Acerca de.
4. Primero SIMULACRO (`zm dry-run`): debe correr el motor real sin error. Depurar lo que falle (rutas, permisos, symlinks de `games/`, red hacia Appbox).
5. Segunda corrida real: 0 descargas (la caché funciona) y duración baja.
6. MQTT con el broker real: pruebas de arriba + descubrimiento en Home Assistant (botón y sensores).
7. Implementar lo pendiente (Biblioteca, KPIs, Ajustes, `--json-events`), con pruebas.
8. Reinicio del NAS: el contenedor vuelve solo; la corrida programada (`ZM_CRON`) se ejecuta una vez.
9. Actualizar README/CHANGELOG/VERSION y subir a GitHub.

## Instalación en el NAS (un paso a la vez)
1. Confirmar Container Manager instalado y SSH como root.
2. Confirmar rutas: `/volumeUSB1/usbshare/MiSTer_NEO` (datos) y `/volume1/docker/zmister/config` (estado).
3. Crear carpetas; copiar `docker-compose.yml`; el usuario crea `secrets.env` a mano (MQTT_HOST, MQTT_USER, MQTT_PASS) y `chmod 600`.
4. `docker compose up -d`; ver `docker logs zmister`.
5. Credenciales de Deluge/FTP solo por la pantalla/archivo `jd_deluge.ini` en `/config`, nunca por chat.
6. En CasaOS: enlace externo a `http://<IP-NAS>:8787`.

## Criterios de "listo"
- Botón, `zm all`, `POST /api/run/all` y MQTT producen la misma corrida.
- Ninguna orden MQTT duplicada o retenida inicia una segunda corrida.
- Logs por corrida sin secretos; historial visible.
- Acerca de muestra la versión en ejecución y su CHANGELOG.
- Reinicio del NAS sin intervención.
