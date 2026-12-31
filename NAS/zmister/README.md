# zMiSter 2.0

Actualiza, revisa, descarga y organiza tu MiSTer desde el NAS, con interfaz web, API y MQTT. Un botón = un comando = una orden MQTT.

- Interfaz: `http://<IP-NAS>:8787` (solo LAN, sin contraseña)
- Todo el proceso: botón **Ejecutar todo** · `docker exec zmister zm all` · `POST /api/run/all` · publicar en `zmister/cmd`
- Simulacro: `zm dry-run` · Versión: `zm version`
- Instalación guiada con Claude Code: abre esta carpeta y pide "sigue CLAUDE.md". Ver `CLAUDE.md`.
- Instalación real en el DS218 (rutas, migración del estado): `docs/INSTALACION_NAS.md`
- Documentos: `docs/ESTANDAR_DISENO_Y_PROCESO.md`, `docs/VERSIONES_Y_LOGO.md`, `docs/MIGRACION_NAS_A_CASAOS.md`
- Pruebas: `python3 -m unittest discover -s tests`

## Estructura
```
VERSION  CHANGELOG.md  Dockerfile  docker-compose.yml  zm (comando)
app/     API FastAPI, runner (candado + subproceso), guard (reglas MQTT), mqtt_bridge
web/     interfaz estática (index.html, assets/logo-v2.svg)
engine/  jd_update.py (motor) + jd_update.list inicial
tests/   guard, API, motor falso
docs/    estándar, versiones y logo, migración
```
Variables: `JD_ROOT=/data` · `JD_CONFIG=/config` · `ZM_CRON` · `MQTT_HOST/PORT/USER/PASS/TOPIC` · `TZ`.
