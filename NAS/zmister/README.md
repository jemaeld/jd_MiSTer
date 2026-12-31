# zMiSter 2.0

Actualiza, revisa, descarga y organiza tu MiSTer desde el NAS, con interfaz web, API y MQTT. Un botón = un comando = una orden MQTT.

- Interfaz: `http://<IP-NAS>:8787` (solo LAN, sin contraseña)
- Todo el proceso: botón **Ejecutar todo** · `docker exec zmister zm all` · `POST /api/run/all` · publicar en `zmister/cmd`
- Simulacro: `zm dry-run` · Versión: `zm version`
- Pantallas: Inicio (números de la última corrida y aviso de Linux/MiSTer/menu) · En vivo · Biblioteca (discos) · Fuentes · Bajar un ZIP · Historial · Ajustes (programación y "Probar conexión") · Acerca de (botón **Actualizar**)
- Actualizar sin terminal: Acerca de → **Actualizar**. Lo ejecuta el contenedor ayudante `zmister-updater` (ver `docker-compose.yml`)
- Instalación guiada con Claude Code: abre esta carpeta y pide "sigue CLAUDE.md". Ver `CLAUDE.md`.
- Instalación real en el DS218 (rutas, migración del estado): `docs/INSTALACION_NAS.md`
- Documentos: `docs/ESTANDAR_DISENO_Y_PROCESO.md`, `docs/VERSIONES_Y_LOGO.md`, `docs/MIGRACION_NAS_A_CASAOS.md`
- Pruebas: `python3 -m unittest discover -s tests`

## Estructura
```
VERSION  CHANGELOG.md  Dockerfile  docker-compose.yml  zm (comando)
app/     API FastAPI, runner (candado + subproceso + eventos), guard (reglas MQTT), mqtt_bridge, sistema (avisos), updates, probe
web/     interfaz estática (index.html, assets/logo-v2.svg)
engine/  jd_update.py (motor 1.8.0, --json-events) + jd_update.list inicial
updater/ updater.sh (lo corre el contenedor zmister-updater: pull + up -d de zmister)
tests/   guard, API, zm, puente MQTT, 2.1 (eventos, biblioteca, ajustes, avisos), actualizar, motor falso
docs/    estándar, versiones y logo, migración
```
Variables: `JD_ROOT=/data` · `JD_CONFIG=/config` · `ZM_CRON` (inicial; luego se cambia en Ajustes) · `MQTT_HOST/PORT/USER/PASS/TOPIC` · `TZ`.

MQTT (prefijo `zmister`): `cmd` (órdenes, MQTT 5 retain-as-published) · `ack` · `estado` · `progreso` (con etapa) · `resumen` · `aviso` · `sistema` (retenido) · `disponible` (LWT). Home Assistant: botón "Ejecutar todo" y sensores Estado, Última corrida y "Linux/MiSTer por actualizar".

### Discos POSIBLE (elegir cuáles bajar)
En **Biblioteca**, filtro *POSIBLE*: cada disco tiene **Bajar** / **Ignorar**. Los marcados se bajan con **Bajar marcados ahora**
o en la siguiente corrida, y quedan en `ManualRomDownloded/CHD/<juego>/` (su destino no se conoce: colócalos donde los pida el core).
Las listas son `/config/jd_disks_want.list` y `/config/jd_disks_ignore.list` (se pueden editar a mano; un nombre por línea, `core:NOMBRE`, comodines).
