# Historial de versiones — zMiSter

Formato: `## X.Y.Z (fecha)`. MAYOR cambia el logo y el rediseño; MENOR agrega funciones; PARCHE corrige.
El logo NO cambia dentro de una misma versión mayor (2.x); solo cambia en 3.0.

## 2.0.1 (2026-12-30)
- docker-compose: se quita el volumen `/torrents`, que el motor no usa (lee los .torrent de `/config/torrents`).
- docker-compose: se monta `_ROMS` en `/_ROMS`; los symlinks de `games/` (`../../_ROMS/...`) quedaban rotos dentro del contenedor.
- `zm` ahora pasa por la API: mismo candado único e historial que el botón y MQTT (origen `cli`), muestra el log en vivo y nunca corre el motor por fuera del candado. `zm cancel` ya no depende de `curl` (no viene en la imagen).
- MQTT 5 con "retain as published": con MQTT 3.1.1 una orden publicada con retain mientras zMiSter estaba conectado llegaba como normal y arrancaba una corrida (probado con el broker real). Ahora se ignora y se borra del broker; los mensajes vacíos no cuentan como orden.
- Descubrimiento de Home Assistant con el prefijo `MQTT_TOPIC` en tópicos, ids y dispositivo: otra instancia ya no pisa a la principal.
- Instalación real documentada en `docs/INSTALACION_NAS.md`: el estado de `jd_update/` se copia a `/config` y el campo `root` de `JD_Update_history.json` y `JD_Organizer_moves.json` pasa a `/data` (si no, el organizador vaciaba `_DEBUT`/`_UPDATED`/`_PAST *` y reiniciaba el historial).

## 2.0.0 (2026-12-30)
- Primera versión de zMiSter 2.0: contenedor con interfaz web, API, programación (cron) y MQTT.
- Un botón "Ejecutar todo" = `zm all` = `POST /api/run/all` = orden MQTT en `zmister/cmd`.
- MQTT con protecciones contra ejecuciones falsas (retenidos, ids repetidos, ts viejo, enfriamiento, candado único).
- Motor jd_update 1.7.0 (variable JD_CONFIG para separar el estado del script).
- Pantallas: Inicio, En vivo, Fuentes, Bajar un ZIP, Historial, Acerca de. Pendientes: Biblioteca y Ajustes completos.
