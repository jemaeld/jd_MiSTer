# Historial de versiones — zMiSter

Formato: `## X.Y.Z (fecha)`. MAYOR cambia el logo y el rediseño; MENOR agrega funciones; PARCHE corrige.
El logo NO cambia dentro de una misma versión mayor (2.x); solo cambia en 3.0.

## 2.0.0 (2026-12-30)
- Primera versión de zMiSter 2.0: contenedor con interfaz web, API, programación (cron) y MQTT.
- Un botón "Ejecutar todo" = `zm all` = `POST /api/run/all` = orden MQTT en `zmister/cmd`.
- MQTT con protecciones contra ejecuciones falsas (retenidos, ids repetidos, ts viejo, enfriamiento, candado único).
- Motor jd_update 1.7.0 (variable JD_CONFIG para separar el estado del script).
- Pantallas: Inicio, En vivo, Fuentes, Bajar un ZIP, Historial, Acerca de. Pendientes: Biblioteca y Ajustes completos.
