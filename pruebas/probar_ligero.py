"""Comprueba la detección de la tarjeta, el aligerado de PyTorch y el cambio entre NVIDIA y procesador. No descarga nada.

    python pruebas/probar_ligero.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
DATOS = Path(tmp.name)
os.environ["SG_DATOS"] = tmp.name
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import ligero  # noqa: E402
import preparar  # noqa: E402

SOBRA = {"lib/dnnl.lib", "include/a/b.h", "bin/protoc.exe"}
SOBRA_NV = {"lib/cudnn_ops64_9.dll", "lib/cusolverMg64_11.dll", "lib/curand64_10.dll", "lib/nvrtc64_120_0.alt.dll"}
QUEDA = {"__init__.py", "lib/torch_cuda.dll", "lib/cudnn64_9.dll", "lib/cusolver64_11.dll", "lib/nvrtc64_120_0.dll"}
torch, apartado = DATOS / "torch", DATOS / "apartado"


def crear():
    for f in SOBRA | SOBRA_NV | QUEDA:
        (torch / f).parent.mkdir(parents=True, exist_ok=True)
        (torch / f).write_text(f)


def hay():
    return {f.relative_to(torch).as_posix() for f in torch.rglob("*") if f.is_file()}


crear()
assert ligero.aligerar(torch, apartado, lambda: "gpu") and hay() == QUEDA and not apartado.exists()
crear()
assert ligero.aligerar(torch, apartado, lambda: "cpu") and hay() == QUEDA | SOBRA_NV  # sin probar la tarjeta, no se toca lo suyo
crear()
assert ligero.aligerar(torch, apartado, lambda: "gpu" if (torch / "lib/curand64_10.dll").exists() else None)
assert hay() == QUEDA | SOBRA_NV  # si hacía falta algo de NVIDIA, vuelve
crear()
assert ligero.aligerar(torch, apartado, lambda: "gpu" if (torch / "include").exists() else "cpu") and hay() == QUEDA | SOBRA | SOBRA_NV
assert not ligero.aligerar(torch, apartado, lambda: None) and hay() == QUEDA | SOBRA | SOBRA_NV
ligero.apartar(torch, apartado, ligero.DESARROLLO)  # se apaga el equipo a medias
ligero.devolver(torch, apartado)
assert hay() == QUEDA | SOBRA | SOBRA_NV and all((torch / f).read_text() == f for f in hay())
print("Aligerar: bien")

ligero.hay_nvidia = lambda: False
assert preparar.edicion() == "cpu"
ligero.hay_nvidia = lambda: True
assert preparar.edicion() == "nvidia"
preparar.PEDIDA.write_text("cpu")
assert preparar.edicion() == "cpu"

pasos, funciona = [], "gpu"
preparar.esperar_cierre = preparar.limpiar_cache = lambda *a: None
preparar.probar = lambda: funciona
ligero.carpeta_torch = lambda: torch


def instalar(falla=False):
    def f(texto, *args):
        pasos.append(args[0])
        if falla:
            raise subprocess.CalledProcessError(1, "uv")
    return f


# pasar a procesador
preparar.instalar = instalar()
preparar.CAMBIANDO.write_text("ok")
preparar.principal()
assert pasos == ["torch==2.7.1+cpu", "-r"] and preparar.MARCA.exists() and preparar.LIGERO.exists() and not preparar.CAMBIANDO.exists()
preparar.principal()
assert len(pasos) == 2  # ya estaba todo hecho
# un cambio que falla deja lo que había
preparar.instalar = instalar(falla=True)
preparar.MARCA.replace(preparar.CAMBIANDO)
preparar.PEDIDA.write_text("nvidia")
preparar.principal()
assert preparar.MARCA.exists() and not preparar.CAMBIANDO.exists() and not preparar.PEDIDA.exists() and (DATOS / "mensaje.txt").exists()
# pero una primera instalación que falla, o un cambio que ha roto PyTorch, no se dan por buenos
for cambiando, funciona in ((False, "gpu"), (True, None)):
    preparar.MARCA.unlink(missing_ok=True)
    if cambiando:
        preparar.CAMBIANDO.write_text("ok")
    try:
        preparar.principal()
        raise AssertionError("debía fallar")
    except subprocess.CalledProcessError:
        assert not preparar.MARCA.exists()
# al actualizar solo aligera, y un fallo no impide abrir
preparar.MARCA.write_text("ok")
preparar.LIGERO.unlink()
preparar.principal()
assert preparar.LIGERO.exists() and preparar.MARCA.exists()
print("Cambio de versión: bien")
