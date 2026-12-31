# Historial de versiones — zMiSter

Formato: `## X.Y.Z (fecha)`. MAYOR cambia el logo y el rediseño; MENOR agrega funciones; PARCHE corrige.
El logo NO cambia dentro de una misma versión mayor (2.x); solo cambia en 3.0.

## 2.2.0 (2026-12-31)
- Biblioteca: los discos **POSIBLE** (el set de MAME trae CHD pero la MRA no lo menciona) se eligen uno por uno con **Bajar** o **Ignorar** (y **Quitar** para deshacer). Bajar los anota en `/config/jd_disks_want.list`; Ignorar, en `jd_disks_ignore.list` (se conserva lo que ya tenía).
- Botón **Bajar marcados ahora** (acción `fetch-disks`: discos pendientes por Deluge/FTP). También se bajan en la siguiente corrida completa.
- Los POSIBLE elegidos quedan en `ManualRomDownloded/CHD/<juego>/` para colocarlos donde los pida el core; la Biblioteca muestra cuáles ya están "En espera".
- Motor 1.9.0: lee `jd_disks_want.list`; sin esa lista los POSIBLE siguen sin bajarse, igual que antes.

## 2.1.2 (2026-12-31)
- Botón Actualizar: justo después de actualizar ya no aparece "el ayudante no está corriendo" (mientras descargaba no dejaba latido).
- Ayudante `zmister-updater`: el latido sigue durante la descarga, el log queda corto (`pull --quiet`) y se recarga solo cuando llega un script nuevo (aplica desde el siguiente reinicio del ayudante).

## 2.1.1 (2026-12-31)
- El estado de Linux/MiSTer/menu se revisa cada 5 minutos y MQTT (`zmister/sistema`, sensor de Home Assistant) se actualiza en cuanto cambia, también fuera de una corrida; antes podía quedar "pendiente" hasta la siguiente corrida. Solo se publica si cambió.
- Primera versión instalada con el botón Actualizar.

## 2.1.0 (2026-12-31)
- Botón **Actualizar** (Acerca de): muestra la versión publicada en GitHub y sus notas, y actualiza sin terminal. Lo hace el contenedor ayudante `zmister-updater` (único con acceso a Docker: solo `pull` + `up -d` de zmister); zMiSter solo deja la solicitud. No actualiza durante una corrida ni si la imagen aún no está publicada.
- **Biblioteca**: tabla de discos (CHD/HDD/IMG) de `JD_Discos.json` con resumen por estado, búsqueda y filtros.
- **Inicio** con números de la última corrida real: archivos bajados, MRA que cargan, discos listos, MRA nuevas.
- **Ajustes**: ejecución programada editable sin reiniciar y "Probar conexión" para MQTT, Deluge, FTP e Internet (sin mostrar contraseñas).
- **Linux / MiSTer / menu**: Inicio muestra qué cambió (oficial contra la SD) y "Marcar como hecho" pide confirmación; aviso MQTT `zmister/aviso` una sola vez por versión, estado retenido en `zmister/sistema` y sensor nuevo en Home Assistant.
- Motor jd_update 1.8.0: opción `--json-events` (etapas y resúmenes); En vivo muestra la etapa y MQTT `progreso` la incluye.
- Corridas canceladas se ven como "Cancelada" (antes "ERROR -15"), también en MQTT y Home Assistant.
- Corrección: la hora programada se calculaba en UTC (`30 4 * * *` corría a las 22:30 de Monterrey); ahora usa la zona del contenedor.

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
