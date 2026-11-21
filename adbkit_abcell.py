import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import subprocess
import threading
import time
import re
import os
import sys

LISTA_BLANCA = {
    "com.android.systemui",
    "com.google.android.apps.nexuslauncher",
    "com.sec.android.app.launcher",
    "com.miui.home",
    "com.android.settings",
    "com.android.vending",
    "com.google.android.gms",
}


def obtener_ruta_adb():
    if getattr(sys, "frozen", False):
        base_dir = sys._MEIPASS
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    adb_local = os.path.join(base_dir, "adb.exe")
    return adb_local if os.path.exists(adb_local) else "adb"


class AdbKitApp:
    def __init__(self, root):
        self.root = root
        self.root.title("AdbKit & Anti-Adware Manager - ABCell")
        self.root.geometry("840x580")
        self.root.configure(bg="#1e1e1e")
        self.adb_path = obtener_ruta_adb()
        self.monitoreando = False
        self.crear_interfaz()
        self.actualizar_estado_dispositivo()

    # ------------------------------------------------------------------
    # ADB
    # ------------------------------------------------------------------
    def ejecutar_adb(self, args):
        try:
            startupinfo = None
            if hasattr(subprocess, "STARTUPINFO"):
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            res = subprocess.run(
                [self.adb_path] + args,
                capture_output=True,
                text=True,
                startupinfo=startupinfo,
                timeout=12,
            )
            return res.stdout.strip(), res.stderr.strip()
        except FileNotFoundError:
            return "", "ERROR: No se encontro adb.exe."
        except Exception as e:
            return "", str(e)

    def log(self, mensaje):
        self.consola.config(state=tk.NORMAL)
        self.consola.insert(tk.END, mensaje + "\n")
        self.consola.see(tk.END)
        self.consola.config(state=tk.DISABLED)

    def ejecutar_y_log(self, args):
        self.log(f"[*] adb {' '.join(args)}")
        out, err = self.ejecutar_adb(args)
        if out:
            self.log(out)
        if err:
            self.log(err)

    def actualizar_estado_dispositivo(self):
        out, err = self.ejecutar_adb(["devices"])
        lineas = [l for l in out.splitlines() if "\tdevice" in l]
        if lineas:
            dev_id = lineas[0].split("\t")[0]
            self.lbl_estado.config(text=f"Conectado: {dev_id}", fg="#4caf50")
        else:
            self.lbl_estado.config(
                text="Desconectado / Autoriza USB en pantalla", fg="#f44336"
            )
        self.root.after(3000, self.actualizar_estado_dispositivo)

    # ------------------------------------------------------------------
    # Interfaz
    # ------------------------------------------------------------------
    def crear_interfaz(self):
        top_frame = tk.Frame(self.root, bg="#252526", pady=10, padx=15)
        top_frame.pack(fill=tk.X)

        tk.Label(
            top_frame,
            text="AdbKit + Escudo Anti-Adware",
            font=("Segoe UI", 14, "bold"),
            bg="#252526",
            fg="white",
        ).pack(side=tk.LEFT)
        self.lbl_estado = tk.Label(
            top_frame,
            text="Verificando...",
            font=("Segoe UI", 10, "bold"),
            bg="#252526",
            fg="#ff9800",
        )
        self.lbl_estado.pack(side=tk.RIGHT)

        style = ttk.Style()
        style.theme_use("clam")
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        tab_malware = tk.Frame(notebook, bg="#2d2d30")
        tab_herramientas = tk.Frame(notebook, bg="#2d2d30")

        notebook.add(tab_malware, text=" Cazador y Removedor de Malware ")
        notebook.add(tab_herramientas, text=" Utilidades ADB ")

        ctrl_frame = tk.Frame(tab_malware, bg="#2d2d30", pady=10, padx=10)
        ctrl_frame.pack(fill=tk.X)

        self.btn_monitor = tk.Button(
            ctrl_frame,
            text="Iniciar Cazador en Vivo (Anuncios)",
            bg="#d32f2f",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            command=self.toggle_monitor,
        )
        self.btn_monitor.pack(side=tk.LEFT, padx=4)

        tk.Button(
            ctrl_frame,
            text="Permiso Ventana Flotante",
            bg="#0288d1",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            command=self.escanear_overlay,
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            ctrl_frame,
            text="Apps de Terceros",
            bg="#388e3c",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            command=self.listar_terceros,
        ).pack(side=tk.LEFT, padx=4)

        list_frame = tk.Frame(tab_malware, bg="#2d2d30", padx=10)
        list_frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            list_frame,
            text="Paquetes sospechosos detectados (Selecciona uno):",
            bg="#2d2d30",
            fg="#cccccc",
        ).pack(anchor=tk.W)
        self.lista_paquetes = tk.Listbox(
            list_frame,
            bg="#1e1e1e",
            fg="#00e676",
            font=("Consolas", 10),
            selectbackground="#007acc",
        )
        self.lista_paquetes.pack(fill=tk.BOTH, expand=True, pady=5)

        act_frame = tk.Frame(tab_malware, bg="#2d2d30", pady=8, padx=10)
        act_frame.pack(fill=tk.X)

        tk.Button(
            act_frame,
            text="DESINSTALAR",
            bg="#c62828",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            command=self.desinstalar_seleccionado,
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            act_frame,
            text="Congelar / Desactivar",
            bg="#00838f",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            command=self.desactivar_seleccionado,
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            act_frame,
            text="Forzar Detencion",
            bg="#f57c00",
            fg="white",
            command=self.detener_seleccionado,
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            act_frame,
            text="Limpiar Lista",
            bg="#555555",
            fg="white",
            command=lambda: self.lista_paquetes.delete(0, tk.END),
        ).pack(side=tk.RIGHT, padx=4)

        util_frame = tk.Frame(tab_herramientas, bg="#2d2d30", pady=20, padx=20)
        util_frame.pack(fill=tk.BOTH, expand=True)

        tk.Button(
            util_frame,
            text="Ver App y Activity Actual",
            width=28,
            pady=6,
            command=self.ver_activity_actual,
        ).grid(row=0, column=0, padx=10, pady=10)
        tk.Button(
            util_frame,
            text="Reiniciar Dispositivo",
            width=28,
            pady=6,
            command=lambda: self.ejecutar_y_log(["reboot"]),
        ).grid(row=0, column=1, padx=10, pady=10)
        tk.Button(
            util_frame,
            text="Reiniciar en Modo Recovery",
            width=28,
            pady=6,
            command=lambda: self.ejecutar_y_log(["reboot", "recovery"]),
        ).grid(row=1, column=0, padx=10, pady=10)
        tk.Button(
            util_frame,
            text="Reiniciar en Bootloader",
            width=28,
            pady=6,
            command=lambda: self.ejecutar_y_log(["reboot", "bootloader"]),
        ).grid(row=1, column=1, padx=10, pady=10)
        tk.Button(
            util_frame,
            text="Abrir Ajustes de Seguridad",
            width=28,
            pady=6,
            command=lambda: self.ejecutar_y_log(
                ["shell", "am", "start", "-a", "android.settings.SECURITY_SETTINGS"]
            ),
        ).grid(row=2, column=0, padx=10, pady=10)

        self.consola = scrolledtext.ScrolledText(
            self.root,
            height=8,
            bg="#121212",
            fg="#d4d4d4",
            font=("Consolas", 9),
            state=tk.DISABLED,
        )
        self.consola.pack(fill=tk.X, padx=10, pady=(0, 10))
        self.log("[*] AdbKit Anti-Malware listo. Conecta tu Android con Depuracion USB activada.")

    # ------------------------------------------------------------------
    # Lista de paquetes
    # ------------------------------------------------------------------
    def agregar_paquete_lista(self, etiqueta):
        items = self.lista_paquetes.get(0, tk.END)
        if etiqueta not in items:
            self.lista_paquetes.insert(tk.END, etiqueta)

    def obtener_paquete_seleccionado(self):
        sel = self.lista_paquetes.curselection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona primero un paquete de la lista.")
            return None
        texto = self.lista_paquetes.get(sel[0])
        match = re.search(r"([a-zA-Z0-9_]+\.[a-zA-Z0-9._]+)", texto)
        return match.group(1) if match else texto

    def borrar_item_actual(self):
        sel = self.lista_paquetes.curselection()
        if sel:
            self.lista_paquetes.delete(sel[0])

    # ------------------------------------------------------------------
    # Cazador en vivo
    # ------------------------------------------------------------------
    def toggle_monitor(self):
        if not self.monitoreando:
            self.monitoreando = True
            self.btn_monitor.config(text="Detener Cazador en Vivo", bg="#455a64")
            self.log("[!] Cazador en vivo ACTIVADO. Espera a que salte publicidad en el celular...")
            threading.Thread(target=self.bucle_monitor, daemon=True).start()
        else:
            self.monitoreando = False
            self.btn_monitor.config(
                text="Iniciar Cazador en Vivo (Anuncios)", bg="#d32f2f"
            )
            self.log("[*] Cazador en vivo detenido.")

    def bucle_monitor(self):
        ultimo = ""
        while self.monitoreando:
            out, _ = self.ejecutar_adb(
                ["shell", "dumpsys window | grep -E 'mCurrentFocus'"]
            )
            match = re.search(r"u0\s+([a-zA-Z0-9._]+)/([^\s\}]+)", out)
            if match:
                paquete, activity = match.group(1), match.group(2)
                if paquete != ultimo and paquete not in LISTA_BLANCA:
                    ultimo = paquete
                    self.root.after(
                        0, self.agregar_paquete_lista, f"[EN VIVO] {paquete} ({activity})"
                    )
                    self.root.after(0, self.log, f"[ALERTA] Detectado en pantalla: {paquete}")
            time.sleep(1.5)

    # ------------------------------------------------------------------
    # Escaneos
    # ------------------------------------------------------------------
    def escanear_overlay(self):
        self.log("[*] Buscando apps con permiso Mostrar sobre otras apps...")
        out, err = self.ejecutar_adb(["shell", "appops query-op SYSTEM_ALERT_WINDOW allow"])
        if err:
            self.log(err)
            return
        for linea in out.splitlines():
            pkg = linea.strip()
            if pkg and not pkg.startswith("com.android.") and not pkg.startswith("com.google."):
                self.agregar_paquete_lista(f"[OVERLAY] {pkg}")
        self.log("[+] Escaneo de ventanas flotantes completado.")

    def listar_terceros(self):
        self.log("[*] Listando aplicaciones instaladas por el usuario...")
        out, err = self.ejecutar_adb(["shell", "pm list packages -3"])
        if err:
            self.log(err)
            return
        for linea in out.splitlines():
            pkg = linea.replace("package:", "").strip()
            if pkg:
                self.agregar_paquete_lista(f"[TERCEROS] {pkg}")
        self.log("[+] Lista de aplicaciones de terceros cargada.")

    def ver_activity_actual(self):
        out, err = self.ejecutar_adb(["shell", "dumpsys window | grep -E 'mCurrentFocus'"])
        if err:
            self.log(err)
            return
        self.log(f"[i] {out if out else 'No se pudo leer la app en primer plano.'}")

    # ------------------------------------------------------------------
    # Acciones sobre el paquete seleccionado
    # ------------------------------------------------------------------
    def ejecutar_borrado_adb(self, pkg):
        self.log(f"[!] Intentando desinstalar {pkg}...")
        out, err = self.ejecutar_adb(["uninstall", pkg])
        if "Success" in out:
            self.log(f"[+] EXITO: {pkg} eliminado correctamente.")
            self.borrar_item_actual()
            return

        self.log(f"[*] Desinstalacion normal fallo ({out} {err}). Probando usuario 0...")
        out, err = self.ejecutar_adb(["shell", "pm", "uninstall", "-k", "--user", "0", pkg])
        if "Success" in out:
            self.log(f"[+] EXITO: {pkg} eliminado para el usuario 0.")
            self.borrar_item_actual()
            return

        self.log(f"[-] No se pudo desinstalar {pkg} ({out} {err}).")
        self.log("[*] Prueba con 'Congelar / Desactivar' o quita permisos de administrador del dispositivo.")

    def desinstalar_seleccionado(self):
        pkg = self.obtener_paquete_seleccionado()
        if not pkg:
            return
        if pkg in LISTA_BLANCA:
            messagebox.showwarning("Protegido", f"{pkg} es un paquete del sistema protegido.")
            return
        if messagebox.askyesno("Confirmar", f"¿Desinstalar {pkg}?"):
            self.ejecutar_borrado_adb(pkg)

    def desactivar_seleccionado(self):
        pkg = self.obtener_paquete_seleccionado()
        if not pkg:
            return
        if pkg in LISTA_BLANCA:
            messagebox.showwarning("Protegido", f"{pkg} es un paquete del sistema protegido.")
            return
        self.log(f"[*] Desactivando {pkg}...")
        out, err = self.ejecutar_adb(["shell", "pm", "disable-user", "--user", "0", pkg])
        if err and not out:
            self.log(f"[-] Error: {err}")
        else:
            self.log(f"[+] {out}")

    def detener_seleccionado(self):
        pkg = self.obtener_paquete_seleccionado()
        if not pkg:
            return
        self.log(f"[*] Forzando detencion de {pkg}...")
        out, err = self.ejecutar_adb(["shell", "am", "force-stop", pkg])
        if err:
            self.log(f"[-] Error: {err}")
        else:
            self.log(f"[+] {pkg} detenido.")


if __name__ == "__main__":
    root = tk.Tk()
    app = AdbKitApp(root)
    root.mainloop()
