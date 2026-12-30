# Estándar de diseño y proceso — proyectos de Jemael

Versión 0.2 (30 dic 2026). Documento vivo: se está definiendo el estándar. Origen: zMiSter 2.0.
Diseño de referencia: https://claude.ai/artifact/3yNtfNTDzaAo5zhtwfc43a

> **Los colores son libres.** Los valores de abajo son los de la referencia, no una obligación. Cada proyecto puede usar su propia paleta. Lo que se estandariza es la estructura, la tipografía, el espaciado, los componentes y el comportamiento.

## 1. Principios de producto
1. **Un botón, un comando.** Hacer todo el trabajo habitual = un botón "Ejecutar todo" = `docker exec <app> <cli> all` = `POST /api/run/all` = una orden MQTT. Las cuatro vías hacen exactamente lo mismo.
2. **Simulacro siempre disponible.** Todo lo que cambia archivos tiene modo "no cambia nada".
3. **Nada se borra, se mueve a backup.** Reemplazos y versiones viejas van a `backup/` con registro y botón de restaurar.
4. **Todo deja log.** Una corrida = un archivo, sin secretos, con duración y código de salida.
5. **Solo LAN, sin login** (decisión del dueño). No se expone a Internet.
6. **Un solo trabajo a la vez** (candado compartido).
7. **Idioma:** interfaz y documentación en español.

## 2. Diseño visual
### 2.1 Estructura de pantalla
- Barra lateral fija de 240 px a la izquierda + contenido (padding 32/40 px). En móvil: contenido a una columna y barra de pestañas inferior de 5 elementos.
- Encabezado de página: título (Space Grotesk 32/700) + una línea de ayuda (14 px, color secundario) + acciones principales a la derecha.
- Pantallas base de toda app: **Inicio** (botón principal, números clave, avisos), **Ejecución en vivo**, **Datos/Biblioteca**, **Fuentes/Configuración de origen**, **Ajustes**, **Historial**.
- Pie de la barra lateral: estado de conexiones (punto de color + nombre) y versión.

### 2.2 Tipografía
- Títulos: Space Grotesk (500/700). Texto: Inter (400/500/600). Logs, rutas y valores técnicos: JetBrains Mono.
- Texto base 14 px; ayuda 13 px; etiquetas de tabla 13 px/600; KPIs 26–32 px/700.

### 2.3 Paleta de referencia (libre)
| Rol | Valor |
|---|---|
| Fondo | #0B0F14 |
| Barra lateral | #0E131B |
| Panel | #121821 · panel 2 #18202B |
| Línea | #243040 · fuerte #33425A |
| Texto | #E8EDF5 · secundario #B4C0D2 · apagado #93A1B5 |
| Acento | #46E3C4 (texto sobre acento #04231D) |
| OK / Aviso / Error / Info / Especial | #5BE58F / #F5B84B / #FF8A8A / #8AB4FF / #B79CFF |
Regla que sí se conserva aunque cambien los colores: tema oscuro por defecto, un único color de acento para la acción principal, y cuatro colores semánticos (ok, aviso, error, info) que significan lo mismo en toda la app.

### 2.4 Componentes
- **Botón principal:** acento, texto oscuro, 700, radio 12, alto mínimo 44 px. **Secundario:** borde fuerte, transparente.
- **Tarjeta:** panel, borde 1 px, radio 16, padding 20.
- **Chip de estado:** píldora con color semántico sobre fondo del mismo tono oscuro (OK, BAJAR, CONVERTIR, POSIBLE, SIN FUENTE…).
- **Tabla:** `<table>` real, encabezado 13 px apagado, filas con separador, acciones a la derecha, scroll horizontal en pantallas estrechas.
- **Aviso:** tarjeta con color semántico, título en negrita, una acción ("Marcar como hecho").
- **Progreso:** barra de 8 px + velocidad en mono.
- **Formularios:** etiqueta encima, campo de 44 px, secretos como `••••` con botón "Probar".
- Áreas táctiles ≥ 44 px, texto ≥ 12 px, sin emojis, íconos de trazo simple.

## 3. Proceso y arquitectura
### 3.1 Contenedor
- Una imagen por proyecto, multi-arquitectura (arm64 y x86_64), publicada en ghcr.io por GitHub Actions.
- Volúmenes: `/data` (los datos del usuario), `/config` (estado, logs, backup, caché, lista de fuentes, secretos), `/tmp` o `JD_TMP` (en el mismo volumen que el destino para renombrados atómicos).
- Todo por variables: `*_ROOT`, `*_CONFIG`, `*_TMP`, `TZ`, `*_CRON`, `MQTT_*`. Rutas guardadas siempre relativas.
- `restart: unless-stopped`, `HEALTHCHECK`, un puerto fijo documentado.
- Secretos solo en `/config/secrets.env` (permisos 600) y por pantalla de Ajustes; nunca en el repo, ni en logs, ni por chat.

### 3.2 Motor y capas
- **Motor** = programa de línea de comandos (CLI), sin interfaz. **Capa API** = lo envuelve y emite el progreso (SSE; modo `--json-events`). **Interfaz web** = estática, sin lógica de negocio.
- Acciones con nombre estable (`all`, `dry-run`, `verify-all`, `zip`, `cancel`…), mismas en CLI, API y MQTT.
- Versión en un archivo `VERSION`; se sube en cada cambio y se muestra en la interfaz.

### 3.3 Datos y verificación
- Caché de hashes por ruta relativa + tamaño + fecha; solo se recalcula si cambian. Descarga a temporal, verificar, reemplazar atómicamente, original a backup.
- Verificación completa periódica opcional (`verify-all`).

### 3.4 Programación
- Planificador interno con expresión cron (`*_CRON`); respeta el candado; una corrida fallida no se reintenta sola.

### 3.5 Repositorio y documentación
- Carpeta por proyecto con: `Dockerfile`, `docker-compose.yml`, `README.md` (URL, comandos, logs), `CLAUDE.md` (instrucciones para instalar con Claude Code, decisiones, criterios de "listo"), `MIGRACION_*.md` si hay procesos pesados.
- Commits con la versión; sin credenciales.
- Guiado al usuario en terminal: **un paso a la vez**, esperar resultado.

## 4. MQTT (estándar)
### 4.1 Tópicos (prefijo = nombre del proyecto, p. ej. `zmister`)
| Tópico | Dirección | Contenido | Retenido |
|---|---|---|---|
| `<p>/disponible` | sale | `online` / `offline` (LWT) | sí |
| `<p>/estado` | sale | `idle` · `running` · `ok` · `error` | sí |
| `<p>/progreso` | sale | JSON: fase, archivo, % | no |
| `<p>/resumen` | sale | JSON al terminar: descargas, convertidos, errores, duración | sí |
| `<p>/aviso` | sale | JSON: tipo, mensaje (p. ej. nuevo Linux) | no |
| `<p>/cmd` | **entra** | orden de inicio | **nunca** |
| `<p>/ack` | sale | respuesta a cada orden | no |
- Home Assistant: publicar descubrimiento automático (`homeassistant/...`) con un botón "Ejecutar todo", un sensor de estado y uno de resumen.

### 4.2 Orden de inicio
```
{"action":"all","id":"<uuid>","ts":1798700000}
```
Acciones en lista blanca: `all`, `dry-run`, `cancel`. Respuesta en `ack`: `{"id":"…","ok":true|false,"motivo":"…"}`.

### 4.3 Reglas anti ejecución falsa (obligatorias)
1. Ignorar mensajes retenidos en `cmd`; nadie publica `cmd` con retain.
2. Conexión con sesión limpia: sin mensajes acumulados mientras estuvo caído.
3. Deduplicar por `id` (últimos 200 guardados en disco; sobrevive reinicios).
4. Rechazar órdenes con `ts` de más de 60 s.
5. Sin `id` (botón fijo): aceptar, con enfriamiento de 120 s por acción.
6. Candado único compartido (web, API, cron, MQTT): si hay corrida, rechazar con `ocupado`; nunca encolar.
7. Sin reintentos automáticos tras fallo.
8. Reconexión, reinicio o LWT nunca inician una corrida.
9. Cada orden deja línea de log y `ack`.
10. Pruebas obligatorias: mismo id ×2 → 1 corrida; 5 órdenes sin id → 1; orden retenida → 0; reinicio con broker reenviando → 0; orden en plena corrida → `ocupado`; `ts` viejo → rechazada.

## 5. Lista de verificación para un proyecto nuevo
- [ ] Botón principal = CLI = API = MQTT
- [ ] Simulacro disponible
- [ ] Backup en vez de borrar
- [ ] Log por corrida sin secretos
- [ ] Candado único
- [ ] Rutas por variables y relativas
- [ ] Imagen multi-arquitectura
- [ ] MQTT con las 10 reglas y sus pruebas
- [ ] README + CLAUDE.md + versión
- [ ] Pantallas base y estados en la barra lateral
- [ ] Accesibilidad: áreas ≥ 44 px, contraste legible, sin depender solo del color (el chip lleva texto)

## 6. Pendiente de definir (el estándar sigue abierto)
- Tema claro opcional.
- Convención de nombres de tópicos para varios proyectos en un mismo broker.
- Plantilla base de repositorio.

## 7. Versiones y logo (estándar)
- Numeración X.Y.Z. El logo cambia **solo** en una versión mayor (de 2.x a 3.0); revisiones 2.1, 2.1.1… no lo cambian.
- Archivo del logo: `web/assets/logo-v<MAYOR>.svg`, referenciado desde un único lugar (`/api/version`). Una prueba automática falla si falta el logo de la versión mayor.
- El logo va integrado: marca de la barra lateral, favicon, marca de agua en la tarjeta principal y encabezado de "Acerca de".
- Cada app muestra qué versión corre y qué updates lleva: pantalla "Acerca de" (lista de CHANGELOG con la versión en ejecución resaltada), pie de la barra lateral y `GET /api/version`.
- Cada app lleva `VERSION` y `CHANGELOG.md` (`## X.Y.Z (fecha)` + viñetas). Detalle en `docs/VERSIONES_Y_LOGO.md` de zMiSter.
- Prefijo MQTT = nombre en minúsculas del proyecto (zMiSter → `zmister`).
