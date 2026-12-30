# Versiones y logo — zMiSter

## Nombre
El proyecto se llama **zMiSter 2.0** (antes "JD MiSTer Manager"). El motor interno sigue siendo `jd_update.py` (versión propia, hoy 1.7.0).

## Numeración X.Y.Z
| Cambia | Cuándo | Ejemplo |
|---|---|---|
| X (mayor) | Rediseño o cambio grande. **Único caso en que cambia el logo.** | 2.0.0 → 3.0.0 |
| Y (menor) | Funciones nuevas | 2.0.0 → 2.1.0 |
| Z (parche) | Correcciones | 2.1.0 → 2.1.1 |

## Regla del logo
- El logo es el mismo en TODA la serie 2.x (2.0, 2.1, 2.1.1, 2.7…). Solo cambia al llegar a 3.0.
- Archivo: `web/assets/logo-v<MAYOR>.svg` (hoy `logo-v2.svg`). La interfaz lo toma de `/api/version` (`logo`), así que solo hay que reemplazar ese archivo.
- Dónde aparece integrado: marca de la barra lateral, favicon, marca de agua en la tarjeta principal de Inicio y encabezado de "Acerca de".
- Prueba automática (`tests/test_guard.py::test_logo_existe_para_la_version_mayor`): si subes `VERSION` a 3.x sin crear `logo-v3.svg`, la prueba falla.

## Logo de MiSTer
El archivo `logo-v2.svg` incluido es un **marcador de posición original** (un chip con pines), no el logo de MiSTer. Para usar el de MiSTer: copia tu archivo de logo como `web/assets/logo-v2.svg` (SVG, fondo transparente, legible sobre fondo oscuro). No hay que tocar código. Si solo tienes PNG, conviértelo a SVG o cambia la extensión en `main.py` (`logo`) y en `index.html`.

## Dónde ver qué versión corre y qué update va
- Interfaz: pantalla **Acerca de** (versión en ejecución resaltada, motor, build, y la lista de updates con sus notas) y pie de la barra lateral (`v2.0.0 · motor 1.7.0`).
- API: `GET /api/version`.
- Terminal: `docker exec zmister zm version`.
- Archivo fuente de verdad: `VERSION` (número) y `CHANGELOG.md` (notas; formato `## X.Y.Z (AAAA-MM-DD)` con viñetas `- `).

## Al publicar un update
1. Subir `VERSION`.
2. Agregar la sección al inicio de `CHANGELOG.md`.
3. Si cambia el motor, subir su `VERSION` en `engine/jd_update.py` y anotarlo.
4. Correr `python3 -m unittest discover -s tests` (debe pasar todo).
5. Commit y push a `main`; GitHub Actions publica la imagen `ghcr.io/jemaeld/zmister:<versión>` y `latest`.
