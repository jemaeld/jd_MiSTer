# Migrar procesos pesados de NAS a CasaOS (referencia futura)

Aplica a jd-mister (JD MiSTer Manager) y sirve de plantilla para el resto de procesos pesados (Torrent SYNC, FileBot, etc.).

## 1. Estado actual (dic 2026)
- Contenedor jd-mister corre EN EL NAS (Synology DS218, arm64, Container Manager). Motivo: los archivos son locales, el MD5 y la conversión CHD no pasan por la red.
- Interfaz web en http://<IP-NAS>:8787. En CasaOS se agrega como enlace (App personalizada / "Add external link"), no como contenedor.
- Sin contraseña, solo LAN. Avisos por MQTT.

## 2. Qué es "pesado" y por qué
| Proceso | Costo | Dónde conviene |
|---|---|---|
| MD5 de archivos (8850 comparados) | Disco + CPU; por red es lento | Donde viven los archivos |
| chdman CHD → hdd/img | CPU, minutos por disco | El equipo más potente con acceso LOCAL al disco |
| Descarga FTP/Deluge | Red + disco | Cualquiera |
| Interfaz web / API | Casi nada | Cualquiera |

Regla: el proceso va donde está el dato. Si el dato se mueve a CasaOS, el contenedor se mueve con él.

## 3. Pasos para migrar el contenedor a CasaOS
1. Parar el contenedor en el NAS (no hay estado fuera de /config).
2. Copiar /config completo (hashcache, estado, logs, backup, jd_update.list, secretos) al host de CasaOS: `/DATA/AppData/jd-mister/`.
3. Decidir cómo llega el dato:
   - A) La carpeta MiSTer_NEO se mueve físicamente a CasaOS: montar como /data. Cambio ideal, el MD5 vuelve a ser local.
   - B) La carpeta se queda en el NAS: montar NFS (preferible a CIFS en Linux) en el host y pasarlo como /data. El MD5 solo se recalcula cuando cambia tamaño/fecha, así que tras la primera corrida es tolerable; chdman sí sufrirá: convertir en un directorio temporal local de CasaOS y mover el resultado.
4. Instalar el compose en CasaOS (misma imagen; solo cambian las rutas de los volúmenes).
5. Verificar con simulacro: `docker exec jd-mister jd all --dry-run`. Debe decir "0 descargas" si la caché viajó bien.
6. Cambiar el enlace del panel de CasaOS y apagar definitivamente el del NAS.

## 4. Qué hace portátil al diseño (no romper)
- Rutas en la caché siempre RELATIVAS a /data (nunca absolutas del NAS).
- Cambia el equipo, no el código: todo por variables (`JD_ROOT=/data`, `JD_CONFIG=/config`, `JD_TMP`).
- Si cambia la arquitectura (arm64 → x86_64), la imagen es multi-arch y chdman viene de la imagen.
- Symlinks de games/ → _ROMS: son relativos; si /data apunta a otra ruta siguen funcionando mientras se copie la estructura completa. Copiar con `rsync -aH` o `cp -a` para conservar enlaces.
- Un mount nuevo cambia mtime/inodo en algunos casos: la caché usa tamaño + mtime; si mtime no se conserva (copia sin -a) se recalcula todo una vez. No es un error.

## 5. Lista de verificación después de migrar
- [ ] jd all --dry-run: 0 descargas inesperadas
- [ ] Enlaces games/<core> resuelven
- [ ] MQTT publica estado
- [ ] Cron nocturno se ejecutó una vez
- [ ] Backup/cores intacto

## 6. Plantilla para otros procesos pesados
1. ¿Dónde está el dato? 2. ¿Estado (carpeta /config) separado del dato? 3. ¿Rutas por variable? 4. ¿Imagen multi-arch? 5. Documentar volúmenes y puertos en un compose. Con eso el proceso se mueve copiando /config y cambiando volúmenes.
