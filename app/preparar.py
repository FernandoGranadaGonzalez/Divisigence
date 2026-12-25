"""Instala PyTorch y el resto de dependencias en el entorno propio. Lo ejecuta el lanzador."""
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DATOS = Path(os.environ["SG_DATOS"])
UV = AQUI.parent / "uv.exe"
MARCA = DATOS / "instalado-2.txt"  # igual que en lanzador.c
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


def principal():
    instalar("Paso 1 de 2. Descargando PyTorch", "torch==2.7.1", "--index-url", f"https://download.pytorch.org/whl/{cuda()}")
    instalar("Paso 2 de 2. Descargando el resto de componentes", "-r", str(AQUI / "requisitos.txt"))
    avance("Terminando")
    subprocess.run([sys.executable, "-c", "import torch, flask, soundfile, webview, imageio_ffmpeg"], check=True,
                   stdout=sys.stdout, stderr=sys.stdout, creationflags=OCULTA)
    subprocess.run([str(UV), "cache", "clean"], creationflags=OCULTA, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    MARCA.write_text("ok")


if __name__ == "__main__":
    try:
        principal()
    except subprocess.CalledProcessError as e:
        sys.exit(f"Ha fallado: {e}")
