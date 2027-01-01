"""Quita de PyTorch lo que esta aplicación no usa y averigua si hay una tarjeta NVIDIA. No importa torch salvo al probar.

    python ligero.py    hace una separación diminuta con los mismos cálculos que las de verdad y escribe «gpu» o «cpu»
"""
import importlib
import importlib.util
import os
import shutil
import sys
from pathlib import Path

# Solo sirven para compilar programas
DESARROLLO = ("lib/*.lib", "include", "bin")
# Convoluciones, varias tarjetas a la vez y números al azar: los modelos actuales no los usan. Si se cambia de modelo, comprobarlo
NVIDIA = ("lib/cudnn_*.dll", "lib/cusolverMg*.dll", "lib/curand*.dll", "lib/nvrtc64_*.alt.dll")


def hay_nvidia():
    """En la duda dice que sí: la versión para NVIDIA también funciona con el procesador."""
    if sys.platform != "win32":
        return shutil.which("nvidia-smi") is not None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\PCI") as k:
            return any(winreg.EnumKey(k, i).upper().startswith("VEN_10DE") for i in range(winreg.QueryInfoKey(k)[0]))
    except OSError:
        return True


def carpeta_torch():
    importlib.invalidate_caches()
    e = importlib.util.find_spec("torch")
    return Path(e.origin).parent if e and e.origin else None


def apartar(torch, apartado, grupos):
    """Las carpetas se mueven enteras: «include» tiene miles de archivos y de uno en uno tardaría minutos."""
    n = 0
    for f in [f for g in grupos for f in torch.glob(g)]:
        d = apartado / f.relative_to(torch)
        d.parent.mkdir(parents=True, exist_ok=True)
        try:
            f.rename(d)
            n += 1
        except OSError as e:  # en uso: se queda donde está
            print("No se pudo apartar", f.name, repr(e))
    return n


def devolver(torch, apartado):
    if torch and apartado.exists():
        for d in list(apartado.iterdir()):
            if not (torch / d.name).exists():
                d.rename(torch / d.name)
            else:
                for f in list(d.iterdir()):  # «lib» sigue existiendo
                    if not (torch / d.name / f.name).exists():
                        f.rename(torch / d.name / f.name)
    shutil.rmtree(apartado, ignore_errors=True)


def aligerar(torch, apartado, probar):
    """Aparta lo que sobra, comprueba que todo sigue igual y solo entonces lo borra. `probar` da «gpu», «cpu» o None."""
    devolver(torch, apartado)  # de un intento a medias
    antes = probar()
    if antes is None:
        return False
    # Sin poder probar la tarjeta no se toca nada suyo
    for grupos in ((*DESARROLLO, *NVIDIA), DESARROLLO) if antes == "gpu" else (DESARROLLO,):
        if not apartar(torch, apartado, grupos):
            break
        if probar() == antes:
            break
        print("Sin esos archivos no funciona: se dejan como estaban")
        devolver(torch, apartado)
    shutil.rmtree(apartado, ignore_errors=True)
    return True


def prueba():
    import flask, imageio_ffmpeg, soundfile, webview  # noqa: E401, F401
    import torch
    import motor
    from roformer.bs_roformer import BSRoformer
    from roformer.mel_band_roformer import MelBandRoformer
    comun = dict(dim=32, depth=1, stereo=True, time_transformer_depth=1, freq_transformer_depth=1, dim_head=16, heads=2,
                 flash_attn=True, mask_estimator_depth=2)
    disp = motor.dispositivo("auto")[0]
    x = torch.randn(2, 88200) * .1
    for m, n in ((BSRoformer(num_stems=6, stft_hop_length=512, **comun), 6),
                 (MelBandRoformer(num_stems=1, num_bands=60, stft_hop_length=441, **comun), 1)):
        for media in {disp.type == "cuda", False}:
            y = motor._pasada(m.eval().to(disp), x, n, 44100, 2, disp, media, lambda f: None)
            assert y.shape == (n, 2, 88200) and y.abs().max() > 0
    motor.por_lado(x, 1)
    import whisper
    mini = whisper.ModelDimensions(128, 1500, 32, 2, 1, 51866, 448, 32, 2, 1)
    m = whisper.Whisper(mini)
    torch.nn.init.normal_(m.decoder.positional_embedding)
    with torch.inference_mode(), torch.backends.cudnn.flags(enabled=False):  # como motor.transcribir
        for t in (0.0, 0.4):
            whisper.preparar(m, disp).transcribe(x[0, :32000], temperature=t, word_timestamps=True, no_speech_threshold=None,
                                                fp16=disp.type == "cuda", sample_len=20)
    print("gpu" if disp.type == "cuda" else "cpu", flush=True)


if __name__ == "__main__":
    import warnings
    warnings.filterwarnings("ignore")
    prueba()
