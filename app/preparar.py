"""Instala PyTorch y el resto de dependencias en el entorno propio, y quita lo que sobra. Lo ejecuta el lanzador."""
import ctypes
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import ligero

AQUI = Path(__file__).resolve().parent
DATOS = Path(os.environ["SG_DATOS"])
UV = AQUI.parent / "uv.exe"
MARCA, LIGERO = DATOS / "instalado-2.txt", DATOS / "ligero-1.txt"  # igual que en lanzador.c
PEDIDA, CAMBIANDO = DATOS / "edicion.txt", DATOS / "cambiando.txt"  # los crea app.py al cambiar entre NVIDIA y procesador
OCULTA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def avance(texto):
    (DATOS / "avance.txt").write_text(texto, "utf-8")
    print(texto, flush=True)


def cuda():
    """Las RTX 50 necesitan CUDA 12.8. El resto usa 12.6, que admite también tarjetas antiguas."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True,
                           timeout=30, creationflags=OCULTA)
        print("Tarjeta:", r.stdout.strip() or r.stderr.strip())
        return "cu128" if re.search(r"RTX 50\d\d|Blackwell", r.stdout) else "cu126"
    except (OSError, subprocess.TimeoutExpired):
        return "cu126"


def ocupado(ruta):
    total = 0
    for base, _, archivos in os.walk(ruta):
        for a in archivos:
            try:
                total += os.path.getsize(os.path.join(base, a))
            except OSError:
                pass
    return total


def instalar(texto, *args):
    avance(texto)
    parar = threading.Event()

    def vigilar():
        while not parar.wait(3):
            avance(f"{texto}: {ocupado(DATOS / 'cache') / 1e9:.1f} GB hasta ahora".replace(".", ","))
    h = threading.Thread(target=vigilar, daemon=True)
    h.start()
    try:
        subprocess.run([str(UV), "pip", "install", "--python", sys.executable, *args], check=True,
                       stdout=sys.stdout, stderr=sys.stdout, creationflags=OCULTA)
    finally:
        parar.set()
        h.join()


def edicion():
    """«nvidia» o «cpu»: la que se haya pedido en la aplicación o, si no, según la tarjeta."""
    try:
        e = PEDIDA.read_text("utf-8").strip()
    except OSError:
        e = ""
    return e if e in ("nvidia", "cpu") else "nvidia" if ligero.hay_nvidia() else "cpu"


def probar():
    """Separación diminuta en otro proceso: si faltara algo, PyTorch podría cerrarse de golpe."""
    r = subprocess.run([sys.executable, "-B", str(AQUI / "ligero.py")], stdout=subprocess.PIPE, stderr=sys.stdout, text=True,
                       creationflags=OCULTA)
    ultima = (r.stdout.strip().splitlines() or [""])[-1]
    print("Prueba:", r.returncode, ultima, flush=True)
    return ultima if r.returncode == 0 and ultima in ("gpu", "cpu") else None


def esperar_cierre(segundos=60):
    """Al cambiar de versión, la aplicación tarda un momento en cerrarse y soltar los archivos de PyTorch."""
    if sys.platform != "win32":
        return
    k = ctypes.WinDLL("kernel32")
    k.OpenMutexW.restype, k.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    for _ in range(segundos * 2):
        if not (h := k.OpenMutexW(0x100000, False, "Local\\SeparadorDeGuitarras")):  # el mismo que en app.py
            return
        k.CloseHandle(h)
        time.sleep(.5)
    sys.exit("La aplicación sigue abierta")


def instalar_todo():
    e = edicion()
    e = "cpu" if e == "cpu" else cuda()
    # Con «+cpu» o «+cu126»: si no, uv daría por buena la que ya estuviera
    instalar("Paso 1 de 2. Descargando PyTorch", f"torch==2.7.1+{e}", "--index-url", f"https://download.pytorch.org/whl/{e}")
    instalar("Paso 2 de 2. Descargando el resto de componentes", "-r", str(AQUI / "requisitos.txt"))


def limpiar_cache():
    subprocess.run([str(UV), "cache", "clean"], creationflags=OCULTA, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def principal():
    esperar_cierre()
    APARTADO = DATOS / "apartado"
    ligero.devolver(ligero.carpeta_torch(), APARTADO)
    if not MARCA.exists():
        try:
            instalar_todo()
        except subprocess.CalledProcessError:
            # Si solo era un cambio de versión y la anterior sigue entera, se continúa con ella
            if not CAMBIANDO.exists() or probar() is None:
                raise
            PEDIDA.unlink(missing_ok=True)
            CAMBIANDO.replace(MARCA)
            (DATOS / "mensaje.txt").write_text("No se ha podido cambiar la versión de PyTorch, así que se mantiene la que tenías. "
                                               "Comprueba la conexión y el espacio libre, y vuelve a intentarlo.", "utf-8")
            limpiar_cache()
            return
        avance("Comprobando que todo funciona")
        if not ligero.aligerar(ligero.carpeta_torch(), APARTADO, probar):
            sys.exit("PyTorch no funciona")
        limpiar_cache()
        CAMBIANDO.unlink(missing_ok=True)
        LIGERO.write_text("ok")
        MARCA.write_text("ok")
    elif not LIGERO.exists():
        avance("Liberando espacio. Es un momento y no descarga nada")
        try:
            ligero.aligerar(ligero.carpeta_torch(), APARTADO, probar)
        except Exception as e:  # no es imprescindible: nunca debe impedir que se abra
            print("No se pudo liberar espacio:", repr(e))
            ligero.devolver(ligero.carpeta_torch(), APARTADO)
        LIGERO.write_text("ok")


if __name__ == "__main__":
    try:
        principal()
    except subprocess.CalledProcessError as e:
        sys.exit(f"Ha fallado: {e}")
