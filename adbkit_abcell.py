"""
AdbKit v2.0 - ABCell
Herramienta de servicio para tecnicos: ADB, fastboot, anti-malware,
informacion del equipo, IMEI y pantalla en tiempo real (scrcpy).
"""
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox, filedialog
import subprocess
import threading
import queue
import time
import re
import os
import sys
import io
import shutil
import datetime

try:
    from PIL import Image
except ImportError:  # el visor de respaldo necesita Pillow
    Image = None

VERSION = "2.0"

# ----------------------------------------------------------------------
# Estilo
# ----------------------------------------------------------------------
BG = "#0a0e1a"
PANEL = "#0f1526"
CARD = "#151d33"
BORDE = "#22304f"
CYAN = "#00e5ff"
VIOLETA = "#7c4dff"
VERDE = "#00e676"
ROJO = "#ff5252"
AMBAR = "#ffb300"
TEXTO = "#e6edf7"
TEXTO_SUAVE = "#8a97b5"

COLORES_BOTON = {
    "primario": (CYAN, "#00b8d4", "#001018"),
    "ok": (VERDE, "#00c853", "#00140a"),
    "peligro": (ROJO, "#d32f2f", "#ffffff"),
    "warn": (AMBAR, "#ff8f00", "#1a0f00"),
    "violeta": (VIOLETA, "#651fff", "#ffffff"),
    "suave": ("#25304a", "#34426a", TEXTO),
}

LISTA_BLANCA = {
    "com.android.systemui",
    "com.google.android.apps.nexuslauncher",
    "com.sec.android.app.launcher",
    "com.miui.home",
    "com.android.settings",
    "com.android.vending",
    "com.google.android.gms",
}

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


# ----------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------
def directorio_base():
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def buscar_herramienta(nombre):
    exe = nombre + (".exe" if os.name == "nt" else "")
    for sub in ("", "scrcpy", "platform-tools"):
        ruta = os.path.join(directorio_base(), sub, exe)
        if os.path.exists(ruta):
            return ruta
    return shutil.which(nombre)


def carpeta_salida(sub=""):
    ruta = os.path.join(os.path.expanduser("~"), "AdbKit_ABCell", sub)
    os.makedirs(ruta, exist_ok=True)
    return ruta


def luhn_valido(numero):
    total = 0
    for i, d in enumerate(reversed(numero)):
        d = int(d)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def extraer_imei(texto):
    """Interpreta la salida 'Parcel(...)' de service call iphonesubinfo."""
    cadenas = re.findall(r"'([^']*)'", texto)
    digitos = re.sub(r"\D", "", "".join(cadenas))
    if len(digitos) >= 15 and luhn_valido(digitos[:15]):
        return digitos[:15]
    return None


# ----------------------------------------------------------------------
# Capa ADB / fastboot
# ----------------------------------------------------------------------
class Adb:
    def __init__(self):
        self.adb = buscar_herramienta("adb") or "adb"
        self.fastboot = buscar_herramienta("fastboot")
        self.scrcpy = buscar_herramienta("scrcpy")
        self.serial = None

    @staticmethod
    def flags():
        return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

    def _run(self, cmd, timeout=15, binario=False):
        vacio = b"" if binario else ""
        try:
            r = subprocess.run(
                cmd, capture_output=True, timeout=timeout, creationflags=self.flags()
            )
            if binario:
                return r.stdout, r.stderr.decode("utf-8", "replace").strip()
            return (
                r.stdout.decode("utf-8", "replace").strip(),
                r.stderr.decode("utf-8", "replace").strip(),
            )
        except FileNotFoundError:
            return vacio, f"No se encontro {os.path.basename(cmd[0])}"
        except subprocess.TimeoutExpired:
            return vacio, "Tiempo de espera agotado"
        except Exception as e:
            return vacio, str(e)

    def cmd(self, args, timeout=15, binario=False, con_serial=True):
        base = [self.adb]
        if con_serial and self.serial:
            base += ["-s", self.serial]
        return self._run(base + args, timeout, binario)

    def shell(self, comando, timeout=15):
        return self.cmd(["shell", comando], timeout)

    def prop(self, nombre):
        out, _ = self.shell(f"getprop {nombre}")
        return out.strip()

    def fb(self, args, timeout=30):
        if not self.fastboot:
            return "", "No se encontro fastboot.exe (copialo a la carpeta scrcpy)."
        base = [self.fastboot]
        if self.serial:
            base += ["-s", self.serial]
        out, err = self._run(base + args, timeout)
        return out, err

    def listar(self):
        """Devuelve [(serial, modo)] para ADB y fastboot."""
        equipos = []
        out, _ = self._run([self.adb, "devices"], 8)
        for linea in out.splitlines()[1:]:
            partes = linea.split()
            if len(partes) >= 2:
                equipos.append((partes[0], partes[1]))
        if self.fastboot:
            out, _ = self._run([self.fastboot, "devices"], 8)
            for linea in out.splitlines():
                partes = linea.split()
                if len(partes) >= 2 and partes[1] == "fastboot":
                    equipos.append((partes[0], "fastboot"))
        return equipos


# ----------------------------------------------------------------------
# Ventanas auxiliares
# ----------------------------------------------------------------------
class VisorPantalla(ctk.CTkToplevel):
    """Visor de respaldo (screencap periodico) cuando no hay scrcpy."""

    def __init__(self, app, fps):
        super().__init__(app.root)
        self.app = app
        self.title("Pantalla en vivo (modo respaldo)")
        self.configure(fg_color=BG)
        self.activo = True
        self.fps = max(1, fps)
        self.label = ctk.CTkLabel(self, text="Conectando...", text_color=TEXTO_SUAVE)
        self.label.pack(padx=10, pady=10)
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        threading.Thread(target=self.bucle, daemon=True).start()

    def cerrar(self):
        self.activo = False
        self.destroy()

    def bucle(self):
        while self.activo:
            t0 = time.time()
            datos, _ = self.app.adb.cmd(["exec-out", "screencap", "-p"], 10, binario=True)
            if datos[:4] == b"\x89PNG" and Image is not None:
                try:
                    img = Image.open(io.BytesIO(datos))
                    img.thumbnail((900, 800))
                    self.app.ui(self.mostrar, img)
                except Exception:
                    pass
            time.sleep(max(0.0, 1.0 / self.fps - (time.time() - t0)))

    def mostrar(self, img):
        if not self.activo:
            return
        imagen = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
        self.label.configure(image=imagen, text="")
        self.label.image = imagen


class VisorLogcat(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Logcat en vivo")
        self.geometry("900x520")
        self.configure(fg_color=BG)
        self.proc = None
        self.activo = True
        barra = ctk.CTkFrame(self, fg_color=PANEL)
        barra.pack(fill="x", padx=10, pady=10)
        self.filtro = ctk.CTkEntry(barra, placeholder_text="Filtrar texto (ej. error, ads, paquete)")
        self.filtro.pack(side="left", fill="x", expand=True, padx=8, pady=8)
        app.boton(barra, "Limpiar", self.limpiar, "suave", 90).pack(side="left", padx=4)
        self.texto = ctk.CTkTextbox(self, fg_color="#070a14", text_color="#c8d3ea",
                                    font=ctk.CTkFont(family="Consolas", size=11))
        self.texto.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        threading.Thread(target=self.leer, daemon=True).start()

    def limpiar(self):
        self.texto.delete("1.0", "end")

    def cerrar(self):
        self.activo = False
        try:
            if self.proc:
                self.proc.terminate()
        except Exception:
            pass
        self.destroy()

    def leer(self):
        base = [self.app.adb.adb]
        if self.app.adb.serial:
            base += ["-s", self.app.adb.serial]
        try:
            self.proc = subprocess.Popen(
                base + ["logcat", "-v", "time"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                creationflags=Adb.flags(),
            )
            for linea in self.proc.stdout:
                if not self.activo:
                    break
                filtro = self.filtro.get().strip().lower()
                if filtro and filtro not in linea.lower():
                    continue
                self.app.ui(self.agregar, linea)
        except Exception as e:
            self.app.ui(self.agregar, f"Error: {e}\n")

    def agregar(self, linea):
        if not self.activo:
            return
        self.texto.insert("end", linea)
        if int(self.texto.index("end-1c").split(".")[0]) > 3000:
            self.texto.delete("1.0", "500.0")
        self.texto.see("end")


# ----------------------------------------------------------------------
# Aplicacion
# ----------------------------------------------------------------------
class AdbKitApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"AdbKit {VERSION} - ABCell")
        self.root.geometry("1180x760")
        self.root.minsize(1000, 680)
        self.root.configure(fg_color=BG)

        self.adb = Adb()
        self.cola = queue.Queue()
        self.activo = True
        self.monitoreando = False
        self.modo = None
        self.mapa = {}
        self.items = []
        self.visibles = []
        self.ultimo_estado = None
        self.resumen = {}
        self.paginas = {}
        self.botones_nav = {}

        self.construir()
        self.root.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.root.after(40, self.procesar_cola)
        threading.Thread(target=self.bucle_estado, daemon=True).start()

        self.log("AdbKit listo. Conecta el equipo con Depuracion USB activada.", "info")
        if not shutil.which(self.adb.adb) and not os.path.exists(self.adb.adb):
            self.log("No se encontro adb.exe. Coloca la carpeta scrcpy junto al programa.", "error")
        if not self.adb.scrcpy:
            self.log("scrcpy no encontrado: la pantalla en vivo usara el modo de respaldo.", "warn")

    # ------------------------------------------------------------------
    # Infraestructura
    # ------------------------------------------------------------------
    def ui(self, fn, *args):
        self.cola.put((fn, args))

    def procesar_cola(self):
        try:
            while True:
                fn, args = self.cola.get_nowait()
                try:
                    fn(*args)
                except Exception as e:
                    print("UI error:", e)
        except queue.Empty:
            pass
        if self.activo:
            self.root.after(40, self.procesar_cola)

    def tarea(self, fn, *args):
        threading.Thread(target=self._seguro, args=(fn,) + args, daemon=True).start()

    def _seguro(self, fn, *args):
        try:
            fn(*args)
        except Exception as e:
            self.log(f"Error inesperado: {e}", "error")

    def cerrar(self):
        self.activo = False
        self.monitoreando = False
        self.root.destroy()

    def log(self, mensaje, nivel="info"):
        self.ui(self._log, mensaje, nivel)

    def _log(self, mensaje, nivel):
        marcas = {"info": "•", "ok": "✔", "warn": "▲", "error": "✖", "cmd": "›"}
        hora = datetime.datetime.now().strftime("%H:%M:%S")
        self.consola.configure(state="normal")
        self.consola.insert("end", f"[{hora}] {marcas.get(nivel, '•')} {mensaje}\n", nivel)
        self.consola.see("end")
        self.consola.configure(state="disabled")

    def boton(self, padre, texto, comando, tipo="suave", ancho=150):
        fg, hover, tc = COLORES_BOTON[tipo]
        return ctk.CTkButton(
            padre, text=texto, command=comando, fg_color=fg, hover_color=hover,
            text_color=tc, corner_radius=10, height=36, width=ancho,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )

    def tarjeta(self, padre, titulo, subtitulo=None):
        marco = ctk.CTkFrame(padre, fg_color=CARD, corner_radius=14,
                             border_width=1, border_color=BORDE)
        ctk.CTkLabel(marco, text=titulo, text_color=CYAN, anchor="w",
                     font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold")
                     ).pack(fill="x", padx=16, pady=(12, 0))
        if subtitulo:
            ctk.CTkLabel(marco, text=subtitulo, text_color=TEXTO_SUAVE, anchor="w",
                         justify="left", wraplength=760,
                         font=ctk.CTkFont(family="Segoe UI", size=11)
                         ).pack(fill="x", padx=16, pady=(0, 2))
        return marco

    def rejilla(self, padre, botones, columnas=3):
        cont = ctk.CTkFrame(padre, fg_color="transparent")
        cont.pack(fill="x", padx=12, pady=(6, 12))
        for i, (texto, cmd, tipo) in enumerate(botones):
            self.boton(cont, texto, cmd, tipo, 200).grid(
                row=i // columnas, column=i % columnas, padx=4, pady=4, sticky="ew")
        for c in range(columnas):
            cont.grid_columnconfigure(c, weight=1)

    # ------------------------------------------------------------------
    # Estructura general
    # ------------------------------------------------------------------
    def construir(self):
        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

        # Barra lateral
        lateral = ctk.CTkFrame(self.root, fg_color=PANEL, corner_radius=0, width=210)
        lateral.grid(row=0, column=0, sticky="ns")
        lateral.grid_propagate(False)
        ctk.CTkLabel(lateral, text="⚡ AdbKit", text_color=CYAN,
                     font=ctk.CTkFont(family="Segoe UI", size=24, weight="bold")
                     ).pack(anchor="w", padx=20, pady=(22, 0))
        ctk.CTkLabel(lateral, text=f"ABCell · v{VERSION}", text_color=TEXTO_SUAVE,
                     font=ctk.CTkFont(family="Segoe UI", size=11)
                     ).pack(anchor="w", padx=22, pady=(0, 18))

        secciones = [
            ("inicio", "🏠  Inicio"),
            ("info", "📋  Información / IMEI"),
            ("reinicios", "🔄  Reinicios y modos"),
            ("pantalla", "🖥  Pantalla en vivo"),
            ("malware", "🛡  Anti-Malware"),
            ("utilidades", "🧰  Utilidades"),
        ]
        for clave, texto in secciones:
            b = ctk.CTkButton(
                lateral, text=texto, anchor="w", height=40, corner_radius=10,
                fg_color="transparent", hover_color="#1c2745", text_color=TEXTO,
                font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
                command=lambda c=clave: self.mostrar(c))
            b.pack(fill="x", padx=12, pady=2)
            self.botones_nav[clave] = b

        ctk.CTkLabel(lateral, text="DISPOSITIVO", text_color=TEXTO_SUAVE,
                     font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold")
                     ).pack(side="bottom", anchor="w", padx=20, pady=(0, 14))
        self.menu_disp = ctk.CTkOptionMenu(
            lateral, values=["Sin dispositivo"], command=self.elegir_dispositivo,
            fg_color=CARD, button_color=VIOLETA, button_hover_color="#651fff")
        self.menu_disp.pack(side="bottom", fill="x", padx=14, pady=(0, 4))

        # Contenido
        derecha = ctk.CTkFrame(self.root, fg_color=BG, corner_radius=0)
        derecha.grid(row=0, column=1, sticky="nsew")
        derecha.grid_columnconfigure(0, weight=1)
        derecha.grid_rowconfigure(1, weight=1)

        cabecera = ctk.CTkFrame(derecha, fg_color="transparent")
        cabecera.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 6))
        self.titulo_pagina = ctk.CTkLabel(
            cabecera, text="Inicio", text_color=TEXTO,
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"))
        self.titulo_pagina.pack(side="left")
        self.pildora = ctk.CTkLabel(
            cabecera, text="● Buscando...", text_color="#000000", fg_color=AMBAR,
            corner_radius=14, width=300, height=28,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"))
        self.pildora.pack(side="right")

        contenedor = ctk.CTkFrame(derecha, fg_color="transparent")
        contenedor.grid(row=1, column=0, sticky="nsew", padx=20, pady=4)
        contenedor.grid_columnconfigure(0, weight=1)
        contenedor.grid_rowconfigure(0, weight=1)

        for clave, constructor in [
            ("inicio", self.pagina_inicio),
            ("info", self.pagina_info),
            ("reinicios", self.pagina_reinicios),
            ("pantalla", self.pagina_pantalla),
            ("malware", self.pagina_malware),
            ("utilidades", self.pagina_utilidades),
        ]:
            marco = ctk.CTkFrame(contenedor, fg_color="transparent")
            marco.grid(row=0, column=0, sticky="nsew")
            constructor(marco)
            self.paginas[clave] = marco

        # Consola
        marco_consola = ctk.CTkFrame(derecha, fg_color=CARD, corner_radius=14,
                                     border_width=1, border_color=BORDE)
        marco_consola.grid(row=2, column=0, sticky="ew", padx=20, pady=(6, 16))
        fila = ctk.CTkFrame(marco_consola, fg_color="transparent")
        fila.pack(fill="x", padx=12, pady=(8, 0))
        ctk.CTkLabel(fila, text="CONSOLA", text_color=TEXTO_SUAVE,
                     font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold")).pack(side="left")
        b1 = self.boton(fila, "Guardar log", self.guardar_log, "suave", 100)
        b1.configure(height=24)
        b1.pack(side="right", padx=2)
        b2 = self.boton(fila, "Limpiar", self.limpiar_log, "suave", 80)
        b2.configure(height=24)
        b2.pack(side="right", padx=2)
        self.consola = ctk.CTkTextbox(
            marco_consola, height=150, fg_color="#070a14", text_color="#c8d3ea",
            font=ctk.CTkFont(family="Consolas", size=11), state="disabled")
        self.consola.pack(fill="x", padx=10, pady=(4, 10))
        for nivel, color in [("info", "#c8d3ea"), ("ok", VERDE), ("warn", AMBAR),
                             ("error", ROJO), ("cmd", CYAN)]:
            self.consola.tag_config(nivel, foreground=color)

        self.mostrar("inicio")

    def mostrar(self, clave):
        nombres = {
            "inicio": "Inicio", "info": "Información del equipo",
            "reinicios": "Reinicios y modos", "pantalla": "Pantalla en vivo",
            "malware": "Anti-Malware", "utilidades": "Utilidades",
        }
        self.paginas[clave].tkraise()
        self.titulo_pagina.configure(text=nombres[clave])
        for k, b in self.botones_nav.items():
            b.configure(fg_color="#1c2745" if k == clave else "transparent")

    def limpiar_log(self):
        self.consola.configure(state="normal")
        self.consola.delete("1.0", "end")
        self.consola.configure(state="disabled")

    def guardar_log(self):
        ruta = filedialog.asksaveasfilename(
            defaultextension=".txt", filetypes=[("Texto", "*.txt")],
            initialfile=f"log_{datetime.datetime.now():%Y%m%d_%H%M%S}.txt")
        if ruta:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(self.consola.get("1.0", "end"))
            self.log(f"Log guardado en {ruta}", "ok")

    # ------------------------------------------------------------------
    # Estado de conexion
    # ------------------------------------------------------------------
    def bucle_estado(self):
        while self.activo:
            lista = self.adb.listar()
            self.ui(self.actualizar_estado, lista)
            time.sleep(3)

    def actualizar_estado(self, lista):
        etiquetas = [f"{s} · {m}" for s, m in lista]
        self.mapa = dict(zip(etiquetas, lista))
        seriales = [s for s, _ in lista]
        if self.adb.serial not in seriales:
            self.adb.serial = seriales[0] if seriales else None
        actual = None
        for etiqueta, (s, m) in self.mapa.items():
            if s == self.adb.serial:
                actual = etiqueta
                self.modo = m
                break
        if not actual:
            self.modo = None
        self.menu_disp.configure(values=etiquetas or ["Sin dispositivo"])
        self.menu_disp.set(actual or "Sin dispositivo")

        if self.modo == "device":
            self.modo = "adb"
        textos = {
            "adb": (f"● Conectado · {self.adb.serial}", VERDE),
            "unauthorized": ("● Autoriza la depuración USB en el teléfono", AMBAR),
            "offline": ("● Equipo sin respuesta (offline)", AMBAR),
            "fastboot": ("● Modo Fastboot", VIOLETA),
            "recovery": ("● Modo Recovery", CYAN),
            "sideload": ("● Modo Sideload", CYAN),
        }
        texto, color = textos.get(self.modo, ("● Sin dispositivo", ROJO))
        self.pildora.configure(
            text=texto, fg_color=color,
            text_color="#000000" if color != VIOLETA else "#ffffff")

        estado = (self.adb.serial, self.modo)
        if estado != self.ultimo_estado:
            self.ultimo_estado = estado
            if self.modo == "adb":
                self.tarea(self.cargar_resumen)

    def elegir_dispositivo(self, etiqueta):
        if etiqueta in self.mapa:
            self.adb.serial, self.modo = self.mapa[etiqueta]
            if self.modo == "device":
                self.modo = "adb"
            self.ultimo_estado = None

    def requiere(self, *modos):
        if self.modo in modos:
            return True
        esperado = " / ".join(modos)
        self.log(f"Acción no disponible: el equipo debe estar en modo {esperado}.", "warn")
        return False

    # ------------------------------------------------------------------
    # Pagina: Inicio
    # ------------------------------------------------------------------
    def pagina_inicio(self, padre):
        padre.grid_columnconfigure(0, weight=1)
        tarjeta = self.tarjeta(padre, "Equipo conectado", "Resumen rápido del dispositivo activo")
        tarjeta.grid(row=0, column=0, sticky="ew", pady=6)
        cuadricula = ctk.CTkFrame(tarjeta, fg_color="transparent")
        cuadricula.pack(fill="x", padx=16, pady=(6, 14))
        for i, clave in enumerate(["Marca", "Modelo", "Android", "Batería", "Serie"]):
            caja = ctk.CTkFrame(cuadricula, fg_color=PANEL, corner_radius=12)
            caja.grid(row=0, column=i, padx=5, sticky="ew")
            cuadricula.grid_columnconfigure(i, weight=1)
            ctk.CTkLabel(caja, text=clave.upper(), text_color=TEXTO_SUAVE,
                         font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold")
                         ).pack(anchor="w", padx=12, pady=(8, 0))
            etiqueta = ctk.CTkLabel(caja, text="—", text_color=TEXTO, anchor="w",
                                    font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"))
            etiqueta.pack(anchor="w", padx=12, pady=(0, 8))
            self.resumen[clave] = etiqueta

        acciones = self.tarjeta(padre, "Acciones rápidas")
        acciones.grid(row=1, column=0, sticky="ew", pady=6)
        self.rejilla(acciones, [
            ("📋 Leer información completa", lambda: (self.mostrar("info"), self.tarea(self.leer_info)), "primario"),
            ("🔢 Leer IMEI", lambda: (self.mostrar("info"), self.tarea(self.leer_imei)), "primario"),
            ("🖥 Ver pantalla en vivo", self.lanzar_pantalla, "violeta"),
            ("🔄 Reinicio normal", lambda: self.tarea(self.reiniciar_adb, "", "normal"), "suave"),
            ("🛡 Cazador anti-adware", lambda: self.mostrar("malware"), "warn"),
            ("📸 Captura de pantalla", lambda: self.tarea(self.captura), "suave"),
        ])

    def cargar_resumen(self):
        g = self.adb.prop
        bateria = self.leer_bateria().get("nivel", "?")
        datos = {
            "Marca": g("ro.product.manufacturer").upper() or "—",
            "Modelo": g("ro.product.model") or "—",
            "Android": g("ro.build.version.release") or "—",
            "Batería": f"{bateria}%",
            "Serie": self.adb.serial or "—",
        }
        self.ui(self.pintar_resumen, datos)

    def pintar_resumen(self, datos):
        for k, v in datos.items():
            self.resumen[k].configure(text=v)

    # ------------------------------------------------------------------
    # Pagina: Informacion / IMEI
    # ------------------------------------------------------------------
    def pagina_info(self, padre):
        padre.grid_columnconfigure(0, weight=1)
        padre.grid_rowconfigure(1, weight=1)
        barra = self.tarjeta(padre, "Lectura del equipo")
        barra.grid(row=0, column=0, sticky="ew", pady=6)
        self.rejilla(barra, [
            ("📋 Leer información", lambda: self.tarea(self.leer_info), "primario"),
            ("🔢 Leer IMEI", lambda: self.tarea(self.leer_imei), "primario"),
            ("📞 Abrir marcador *#06#", lambda: self.tarea(self.marcar_imei), "suave"),
            ("📄 Copiar", self.copiar_info, "suave"),
            ("💾 Exportar reporte .txt", self.exportar_info, "ok"),
        ], 5)
        self.texto_info = ctk.CTkTextbox(
            padre, fg_color="#070a14", text_color="#c8d3ea", corner_radius=14,
            font=ctk.CTkFont(family="Consolas", size=12))
        self.texto_info.grid(row=1, column=0, sticky="nsew", pady=6)

    def leer_bateria(self):
        out, _ = self.shell("dumpsys battery")
        datos = {}
        mapa_salud = {"2": "Buena", "3": "Sobrecalentada", "4": "Dañada",
                      "5": "Sobrevoltaje", "6": "Falla", "7": "Fría"}
        m = re.search(r"level:\s*(\d+)", out)
        if m:
            datos["nivel"] = m.group(1)
        m = re.search(r"temperature:\s*(\d+)", out)
        if m:
            datos["temp"] = f"{int(m.group(1)) / 10:.1f} °C"
        m = re.search(r"health:\s*(\d+)", out)
        if m:
            datos["salud"] = mapa_salud.get(m.group(1), m.group(1))
        return datos

    def shell(self, comando):
        return self.adb.shell(comando)

    def reunir_info(self):
        g = self.adb.prop
        d = []
        d.append(("Marca", g("ro.product.manufacturer").upper()))
        d.append(("Modelo", g("ro.product.model")))
        comercial = g("ro.product.marketname") or g("ro.product.vendor.marketname")
        if comercial:
            d.append(("Nombre comercial", comercial))
        d.append(("Codename", g("ro.product.device")))
        d.append(("Android", f"{g('ro.build.version.release')} (SDK {g('ro.build.version.sdk')})"))
        d.append(("Parche de seguridad", g("ro.build.version.security_patch")))
        d.append(("Build", g("ro.build.display.id")))
        d.append(("Número de serie", g("ro.serialno") or (self.adb.serial or "")))
        d.append(("Arquitectura", g("ro.product.cpu.abi")))
        d.append(("Plataforma", g("ro.board.platform")))

        bloqueo = g("ro.boot.flash.locked")
        estado_bl = {"1": "Bloqueado", "0": "Desbloqueado"}.get(bloqueo, "Desconocido")
        d.append(("Bootloader", estado_bl))
        verif = g("ro.boot.verifiedbootstate")
        if verif:
            d.append(("Verified boot", verif))

        out, _ = self.shell("grep MemTotal /proc/meminfo")
        m = re.search(r"(\d+)", out)
        if m:
            d.append(("RAM total", f"{int(m.group(1)) / 1024 / 1024:.1f} GB"))
        out, _ = self.shell("df -h /data")
        lineas = [l for l in out.splitlines() if l.strip()]
        if len(lineas) >= 2:
            c = lineas[-1].split()
            if len(c) >= 4:
                d.append(("Almacenamiento (/data)", f"total {c[1]} · usado {c[2]} · libre {c[3]}"))

        bat = self.leer_bateria()
        if bat:
            d.append(("Batería", f"{bat.get('nivel', '?')}% · {bat.get('temp', '?')} · salud {bat.get('salud', '?')}"))
        out, _ = self.shell("wm size")
        m = re.search(r"(\d+x\d+)", out)
        if m:
            d.append(("Resolución", m.group(1)))
        out, _ = self.shell("wm density")
        m = re.search(r"(\d+)", out)
        if m:
            d.append(("Densidad", f"{m.group(1)} dpi"))
        return d

    def leer_info(self):
        if not self.requiere("adb"):
            return
        self.log("Leyendo información del equipo...", "cmd")
        datos = self.reunir_info()
        texto = "\n".join(f"{k:<26}{v}" for k, v in datos)
        self.ui(self.poner_info, texto)
        self.log("Información leída correctamente.", "ok")

    def poner_info(self, texto, agregar=False):
        if not agregar:
            self.texto_info.delete("1.0", "end")
        self.texto_info.insert("end", texto + "\n")

    def leer_imei(self):
        if not self.requiere("adb"):
            return
        self.log("Intentando leer IMEI...", "cmd")
        encontrados = []

        def anotar(valor):
            if valor and valor not in encontrados:
                encontrados.append(valor)

        for comando in ("service call iphonesubinfo 1",
                        "service call iphonesubinfo 1 s16 com.android.shell",
                        "service call iphonesubinfo 2"):
            out, _ = self.shell(comando)
            anotar(extraer_imei(out))
        out, _ = self.shell("dumpsys iphonesubinfo")
        for m in re.findall(r"Device ID\s*=\s*(\d{15})", out):
            if luhn_valido(m):
                anotar(m)
        for propiedad in ("ro.ril.oem.imei", "ro.ril.oem.imei1", "ro.ril.oem.imei2",
                          "persist.radio.imei", "persist.radio.imei1"):
            valor = self.adb.prop(propiedad)
            if re.fullmatch(r"\d{15}", valor) and luhn_valido(valor):
                anotar(valor)

        if encontrados:
            for i, imei in enumerate(encontrados, 1):
                self.log(f"IMEI {i}: {imei}", "ok")
            texto = "\n".join(f"{'IMEI ' + str(i):<26}{v}" for i, v in enumerate(encontrados, 1))
            self.ui(self.poner_info, texto, True)
        else:
            self.log("Este equipo no permite leer el IMEI por ADB (restricción de Android 10+).", "warn")
            self.log("Usa el botón 'Abrir marcador *#06#' o la etiqueta de la bandeja SIM.", "warn")

    def marcar_imei(self):
        if not self.requiere("adb"):
            return
        self.adb.shell("am start -a android.intent.action.DIAL -d tel:%2A%2306%23")
        self.log("Marcador abierto en el equipo con *#06#.", "ok")

    def copiar_info(self):
        texto = self.texto_info.get("1.0", "end").strip()
        if texto:
            self.root.clipboard_clear()
            self.root.clipboard_append(texto)
            self.log("Información copiada al portapapeles.", "ok")

    def exportar_info(self):
        texto = self.texto_info.get("1.0", "end").strip()
        if not texto:
            self.log("Primero lee la información del equipo.", "warn")
            return
        ruta = filedialog.asksaveasfilename(
            defaultextension=".txt", filetypes=[("Texto", "*.txt")],
            initialfile=f"reporte_{datetime.datetime.now():%Y%m%d_%H%M}.txt")
        if ruta:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("REPORTE DE EQUIPO - ABCell\n")
                f.write(f"Fecha: {datetime.datetime.now():%d/%m/%Y %H:%M}\n")
                f.write("=" * 50 + "\n" + texto + "\n")
            self.log(f"Reporte guardado en {ruta}", "ok")

    # ------------------------------------------------------------------
    # Pagina: Reinicios y modos
    # ------------------------------------------------------------------
    def pagina_reinicios(self, padre):
        padre.grid_columnconfigure(0, weight=1)
        adb = self.tarjeta(padre, "Modos por ADB", "El equipo debe estar encendido con depuración USB autorizada.")
        adb.grid(row=0, column=0, sticky="ew", pady=6)
        self.rejilla(adb, [
            ("🔄 Reinicio normal", lambda: self.tarea(self.reiniciar_adb, "", "normal"), "primario"),
            ("🛠 Recovery", lambda: self.tarea(self.reiniciar_adb, "recovery", "Recovery"), "suave"),
            ("⚙ Bootloader / Fastboot", lambda: self.tarea(self.reiniciar_adb, "bootloader", "Bootloader"), "suave"),
            ("⬇ Modo Descarga (Samsung)", lambda: self.tarea(self.reiniciar_adb, "download", "Modo Descarga"), "violeta"),
            ("⚡ EDL (Qualcomm)", lambda: self.tarea(self.reiniciar_adb, "edl", "EDL"), "warn"),
            ("⏻ Apagar", lambda: self.tarea(self.apagar), "suave"),
        ])

        fb = self.tarjeta(padre, "Comandos Fastboot", "Con el equipo ya en modo bootloader/fastboot.")
        fb.grid(row=1, column=0, sticky="ew", pady=6)
        self.rejilla(fb, [
            ("🔄 Reiniciar sistema", lambda: self.tarea(self.fastboot_cmd, ["reboot"], "Reinicio"), "primario"),
            ("⚙ Reiniciar a bootloader", lambda: self.tarea(self.fastboot_cmd, ["reboot", "bootloader"], "Bootloader"), "suave"),
            ("📃 Ver variables (getvar all)", lambda: self.tarea(self.fastboot_cmd, ["getvar", "all"], "getvar"), "suave"),
        ])

        reset = self.tarjeta(
            padre, "⚠ Restablecimiento de fábrica",
            "BORRA TODOS LOS DATOS del equipo. Si tiene cuenta Google, se pedirá al reiniciar (FRP).")
        reset.grid(row=2, column=0, sticky="ew", pady=6)
        fila = ctk.CTkFrame(reset, fg_color="transparent")
        fila.pack(fill="x", padx=12, pady=(6, 12))
        self.metodo_reset = ctk.CTkOptionMenu(
            fila, width=360, fg_color=PANEL, button_color=ROJO, button_hover_color="#d32f2f",
            values=["ADB: orden de borrado (MASTER_CLEAR)",
                    "Recovery: reiniciar y borrar manualmente",
                    "Fastboot: fastboot -w (bootloader desbloqueado)"])
        self.metodo_reset.pack(side="left", padx=4)
        self.boton(fila, "BORRAR EQUIPO", self.confirmar_reset, "peligro", 180).pack(side="left", padx=8)

    def reiniciar_adb(self, destino, nombre):
        if not self.requiere("adb", "recovery", "sideload"):
            return
        args = ["reboot"] + ([destino] if destino else [])
        self.log(f"Reiniciando a {nombre}...", "cmd")
        out, err = self.adb.cmd(args, 20)
        if err and "error" in err.lower():
            self.log(err, "error")
        else:
            self.log(f"Orden enviada ({nombre}).", "ok")

    def apagar(self):
        if not self.requiere("adb"):
            return
        self.adb.cmd(["shell", "reboot", "-p"], 15)
        self.log("Orden de apagado enviada.", "ok")

    def fastboot_cmd(self, args, nombre):
        if not self.requiere("fastboot"):
            return
        self.log(f"fastboot {' '.join(args)}", "cmd")
        out, err = self.adb.fb(args, 60)
        for linea in (out + "\n" + err).splitlines():
            if linea.strip():
                self.log(linea.strip(), "info")

    def confirmar_reset(self):
        if not messagebox.askyesno(
                "Restablecer de fábrica",
                "Esto borrará TODOS los datos del equipo.\n\n¿Deseas continuar?",
                icon="warning"):
            return
        dialogo = ctk.CTkInputDialog(text="Escribe BORRAR para confirmar:", title="Confirmación final")
        if (dialogo.get_input() or "").strip().upper() != "BORRAR":
            self.log("Restablecimiento cancelado.", "warn")
            return
        self.tarea(self.reset_fabrica, self.metodo_reset.get())

    def reset_fabrica(self, metodo):
        if metodo.startswith("ADB"):
            if not self.requiere("adb"):
                return
            self.log("Enviando orden de restablecimiento por ADB...", "cmd")
            out, err = self.adb.shell("am broadcast -a android.intent.action.MASTER_CLEAR")
            texto = f"{out} {err}"
            if "Permission" in texto or "Security" in texto or "denied" in texto.lower():
                self.log("El equipo rechazó la orden (permiso). Usa el método Recovery.", "error")
            else:
                self.log(out or "Orden enviada. Observa la pantalla del equipo.", "ok")
        elif metodo.startswith("Recovery"):
            self.reiniciar_adb("recovery", "Recovery")
            self.log("En Recovery elige 'Wipe data / Factory reset' manualmente.", "warn")
        else:
            if not self.requiere("fastboot"):
                return
            self.log("fastboot -w ...", "cmd")
            out, err = self.adb.fb(["-w"], 120)
            for linea in (out + "\n" + err).splitlines():
                if linea.strip():
                    self.log(linea.strip(), "info")

    # ------------------------------------------------------------------
    # Pagina: Pantalla en vivo
    # ------------------------------------------------------------------
    def pagina_pantalla(self, padre):
        padre.grid_columnconfigure(0, weight=1)
        t = self.tarjeta(
            padre, "Espejo y control de pantalla",
            "Usa scrcpy (fluido, con control por mouse). Si no está disponible, se usa un visor de respaldo.")
        t.grid(row=0, column=0, sticky="ew", pady=6)

        opciones = ctk.CTkFrame(t, fg_color="transparent")
        opciones.pack(fill="x", padx=16, pady=(8, 4))
        ctk.CTkLabel(opciones, text="Resolución máx.", text_color=TEXTO_SUAVE).grid(row=0, column=0, padx=6)
        self.var_res = ctk.CTkOptionMenu(opciones, values=["800", "1024", "1280", "1920", "Original"],
                                         width=110, fg_color=PANEL, button_color=VIOLETA)
        self.var_res.set("1024")
        self.var_res.grid(row=0, column=1, padx=6)
        ctk.CTkLabel(opciones, text="FPS", text_color=TEXTO_SUAVE).grid(row=0, column=2, padx=6)
        self.var_fps = ctk.CTkOptionMenu(opciones, values=["15", "24", "30", "60"],
                                         width=90, fg_color=PANEL, button_color=VIOLETA)
        self.var_fps.set("30")
        self.var_fps.grid(row=0, column=3, padx=6)

        self.chk_awake = ctk.CTkCheckBox(opciones, text="Mantener encendido")
        self.chk_awake.select()
        self.chk_awake.grid(row=1, column=0, columnspan=2, padx=6, pady=8, sticky="w")
        self.chk_off = ctk.CTkCheckBox(opciones, text="Apagar pantalla del equipo")
        self.chk_off.grid(row=1, column=2, columnspan=2, padx=6, pady=8, sticky="w")
        self.chk_audio = ctk.CTkCheckBox(opciones, text="Sin audio")
        self.chk_audio.select()
        self.chk_audio.grid(row=2, column=0, columnspan=2, padx=6, sticky="w")
        self.chk_rec = ctk.CTkCheckBox(opciones, text="Grabar video")
        self.chk_rec.grid(row=2, column=2, columnspan=2, padx=6, sticky="w")

        self.rejilla(t, [
            ("▶ Iniciar pantalla en vivo", self.lanzar_pantalla, "violeta"),
            ("🖼 Visor de respaldo", self.lanzar_respaldo, "suave"),
            ("📸 Captura de pantalla", lambda: self.tarea(self.captura), "primario"),
        ])
        self.etiqueta_scrcpy = ctk.CTkLabel(
            t, text="", text_color=TEXTO_SUAVE, anchor="w",
            font=ctk.CTkFont(family="Segoe UI", size=11))
        self.etiqueta_scrcpy.pack(fill="x", padx=16, pady=(0, 12))
        self.etiqueta_scrcpy.configure(
            text=f"scrcpy: {self.adb.scrcpy}" if self.adb.scrcpy
            else "scrcpy: no encontrado (agrega la carpeta scrcpy al proyecto)")

    def lanzar_pantalla(self):
        if not self.requiere("adb"):
            return
        if not self.adb.scrcpy:
            self.log("scrcpy no está disponible. Abriendo visor de respaldo.", "warn")
            self.lanzar_respaldo()
            return
        cmd = [self.adb.scrcpy, "-s", self.adb.serial,
               "--window-title", f"ABCell · {self.adb.serial}",
               "--max-fps", self.var_fps.get()]
        if self.var_res.get() != "Original":
            cmd += ["--max-size", self.var_res.get()]
        if self.chk_awake.get():
            cmd.append("--stay-awake")
        if self.chk_off.get():
            cmd.append("--turn-screen-off")
        if self.chk_audio.get():
            cmd.append("--no-audio")
        if self.chk_rec.get():
            archivo = os.path.join(carpeta_salida("grabaciones"),
                                   f"pantalla_{datetime.datetime.now():%Y%m%d_%H%M%S}.mp4")
            cmd.append(f"--record={archivo}")
            self.log(f"Grabando en {archivo}", "info")
        entorno = dict(os.environ)
        entorno["ADB"] = self.adb.adb
        try:
            subprocess.Popen(cmd, env=entorno, cwd=os.path.dirname(self.adb.scrcpy),
                             creationflags=Adb.flags())
            self.log("scrcpy iniciado.", "ok")
        except Exception as e:
            self.log(f"No se pudo iniciar scrcpy: {e}", "error")

    def lanzar_respaldo(self):
        if not self.requiere("adb"):
            return
        if Image is None:
            self.log("Falta Pillow para el visor de respaldo (pip install pillow).", "error")
            return
        VisorPantalla(self, int(self.var_fps.get()) // 6 or 2)

    def captura(self):
        if not self.requiere("adb"):
            return
        datos, err = self.adb.cmd(["exec-out", "screencap", "-p"], 15, binario=True)
        if datos[:4] != b"\x89PNG":
            self.log(f"No se pudo capturar la pantalla. {err}", "error")
            return
        ruta = os.path.join(carpeta_salida("capturas"),
                            f"captura_{datetime.datetime.now():%Y%m%d_%H%M%S}.png")
        with open(ruta, "wb") as f:
            f.write(datos)
        self.log(f"Captura guardada: {ruta}", "ok")

    # ------------------------------------------------------------------
    # Pagina: Anti-Malware
    # ------------------------------------------------------------------
    def pagina_malware(self, padre):
        padre.grid_columnconfigure(0, weight=1)
        padre.grid_rowconfigure(1, weight=1)

        barra = self.tarjeta(padre, "Cazador y escáneres")
        barra.grid(row=0, column=0, sticky="ew", pady=6)
        self.btn_monitor = self.boton(barra, "🎯 Iniciar cazador en vivo", self.toggle_monitor, "peligro", 230)
        self.btn_monitor.pack(side="left", padx=(12, 4), pady=(6, 12))
        for texto, cmd in [("Ventana flotante", self.escanear_overlay),
                           ("Apps de terceros", self.listar_terceros),
                           ("Admins del dispositivo", self.escanear_admins),
                           ("Accesibilidad", self.escanear_accesibilidad)]:
            self.boton(barra, texto, lambda c=cmd: self.tarea(c), "suave", 160).pack(side="left", padx=4, pady=(6, 12))

        centro = self.tarjeta(padre, "Paquetes detectados", "Selecciona uno para actuar sobre él.")
        centro.grid(row=1, column=0, sticky="nsew", pady=6)
        self.var_filtro = tk.StringVar()
        self.var_filtro.trace_add("write", lambda *_: self.refrescar_lista())
        ctk.CTkEntry(centro, textvariable=self.var_filtro,
                     placeholder_text="🔍 Filtrar paquetes...").pack(fill="x", padx=16, pady=(4, 6))
        marco_lista = ctk.CTkFrame(centro, fg_color="transparent")
        marco_lista.pack(fill="both", expand=True, padx=16, pady=(0, 6))
        self.lista = tk.Listbox(
            marco_lista, bg="#070a14", fg=VERDE, font=("Consolas", 10), bd=0,
            highlightthickness=0, selectbackground=VIOLETA, activestyle="none")
        scroll = ctk.CTkScrollbar(marco_lista, command=self.lista.yview)
        self.lista.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.lista.pack(side="left", fill="both", expand=True)

        acciones = ctk.CTkFrame(centro, fg_color="transparent")
        acciones.pack(fill="x", padx=12, pady=(0, 12))
        for texto, cmd, tipo in [
            ("🗑 Desinstalar", self.desinstalar_seleccionado, "peligro"),
            ("❄ Congelar", self.desactivar_seleccionado, "primario"),
            ("⏹ Forzar detención", self.detener_seleccionado, "warn"),
            ("ℹ Detalles", self.detalles_seleccionado, "suave"),
            ("📦 Extraer APK", self.extraer_apk, "suave"),
            ("Limpiar lista", self.limpiar_lista, "suave"),
        ]:
            self.boton(acciones, texto, cmd, tipo, 130).pack(side="left", padx=4)

    def agregar_item(self, etiqueta):
        if etiqueta not in self.items:
            self.items.append(etiqueta)
            self.refrescar_lista()

    def refrescar_lista(self):
        filtro = self.var_filtro.get().lower()
        self.visibles = [x for x in self.items if filtro in x.lower()]
        self.lista.delete(0, tk.END)
        for x in self.visibles:
            self.lista.insert(tk.END, x)

    def limpiar_lista(self):
        self.items = []
        self.refrescar_lista()

    def paquete_seleccionado(self):
        sel = self.lista.curselection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona primero un paquete de la lista.")
            return None
        texto = self.visibles[sel[0]]
        m = re.search(r"([a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+)", texto)
        return m.group(1) if m else texto

    def quitar_seleccionado(self):
        sel = self.lista.curselection()
        if sel:
            etiqueta = self.visibles[sel[0]]
            if etiqueta in self.items:
                self.items.remove(etiqueta)
            self.refrescar_lista()

    def toggle_monitor(self):
        if not self.monitoreando:
            if not self.requiere("adb"):
                return
            self.monitoreando = True
            self.btn_monitor.configure(text="⏹ Detener cazador en vivo", fg_color="#455a64", hover_color="#37474f", text_color="#ffffff")
            self.log("Cazador activo. Espera a que aparezca publicidad en el equipo...", "warn")
            threading.Thread(target=self.bucle_monitor, daemon=True).start()
        else:
            self.monitoreando = False
            fg, hover, tc = COLORES_BOTON["peligro"]
            self.btn_monitor.configure(text="🎯 Iniciar cazador en vivo", fg_color=fg, hover_color=hover, text_color=tc)
            self.log("Cazador detenido.", "info")

    def bucle_monitor(self):
        ultimo = ""
        while self.monitoreando and self.activo:
            out, _ = self.adb.shell("dumpsys window | grep -E 'mCurrentFocus'")
            m = re.search(r"u0\s+([a-zA-Z0-9._]+)/([^\s\}]+)", out)
            if m:
                paquete, actividad = m.group(1), m.group(2)
                if paquete != ultimo and paquete not in LISTA_BLANCA:
                    ultimo = paquete
                    self.ui(self.agregar_item, f"[EN VIVO] {paquete} ({actividad})")
                    self.log(f"Detectado en pantalla: {paquete}", "warn")
            time.sleep(1.5)

    def escanear_overlay(self):
        if not self.requiere("adb"):
            return
        self.log("Buscando apps con permiso 'Mostrar sobre otras apps'...", "cmd")
        out, err = self.adb.shell("appops query-op SYSTEM_ALERT_WINDOW allow")
        if err and not out:
            self.log(err, "error")
            return
        total = 0
        for linea in out.splitlines():
            pkg = linea.strip()
            if pkg and not pkg.startswith(("com.android.", "com.google.")):
                self.ui(self.agregar_item, f"[OVERLAY] {pkg}")
                total += 1
        self.log(f"Escaneo de ventanas flotantes completado ({total}).", "ok")

    def listar_terceros(self):
        if not self.requiere("adb"):
            return
        self.log("Listando aplicaciones instaladas por el usuario...", "cmd")
        out, err = self.adb.shell("pm list packages -3")
        if err and not out:
            self.log(err, "error")
            return
        total = 0
        for linea in out.splitlines():
            pkg = linea.replace("package:", "").strip()
            if pkg:
                self.ui(self.agregar_item, f"[TERCEROS] {pkg}")
                total += 1
        self.log(f"Aplicaciones de terceros cargadas ({total}).", "ok")

    def escanear_admins(self):
        if not self.requiere("adb"):
            return
        self.log("Buscando administradores de dispositivo...", "cmd")
        out, _ = self.adb.shell("dumpsys device_policy")
        paquetes = set(re.findall(r"^\s*([a-zA-Z][\w.]+)/[\w.$]+:\s*$", out, re.M))
        for pkg in sorted(paquetes):
            self.ui(self.agregar_item, f"[ADMIN] {pkg}")
        self.log(f"Administradores encontrados: {len(paquetes)}", "ok" if paquetes else "info")

    def escanear_accesibilidad(self):
        if not self.requiere("adb"):
            return
        self.log("Buscando servicios de accesibilidad activos...", "cmd")
        out, _ = self.adb.shell("settings get secure enabled_accessibility_services")
        total = 0
        if out and out != "null":
            for servicio in out.split(":"):
                pkg = servicio.split("/")[0].strip()
                if pkg:
                    self.ui(self.agregar_item, f"[ACCESIBILIDAD] {pkg}")
                    total += 1
        self.log(f"Servicios de accesibilidad activos: {total}", "ok" if total else "info")

    def desinstalar_seleccionado(self):
        pkg = self.paquete_seleccionado()
        if not pkg:
            return
        if pkg in LISTA_BLANCA:
            messagebox.showwarning("Protegido", f"{pkg} es un paquete del sistema protegido.")
            return
        if messagebox.askyesno("Confirmar", f"¿Desinstalar {pkg}?"):
            self.tarea(self.ejecutar_borrado, pkg)

    def ejecutar_borrado(self, pkg):
        if not self.requiere("adb"):
            return
        self.log(f"Intentando desinstalar {pkg}...", "cmd")
        out, err = self.adb.cmd(["uninstall", pkg], 30)
        if "Success" in out:
            self.log(f"{pkg} eliminado correctamente.", "ok")
            self.ui(self.quitar_seleccionado)
            return
        self.log(f"Desinstalación normal falló ({out} {err}). Probando usuario 0...", "warn")
        out, err = self.adb.cmd(["shell", "pm", "uninstall", "-k", "--user", "0", pkg], 30)
        if "Success" in out:
            self.log(f"{pkg} eliminado para el usuario 0.", "ok")
            self.ui(self.quitar_seleccionado)
            return
        self.log(f"No se pudo desinstalar {pkg} ({out} {err}).", "error")
        self.log("Prueba 'Congelar' o quita los permisos de administrador del dispositivo.", "warn")

    def desactivar_seleccionado(self):
        pkg = self.paquete_seleccionado()
        if not pkg:
            return
        if pkg in LISTA_BLANCA:
            messagebox.showwarning("Protegido", f"{pkg} es un paquete del sistema protegido.")
            return
        self.tarea(self._desactivar, pkg)

    def _desactivar(self, pkg):
        if not self.requiere("adb"):
            return
        out, err = self.adb.cmd(["shell", "pm", "disable-user", "--user", "0", pkg], 20)
        if "disabled" in out.lower():
            self.log(f"{pkg} congelado.", "ok")
        else:
            self.log(f"{out} {err}".strip() or "Sin respuesta", "error")

    def detener_seleccionado(self):
        pkg = self.paquete_seleccionado()
        if pkg:
            self.tarea(self._detener, pkg)

    def _detener(self, pkg):
        if not self.requiere("adb"):
            return
        self.adb.cmd(["shell", "am", "force-stop", pkg], 15)
        self.log(f"{pkg} detenido.", "ok")

    def detalles_seleccionado(self):
        pkg = self.paquete_seleccionado()
        if pkg:
            self.tarea(self._detalles, pkg)

    def _detalles(self, pkg):
        if not self.requiere("adb"):
            return
        out, _ = self.adb.shell(f"dumpsys package {pkg}")
        self.log(f"Detalles de {pkg}:", "cmd")
        for clave in ("versionName", "firstInstallTime", "lastUpdateTime", "installerPackageName"):
            m = re.search(rf"{clave}=(\S+(?: \S+)?)", out)
            self.log(f"  {clave}: {m.group(1) if m else 'desconocido'}", "info")

    def extraer_apk(self):
        pkg = self.paquete_seleccionado()
        if pkg:
            self.tarea(self._extraer_apk, pkg)

    def _extraer_apk(self, pkg):
        if not self.requiere("adb"):
            return
        out, _ = self.adb.shell(f"pm path {pkg}")
        rutas = [l.replace("package:", "").strip() for l in out.splitlines() if l.startswith("package:")]
        if not rutas:
            self.log("No se encontró la ruta del APK.", "error")
            return
        destino = carpeta_salida("apks")
        for i, ruta in enumerate(rutas):
            nombre = f"{pkg}.apk" if i == 0 else f"{pkg}_{i}.apk"
            _, err = self.adb.cmd(["pull", ruta, os.path.join(destino, nombre)], 120)
            self.log(f"{nombre} → {destino}" if not err or "pulled" in err else err,
                     "ok" if not err or "pulled" in err else "error")

    # ------------------------------------------------------------------
    # Pagina: Utilidades
    # ------------------------------------------------------------------
    def pagina_utilidades(self, padre):
        padre.grid_columnconfigure(0, weight=1)
        t = self.tarjeta(padre, "Herramientas ADB")
        t.grid(row=0, column=0, sticky="ew", pady=6)
        self.rejilla(t, [
            ("📲 Instalar APK", self.instalar_apk, "primario"),
            ("⬆ Enviar archivo al equipo", self.enviar_archivo, "suave"),
            ("⬇ Descargar archivo del equipo", self.recibir_archivo, "suave"),
            ("📜 Logcat en vivo", self.abrir_logcat, "violeta"),
            ("🐞 Capturar bugreport", self.bugreport, "suave"),
            ("🔐 Abrir ajustes de seguridad", lambda: self.tarea(self.ajustes_seguridad), "suave"),
            ("🔍 App y activity actual", lambda: self.tarea(self.activity_actual), "suave"),
            ("🔌 Reiniciar servidor ADB", lambda: self.tarea(self.reiniciar_servidor), "warn"),
        ], 3)

        sh = self.tarjeta(padre, "Terminal ADB shell", "Ejecuta un comando en el equipo (ej. pm list packages -d).")
        sh.grid(row=1, column=0, sticky="ew", pady=6)
        fila = ctk.CTkFrame(sh, fg_color="transparent")
        fila.pack(fill="x", padx=12, pady=(6, 12))
        self.entrada_shell = ctk.CTkEntry(fila, placeholder_text="comando shell...")
        self.entrada_shell.pack(side="left", fill="x", expand=True, padx=4)
        self.entrada_shell.bind("<Return>", lambda e: self.ejecutar_shell())
        self.boton(fila, "Ejecutar", self.ejecutar_shell, "primario", 110).pack(side="left", padx=4)

    def ejecutar_shell(self):
        comando = self.entrada_shell.get().strip()
        if comando:
            self.tarea(self._shell, comando)

    def _shell(self, comando):
        if not self.requiere("adb", "recovery"):
            return
        self.log(f"$ {comando}", "cmd")
        out, err = self.adb.shell(comando)
        for linea in (out + ("\n" + err if err else "")).splitlines():
            self.log(linea, "info")

    def instalar_apk(self):
        ruta = filedialog.askopenfilename(filetypes=[("APK", "*.apk")])
        if ruta:
            self.tarea(self._instalar, ruta)

    def _instalar(self, ruta):
        if not self.requiere("adb"):
            return
        self.log(f"Instalando {os.path.basename(ruta)}...", "cmd")
        out, err = self.adb.cmd(["install", "-r", ruta], 240)
        self.log(out or err, "ok" if "Success" in out else "error")

    def enviar_archivo(self):
        ruta = filedialog.askopenfilename()
        if ruta:
            self.tarea(self._enviar, ruta)

    def _enviar(self, ruta):
        if not self.requiere("adb"):
            return
        out, err = self.adb.cmd(["push", ruta, "/sdcard/Download/"], 300)
        self.log(out or err, "ok")

    def recibir_archivo(self):
        dialogo = ctk.CTkInputDialog(text="Ruta en el equipo (ej. /sdcard/DCIM/foto.jpg):",
                                     title="Descargar archivo")
        ruta = (dialogo.get_input() or "").strip()
        if ruta:
            self.tarea(self._recibir, ruta)

    def _recibir(self, ruta):
        if not self.requiere("adb"):
            return
        destino = carpeta_salida("descargas")
        out, err = self.adb.cmd(["pull", ruta, destino], 300)
        self.log(out or err, "ok")
        self.log(f"Carpeta de destino: {destino}", "info")

    def abrir_logcat(self):
        if self.requiere("adb"):
            VisorLogcat(self)

    def bugreport(self):
        if self.requiere("adb"):
            self.tarea(self._bugreport)

    def _bugreport(self):
        destino = carpeta_salida("bugreports")
        self.log("Generando bugreport (puede tardar un par de minutos)...", "cmd")
        out, err = self.adb.cmd(["bugreport", destino], 400)
        self.log(out or err, "ok")
        self.log(f"Guardado en {destino}", "info")

    def ajustes_seguridad(self):
        if self.requiere("adb"):
            self.adb.shell("am start -a android.settings.SECURITY_SETTINGS")
            self.log("Ajustes de seguridad abiertos en el equipo.", "ok")

    def activity_actual(self):
        if not self.requiere("adb"):
            return
        out, _ = self.adb.shell("dumpsys window | grep -E 'mCurrentFocus'")
        self.log(out or "No se pudo leer la app en primer plano.", "info")

    def reiniciar_servidor(self):
        self.log("Reiniciando servidor ADB...", "cmd")
        self.adb.cmd(["kill-server"], 10, con_serial=False)
        self.adb.cmd(["start-server"], 20, con_serial=False)
        self.log("Servidor ADB reiniciado.", "ok")


if __name__ == "__main__":
    ventana = ctk.CTk()
    AdbKitApp(ventana)
    ventana.mainloop()
