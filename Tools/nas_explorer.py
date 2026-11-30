#!/usr/bin/env python3
"""NAS Explorer — explorador de 2 zonas por SSH para tu NAS.

- Contraseña SSH una sola vez al abrir (la conexión se mantiene).
- Zona 1 / Zona 2, cada una con barra de direcciones. Clic derecho = todas las acciones.
- Copiar / cortar / pegar / renombrar / nueva carpeta / eliminar (papelera) / enlaces simbólicos.
- Las operaciones pesadas corren EN EL NAS en segundo plano: si cierras la app siguen
  ejecutándose; al volver a abrirla se reconectan y se registran en el historial.
- Historial con DESHACER (Ctrl+Z).

Requiere:  sudo apt install python3-tk python3-paramiko
"""
import json
import os
import posixpath
import shlex
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import paramiko

CONF_DIR = os.path.expanduser("~/.config/nas_explorer")
CONF = CONF_DIR + "/config.json"
HIST = CONF_DIR + "/historial.json"
TMP = "/tmp/nasx"  # carpeta de trabajo en el NAS (trabajos en curso)
DEFECTO = {
    "host": "10.0.0.100",
    "usuario": "admin",
    "z1": "/volumeUSB1/usbshare/_ROMS",
    "z2": "/volumeUSB1/usbshare/MiSTer_NEO/games",
}

q = shlex.quote


def cargar(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defecto


def guardar(ruta, datos):
    os.makedirs(CONF_DIR, exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# Script que corre en el NAS (sh puro). Lee ops.txt (OP<TAB>a<TAB>b) y va
# anotando en done.log lo que realmente hizo (sirve para deshacer).
# ---------------------------------------------------------------------------
RUNNER = r'''#!/bin/sh
J="$1"
cd "$J" || exit 1
T="$(printf '\t')"
echo $$ > pid
echo RUNNING > status
: > done.log
: > errors
total=0
while IFS="$T" read -r op a b <&3; do
  case "$op" in
    COPY|MOVE) k=$(du -sk "$a" 2>/dev/null | cut -f1); total=$((total + ${k:-0}));;
  esac
done 3< ops.txt
echo "0 $total" > progress
base=0; bad=0; cancelled=0

reg() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> done.log; }
err() { bad=1; echo "$1" >> errors; }

freename() {
  n=$(basename "$2"); t="$1/$n"; i=1
  while [ -e "$t" ] || [ -L "$t" ]; do
    if [ -d "$2" ] || [ "${n#*.}" = "$n" ]; then t="$1/$n (copia $i)"
    else t="$1/${n%.*} (copia $i).${n##*.}"; fi
    i=$((i+1))
  done
  printf '%s' "$t"
}

trashdest() {
  r=$(printf '%s' "$1" | cut -d/ -f2,3)
  printf '/%s/.nasx_trash/%s' "$r" "$(basename "$J")"
}

vigilar() {
  while kill -0 "$1" 2>/dev/null; do
    if [ -e cancel ]; then kill "$1" 2>/dev/null; wait "$1" 2>/dev/null; return 99; fi
    k=$(du -sk "$2" 2>/dev/null | cut -f1)
    echo "$((base + ${k:-0})) $total" > progress
    sleep 2
  done
  wait "$1"
}

while IFS="$T" read -r op a b <&3; do
  if [ -e cancel ]; then cancelled=1; break; fi
  echo "$a" > actual
  case "$op" in
    COPY|MOVE)
      mkdir -p "$b"
      f=$(freename "$b" "$a")
      if [ "$op" = COPY ]; then cp -a "$a" "$f" & else mv "$a" "$f" & fi
      vigilar $! "$f"; rc=$?
      if [ $rc -eq 99 ]; then cancelled=1; echo "Cancelado; resto parcial en: $f" >> errors; break; fi
      if [ $rc -ne 0 ]; then err "Falló $op: $a"; else
        reg "$op" "$a" "$f"
        k=$(du -sk "$f" 2>/dev/null | cut -f1); base=$((base + ${k:-0}))
      fi;;
    TRASH)
      d=$(trashdest "$a")
      if mkdir -p "$d"; then
        f=$(freename "$d" "$a")
        if mv "$a" "$f"; then reg TRASH "$a" "$f"; else err "Falló papelera: $a"; fi
      else err "No se pudo crear la papelera para: $a"; fi;;
    MVX)
      if [ -e "$b" ] || [ -L "$b" ]; then err "Ya existe: $b"
      else
        mkdir -p "$(dirname "$b")"
        if mv "$a" "$b"; then reg MVX "$a" "$b"; else err "Falló mover/renombrar: $a"; fi
      fi;;
    MKDIR)
      if mkdir "$a"; then reg MKDIR "$a" ""; else err "No se pudo crear: $a"; fi;;
    LN)
      if [ -e "$b" ] || [ -L "$b" ]; then err "Ya existe: $b"
      elif ln -s "$a" "$b"; then reg LN "$a" "$b"; else err "No se pudo enlazar: $b"; fi;;
    RMDIR)
      if rmdir "$a"; then reg RMDIR "$a" ""; else err "Carpeta no vacía o inexistente: $a"; fi;;
    RMLINK)
      if [ -L "$a" ]; then t=$(readlink "$a"); rm "$a" && reg RMLINK "$a" "$t"
      else err "No es un enlace: $a"; fi;;
    RMTREE)
      if rm -rf "$a"; then reg RMTREE "$a" ""; else err "No se pudo eliminar: $a"; fi;;
  esac
done 3< ops.txt

if [ $cancelled -eq 1 ]; then echo CANCELLED > status
elif [ $bad -eq 1 ]; then echo ERROR > status
else echo "$total $total" > progress; echo DONE > status; fi
'''

# Estado de todos los trabajos del NAS:  J|id|estado|hecho|total|titulo|actual
SONDEO = (
    'for j in TMP/*; do [ -f "$j/status" ] || continue; '
    'read d t 2>/dev/null < "$j/progress"; '
    'echo "J|${j##*/}|$(cat "$j/status")|${d:-0}|${t:-0}|'
    '$(cat "$j/titulo" 2>/dev/null)|$(cat "$j/actual" 2>/dev/null)"; done; true'
).replace("TMP", TMP)

# Lista una carpeta: TIPO|nombre|destino  (D carpeta, F archivo, L enlace, LD enlace a carpeta)
LISTAR = (
    'cd {d} || exit 1; for f in * .[!.]*; do '
    '[ -e "$f" ] || [ -L "$f" ] || continue; '
    'if [ -L "$f" ]; then '
    'if [ -d "$f" ]; then t=LD; else t=L; fi; '
    'echo "$t|$f|$(readlink "$f")"; '
    'elif [ -d "$f" ]; then echo "D|$f|"; '
    'else echo "F|$f|"; fi; done; exit 0'
)


def inversa(op, a, b):
    """Operación contraria a una ya hecha (a, b = lo que anotó el NAS en done.log)."""
    if op == "COPY":
        return ("TRASH", b, "")
    if op in ("MOVE", "MVX", "TRASH"):
        return ("MVX", b, a)
    if op == "MKDIR":
        return ("RMDIR", a, "")
    if op == "LN":
        return ("RMLINK", b, "")
    if op == "RMDIR":
        return ("MKDIR", a, "")
    if op == "RMLINK":
        return ("LN", b, a)
    return None  # RMTREE (borrado definitivo) no se puede deshacer


def nombre_valido(n):
    return bool(n) and n not in (".", "..") and not any(c in n for c in "/\t\n|")


class Conexion:
    def __init__(self):
        self.cli = None

    def conectar(self, host, usuario, clave):
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect(host, username=usuario, password=clave, timeout=10,
                  look_for_keys=False, allow_agent=False)
        c.get_transport().set_keepalive(30)
        self.cli = c
        self.run("mkdir -p {t} && cat > {t}/runner.sh".format(t=TMP), RUNNER)

    def run(self, cmd, entrada=None):
        i, o, e = self.cli.exec_command(cmd, timeout=60)
        if entrada is not None:
            i.write(entrada)
            i.channel.shutdown_write()
        salida = o.read().decode("utf-8", "replace")
        error = e.read().decode("utf-8", "replace")
        if o.channel.recv_exit_status() != 0:
            raise RuntimeError(error.strip() or "La ruta no existe o no se pudo leer.")
        return salida


def listar(con, ruta):
    salida = con.run(LISTAR.format(d=q(ruta)))
    items = []
    for linea in salida.splitlines():
        p = linea.split("|", 2)
        if len(p) == 3:
            items.append(tuple(p))
    items.sort(key=lambda x: (x[0] not in ("D", "LD"), x[1].lower()))
    return items


class Panel(ttk.LabelFrame):
    def __init__(self, master, app, titulo, ruta):
        super().__init__(master, text=titulo)
        self.app = app
        self.titulo = titulo
        self.con = app.con
        self.ruta = ruta
        self.items = []
        self.var = tk.StringVar(value=ruta)

        barra = ttk.Frame(self)
        barra.pack(fill="x", padx=4, pady=4)
        ttk.Button(barra, text="↑", width=3, command=self.subir).pack(side="left")
        entrada = ttk.Entry(barra, textvariable=self.var)
        entrada.pack(side="left", fill="x", expand=True, padx=4)
        entrada.bind("<Return>", lambda _e: self.ir(self.var.get().strip()))
        ttk.Button(barra, text="⟳", width=3, command=self.refrescar).pack(side="left")

        marco = ttk.Frame(self)
        marco.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        self.lista = tk.Listbox(marco, exportselection=False, selectmode="extended")
        sb = ttk.Scrollbar(marco, command=self.lista.yview)
        self.lista.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lista.pack(side="left", fill="both", expand=True)
        self.lista.bind("<Double-Button-1>", self.doble_clic)
        self.lista.bind("<Button-3>", self.menu_contextual)
        self.lista.bind("<Control-c>", lambda _e: app.copiar(self, False))
        self.lista.bind("<Control-x>", lambda _e: app.copiar(self, True))
        self.lista.bind("<Control-v>", lambda _e: app.pegar(self))
        self.lista.bind("<F2>", lambda _e: app.renombrar(self))
        self.lista.bind("<Delete>", lambda _e: app.eliminar(self, False))
        self.lista.bind("<FocusIn>", lambda _e: app.set_activa(self))

    def ir(self, ruta):
        ruta = posixpath.normpath(ruta) if ruta else "/"
        try:
            items = listar(self.con, ruta)
        except Exception as ex:
            messagebox.showerror("No se pudo abrir", str(ex))
            self.var.set(self.ruta)
            return
        self.ruta = ruta
        self.var.set(ruta)
        self.items = items
        self.lista.delete(0, "end")
        for tipo, nombre, destino in items:
            if tipo == "D":
                texto = "▸ " + nombre + "/"
            elif tipo in ("L", "LD"):
                texto = "↪ " + nombre + "   →   " + destino
            else:
                texto = "   " + nombre
            self.lista.insert("end", texto)

    def refrescar(self):
        self.ir(self.ruta)

    def subir(self):
        self.ir(posixpath.dirname(self.ruta) or "/")

    def selecciones(self):
        return [self.items[i] for i in self.lista.curselection()]

    def ruta_de(self, item):
        return posixpath.join(self.ruta, item[1])

    def doble_clic(self, _e=None):
        sel = self.selecciones()
        if len(sel) == 1 and sel[0][0] in ("D", "LD"):
            self.ir(self.ruta_de(sel[0]))

    def menu_contextual(self, e):
        self.lista.focus_set()
        idx = self.lista.nearest(e.y)
        caja = self.lista.bbox(idx) if self.items else None
        if not caja or e.y > caja[1] + caja[3]:
            self.lista.selection_clear(0, "end")
        elif idx not in self.lista.curselection():
            self.lista.selection_clear(0, "end")
            self.lista.selection_set(idx)
        sel = self.selecciones()
        otra = self.app.otra(self)
        app = self.app
        m = tk.Menu(self, tearoff=0)
        if len(sel) == 1 and sel[0][0] in ("D", "LD"):
            m.add_command(label="Abrir", command=self.doble_clic)
            m.add_separator()
        if sel:
            m.add_command(label="Cortar", accelerator="Ctrl+X",
                          command=lambda: app.copiar(self, True))
            m.add_command(label="Copiar", accelerator="Ctrl+C",
                          command=lambda: app.copiar(self, False))
        hay = "normal" if app.portapapeles else "disabled"
        m.add_command(label="Pegar aquí", accelerator="Ctrl+V", state=hay,
                      command=lambda: app.pegar(self))
        if len(sel) == 1 and sel[0][0] in ("D", "LD"):
            m.add_command(label="Pegar dentro de «%s»" % sel[0][1], state=hay,
                          command=lambda: app.pegar(self, self.ruta_de(sel[0])))
        if sel:
            m.add_separator()
            if len(sel) == 1:
                m.add_command(label="Renombrar", accelerator="F2",
                              command=lambda: app.renombrar(self))
            m.add_command(label="Eliminar (a la papelera)", accelerator="Supr",
                          command=lambda: app.eliminar(self, False))
            m.add_command(label="Eliminar definitivamente…",
                          command=lambda: app.eliminar(self, True))
            m.add_separator()
            m.add_command(label="Enlace simbólico en %s (mismo nombre)" % otra.titulo,
                          command=lambda: app.enlazar(self, False))
            if len(sel) == 1:
                m.add_command(label="Enlace simbólico en %s como…" % otra.titulo,
                              command=lambda: app.enlazar(self, True))
        m.add_separator()
        m.add_command(label="Nueva carpeta…", command=lambda: app.nueva_carpeta(self))
        m.add_command(label="Copiar ruta", command=lambda: app.copiar_ruta(self))
        m.add_command(label="Actualizar", command=self.refrescar)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()


class FilaTrabajo(ttk.Frame):
    def __init__(self, master, app, id_):
        super().__init__(master)
        self.modo = "determinate"
        self.lbl = ttk.Label(self, width=60, anchor="w")
        self.lbl.pack(side="left")
        self.barra = ttk.Progressbar(self, mode="determinate", maximum=100)
        self.barra.pack(side="left", fill="x", expand=True, padx=6)
        self.pct = ttk.Label(self, width=6)
        self.pct.pack(side="left")
        ttk.Button(self, text="Cancelar", command=lambda: app.cancelar(id_)).pack(side="left")

    def actualizar(self, estado, hecho, total, titulo, actual):
        nombre = posixpath.basename(actual)
        texto = titulo + (("  ·  " + nombre) if nombre else "")
        self.lbl.config(text=texto if len(texto) <= 70 else texto[:67] + "…")
        if total > 0:
            if self.modo != "determinate":
                self.barra.stop()
                self.barra.config(mode="determinate")
                self.modo = "determinate"
            pc = min(100.0, hecho * 100.0 / total)
            self.barra["value"] = pc
            self.pct.config(text="%d%%" % pc)
        else:
            if self.modo != "indeterminate":
                self.barra.config(mode="indeterminate")
                self.barra.start(15)
                self.modo = "indeterminate"
            self.pct.config(text="…")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("NAS Explorer")
        self.geometry("1100x620")
        self.conf = {**DEFECTO, **cargar(CONF, {})}
        self.historial = cargar(HIST, [])
        self.con = Conexion()
        self.portapapeles = None   # (modo, [rutas])
        self.filas = {}            # id -> FilaTrabajo
        self.finalizados = set()
        self._tarea = None
        self.activa = None
        self.conectado = self.login()
        if not self.conectado:
            self.destroy()
            return

        menubar = tk.Menu(self)
        archivo = tk.Menu(menubar, tearoff=0)
        archivo.add_command(label="Historial y deshacer…", command=self.ver_historial)
        archivo.add_command(label="Deshacer la última acción", accelerator="Ctrl+Z",
                            command=self.deshacer_ultima)
        archivo.add_separator()
        archivo.add_command(label="Salir", command=self.cerrar)
        menubar.add_cascade(label="Archivo", menu=archivo)
        self.config(menu=menubar)
        self.bind("<Control-z>", lambda _e: self.deshacer_ultima())

        paneles = ttk.Frame(self)
        paneles.pack(fill="both", expand=True, padx=8, pady=8)
        for c in (0, 1):
            paneles.columnconfigure(c, weight=1)
        paneles.rowconfigure(0, weight=1)
        self.z1 = Panel(paneles, self, "Zona 1", self.conf["z1"])
        self.z2 = Panel(paneles, self, "Zona 2", self.conf["z2"])
        self.z1.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        self.z2.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        self.activa = self.z1

        self.zona_trabajos = ttk.Frame(self)
        self.zona_trabajos.pack(fill="x", padx=8)
        self.msg = tk.StringVar(value="Listo. Clic derecho para ver las acciones.")
        ttk.Label(self, textvariable=self.msg, foreground="#555").pack(
            fill="x", padx=10, pady=(2, 8))

        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.z1.ir(self.conf["z1"])
        self.z2.ir(self.conf["z2"])
        self.sondear()

    # ---- conexión
    def login(self):
        d = tk.Toplevel(self)
        d.title("Conectar al NAS")
        d.resizable(False, False)
        host = tk.StringVar(value=self.conf["host"])
        user = tk.StringVar(value=self.conf["usuario"])
        clave = tk.StringVar()
        for i, (t, v, o) in enumerate([("Host", host, ""), ("Usuario", user, ""),
                                       ("Contraseña", clave, "*")]):
            ttk.Label(d, text=t).grid(row=i, column=0, padx=8, pady=4, sticky="e")
            e = ttk.Entry(d, textvariable=v, show=o, width=28)
            e.grid(row=i, column=1, padx=8, pady=4)
            if o:
                e.focus()
        ok = {"v": False}

        def conectar(_e=None):
            try:
                self.con.conectar(host.get().strip(), user.get().strip(), clave.get())
            except Exception as ex:
                messagebox.showerror("Error de conexión", str(ex), parent=d)
                return
            self.conf["host"], self.conf["usuario"] = host.get().strip(), user.get().strip()
            ok["v"] = True
            d.destroy()

        ttk.Button(d, text="Conectar", command=conectar).grid(
            row=3, column=0, columnspan=2, pady=8)
        d.bind("<Return>", conectar)
        d.grab_set()
        self.wait_window(d)
        return ok["v"]

    def cerrar(self):
        if self.filas:
            messagebox.showinfo(
                "Operaciones en curso",
                "Hay operaciones ejecutándose en el NAS.\n"
                "Seguirán aunque cierres; al abrir de nuevo verás su progreso.")
        self.conf["z1"], self.conf["z2"] = self.z1.ruta, self.z2.ruta
        guardar(CONF, self.conf)
        self.destroy()

    # ---- utilidades
    def otra(self, panel):
        return self.z2 if panel is self.z1 else self.z1

    def set_activa(self, panel):
        self.activa = panel

    def aviso(self, texto):
        self.msg.set(texto)

    # ---- trabajos en segundo plano (corren en el NAS)
    def lanzar(self, titulo, ops, undo_de=None):
        id_ = "%s_%03d" % (time.strftime("%Y%m%d_%H%M%S"), int(time.time() * 1000) % 1000)
        d = "%s/%s" % (TMP, id_)
        titulo = titulo.replace("|", "/").replace("\n", " ")
        texto = "".join("\t".join(op) + "\n" for op in ops)
        try:
            self.con.run("mkdir -p {d} && cat > {d}/ops.txt".format(d=q(d)), texto)
            self.con.run(
                "cd {d} && printf '%s' {t} > titulo && printf '%s' {u} > undo_de && "
                "echo PENDIENTE > status && echo '0 0' > progress && : > actual; "
                "nohup sh {tmp}/runner.sh {d} </dev/null >/dev/null 2>&1 &".format(
                    d=q(d), t=q(titulo), u=q(undo_de or ""), tmp=TMP))
        except Exception as ex:
            messagebox.showerror("No se pudo iniciar la operación", str(ex))
            return
        self.aviso("Iniciada: " + titulo)
        self.sondear(400)

    def sondear(self, espera=None):
        if self._tarea:
            self.after_cancel(self._tarea)
            self._tarea = None
        if espera:
            self._tarea = self.after(espera, self.sondear)
            return
        try:
            salida = self.con.run(SONDEO)
        except Exception:
            self._tarea = self.after(4000, self.sondear)
            return
        vistos = set()
        for linea in salida.splitlines():
            p = linea.split("|", 6)
            if p[0] != "J" or len(p) < 7:
                continue
            _, id_, estado, hecho, total, titulo, actual = p
            if id_ in self.finalizados:
                continue
            vistos.add(id_)
            if id_ not in self.filas:
                fila = FilaTrabajo(self.zona_trabajos, self, id_)
                fila.pack(fill="x", pady=1)
                self.filas[id_] = fila
            try:
                self.filas[id_].actualizar(estado, int(hecho), int(total), titulo, actual)
            except ValueError:
                pass
            if estado in ("DONE", "ERROR", "CANCELLED"):
                self.finalizar(id_, estado, titulo)
        for id_ in list(self.filas):
            if id_ not in vistos:
                self.filas.pop(id_).destroy()
        self._tarea = self.after(1200 if self.filas else 4000, self.sondear)

    def finalizar(self, id_, estado, titulo):
        self.finalizados.add(id_)
        d = "%s/%s" % (TMP, id_)
        try:
            datos = self.con.run(
                "cd {d} && cat done.log; echo '@@E'; cat errors; echo '@@U'; cat undo_de".format(
                    d=q(d)))
            self.con.run("rm -rf " + q(d))
        except Exception as ex:
            messagebox.showerror("Error leyendo el resultado", str(ex))
            return
        ops_txt, resto = datos.split("@@E\n", 1)
        errores, und = resto.split("@@U\n", 1)
        ops = [tuple((l.split("\t") + ["", ""])[:3]) for l in ops_txt.splitlines() if l]
        if und.strip():
            if estado == "DONE":
                for h in self.historial:
                    if h["id"] == und.strip():
                        h["deshecho"] = True
        elif ops:
            inv = [inversa(*o) for o in reversed(ops)]
            self.historial.append({
                "id": id_, "ts": time.strftime("%Y-%m-%d %H:%M"), "titulo": titulo,
                "estado": estado, "ops": ops, "deshecho": False,
                "inversa": [] if None in inv else inv})
            self.historial = self.historial[-200:]
        guardar(HIST, self.historial)
        if id_ in self.filas:
            self.filas.pop(id_).destroy()
        self.z1.refrescar()
        self.z2.refrescar()
        if errores.strip():
            messagebox.showwarning("Terminó con avisos", titulo + "\n\n" + errores.strip())
        self.aviso(("Terminado: " if estado == "DONE" else "Finalizado con avisos: ") + titulo)

    def cancelar(self, id_):
        try:
            self.con.run("touch {d}/cancel".format(d=q("%s/%s" % (TMP, id_))))
            self.aviso("Cancelando… (termina el elemento actual)")
        except Exception as ex:
            messagebox.showerror("Error", str(ex))

    # ---- acciones del menú contextual
    def copiar(self, panel, cortar):
        sel = panel.selecciones()
        if not sel:
            return "break"
        self.portapapeles = ("cortar" if cortar else "copiar", [panel.ruta_de(i) for i in sel])
        self.aviso("%d elemento(s) %s" % (len(sel), "cortados" if cortar else "copiados"))
        return "break"

    def pegar(self, panel, destino=None):
        if not self.portapapeles:
            return "break"
        modo, rutas = self.portapapeles
        destino = destino or panel.ruta
        ops = []
        for r in rutas:
            if destino == r or destino.startswith(r.rstrip("/") + "/"):
                messagebox.showwarning("No se puede", "No puedes pegar una carpeta dentro de sí misma.")
                return "break"
            if modo == "cortar" and posixpath.dirname(r) == destino:
                continue  # moverlo a donde ya está no hace nada
            ops.append(("MOVE" if modo == "cortar" else "COPY", r, destino))
        if ops:
            verbo = "Mover" if modo == "cortar" else "Copiar"
            self.lanzar("%s %d elemento(s) → %s" % (verbo, len(ops), posixpath.basename(destino) or "/"), ops)
        if modo == "cortar":
            self.portapapeles = None
        return "break"

    def renombrar(self, panel):
        sel = panel.selecciones()
        if len(sel) != 1:
            return "break"
        viejo = sel[0][1]
        nuevo = simpledialog.askstring("Renombrar", "Nuevo nombre:", initialvalue=viejo, parent=self)
        if not nuevo or nuevo.strip() == viejo:
            return "break"
        nuevo = nuevo.strip()
        if not nombre_valido(nuevo):
            messagebox.showwarning("Nombre", "Nombre no válido (sin / ni |).")
            return "break"
        if any(n == nuevo for _t, n, _d in panel.items):
            messagebox.showwarning("Ya existe", "Ya hay algo llamado '%s' aquí." % nuevo)
            return "break"
        self.lanzar("Renombrar «%s» → «%s»" % (viejo, nuevo),
                    [("MVX", panel.ruta_de(sel[0]), posixpath.join(panel.ruta, nuevo), )])
        return "break"

    def nueva_carpeta(self, panel):
        nombre = simpledialog.askstring("Nueva carpeta", "Nombre:", parent=self)
        if not nombre:
            return
        nombre = nombre.strip()
        if not nombre_valido(nombre):
            messagebox.showwarning("Nombre", "Nombre no válido (sin / ni |).")
            return
        if any(n == nombre for _t, n, _d in panel.items):
            messagebox.showwarning("Ya existe", "Ya hay algo llamado '%s' aquí." % nombre)
            return
        self.lanzar("Nueva carpeta «%s»" % nombre, [("MKDIR", posixpath.join(panel.ruta, nombre), "")])

    def eliminar(self, panel, definitivo):
        sel = panel.selecciones()
        if not sel:
            return "break"
        rutas = [panel.ruta_de(i) for i in sel]
        if any(len(r.strip("/").split("/")) < 3 for r in rutas):
            messagebox.showwarning("Protegido", "No se eliminan carpetas raíz de volumen o recurso compartido.")
            return "break"
        if definitivo:
            if not messagebox.askyesno(
                    "Eliminar definitivamente",
                    "Se borrarán %d elemento(s) SIN posibilidad de deshacer.\n¿Continuar?" % len(rutas),
                    icon="warning"):
                return "break"
            self.lanzar("Eliminar definitivamente %d elemento(s)" % len(rutas),
                        [("RMTREE", r, "") for r in rutas])
        else:
            self.lanzar("Eliminar %d elemento(s) (papelera)" % len(rutas),
                        [("TRASH", r, "") for r in rutas])
        return "break"

    def copiar_ruta(self, panel):
        sel = panel.selecciones()
        texto = panel.ruta_de(sel[0]) if sel else panel.ruta
        self.clipboard_clear()
        self.clipboard_append(texto)
        self.aviso("Ruta copiada: " + texto)

    # ---- enlaces simbólicos
    def preguntar_conflicto(self, nombre, zona):
        d = tk.Toplevel(self)
        d.title("La carpeta ya existe")
        d.transient(self)
        d.resizable(False, False)
        ttk.Label(d, justify="left", text=(
            "Ya existe una carpeta real llamada '%s' en %s.\n¿Qué quieres hacer?" % (nombre, zona))
        ).pack(padx=14, pady=10)
        r = {"v": None}

        def elegir(v):
            r["v"] = v
            d.destroy()

        ttk.Button(d, command=lambda: elegir("mezclar"), text=(
            "Mezclar: enlazar el CONTENIDO dentro de la carpeta existente\n"
            "(conserva lo que ya hay; omite los nombres repetidos)")
        ).pack(fill="x", padx=14, pady=3)
        ttk.Button(d, command=lambda: elegir("reemplazar"), text=(
            "Reemplazar: renombrar la carpeta actual a NOMBRE_old_fecha\n"
            "y crear un enlace a la carpeta completa")
        ).pack(fill="x", padx=14, pady=3)
        ttk.Button(d, text="Cancelar", command=d.destroy).pack(pady=(3, 10))
        d.grab_set()
        self.wait_window(d)
        return r["v"]

    def enlazar(self, panel, como):
        otra = self.otra(panel)
        sel = panel.selecciones()
        if not sel:
            return
        existentes = {n: t for t, n, _d in otra.items}
        ops, omitidos = [], []
        for it in sel:
            src = panel.ruta_de(it)
            nombre = it[1]
            if como:
                nombre = simpledialog.askstring("Enlace simbólico", "Nombre del enlace:",
                                                initialvalue=nombre, parent=self)
                if not nombre:
                    return
                nombre = nombre.strip()
                if not nombre_valido(nombre):
                    messagebox.showwarning("Nombre", "Nombre no válido (sin / ni |).")
                    return
            enlace = posixpath.join(otra.ruta, nombre)
            if nombre in existentes:
                if existentes[nombre] == "D" and it[0] in ("D", "LD") and not como:
                    op = self.preguntar_conflicto(nombre, otra.titulo)
                    if op == "mezclar":
                        try:
                            nuevos = self.ops_mezclar(src, enlace)
                        except Exception as ex:
                            messagebox.showerror("Error", str(ex))
                            return
                        if not nuevos:
                            messagebox.showinfo("Nada que hacer", "Todo el contenido ya estaba enlazado.")
                        ops += nuevos
                    elif op == "reemplazar":
                        ops.append(("MVX", enlace, enlace + "_old_" + time.strftime("%Y%m%d_%H%M%S")))
                        ops.append(("LN", posixpath.relpath(src, otra.ruta), enlace))
                    else:
                        return
                else:
                    omitidos.append(nombre)
                continue
            ops.append(("LN", posixpath.relpath(src, otra.ruta), enlace))
        if omitidos:
            messagebox.showwarning("Omitidos", "Ya existían (no se tocaron):\n" + "\n".join(omitidos))
        if ops:
            self.lanzar("Enlazar %d elemento(s) en %s" % (len(ops), otra.titulo), ops)

    def ops_mezclar(self, src, enlace):
        ya = {n for _t, n, _d in listar(self.con, enlace)}
        return [("LN", posixpath.relpath(posixpath.join(src, n), enlace), posixpath.join(enlace, n))
                for _t, n, _d in listar(self.con, src) if n not in ya]

    # ---- historial / deshacer
    def deshacer(self, h):
        if h["deshecho"]:
            messagebox.showinfo("Deshacer", "Esa acción ya estaba deshecha.")
            return
        if not h["inversa"]:
            messagebox.showinfo("Deshacer", "Esa acción no se puede deshacer (borrado definitivo).")
            return
        if messagebox.askyesno("Deshacer", "¿Deshacer: %s?" % h["titulo"]):
            self.lanzar("Deshacer: " + h["titulo"], [tuple(o) for o in h["inversa"]], undo_de=h["id"])

    def deshacer_ultima(self):
        for h in reversed(self.historial):
            if h["inversa"] and not h["deshecho"]:
                self.deshacer(h)
                return
        messagebox.showinfo("Deshacer", "No hay nada que deshacer.")

    def ver_historial(self):
        v = tk.Toplevel(self)
        v.title("Historial")
        v.geometry("780x380")
        tv = ttk.Treeview(v, columns=("fecha", "accion", "estado"), show="headings",
                          selectmode="browse")
        for c, t, w in (("fecha", "Fecha", 130), ("accion", "Acción", 460), ("estado", "Estado", 150)):
            tv.heading(c, text=t)
            tv.column(c, width=w)
        for h in reversed(self.historial):
            if h["deshecho"]:
                est = "Deshecha"
            elif not h["inversa"]:
                est = "No deshacible"
            else:
                est = "Hecha" if h["estado"] == "DONE" else "Con avisos"
            tv.insert("", "end", iid=h["id"], values=(h["ts"], h["titulo"], est))
        tv.pack(fill="both", expand=True, padx=8, pady=8)

        def deshacer_sel():
            s = tv.selection()
            if s:
                h = next(x for x in self.historial if x["id"] == s[0])
                v.destroy()
                self.deshacer(h)

        ttk.Button(v, text="Deshacer la seleccionada", command=deshacer_sel).pack(pady=(0, 8))


if __name__ == "__main__":
    app = App()
    if app.conectado:
        app.mainloop()
