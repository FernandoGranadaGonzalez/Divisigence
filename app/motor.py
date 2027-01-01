"""Separación de audio: 6 pistas y, después, guitarra solista / rítmica."""
import hashlib
import http.client
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import torch

SR = 44100
# Cada dirección va con el SHA-256 de su archivo: no todas ofrecen el mismo
HF = "https://huggingface.co/noblebarkrr/mvsepless_resources/resolve/main/"

MODELO_6 = dict(
    archivo="BS-Roformer-SW.ckpt",
    urls=[
        ("https://github.com/nomadkaraoke/python-audio-separator/releases/download/model-configs/BS-Roformer-SW.ckpt",
         "24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e"),
        (HF + "bs_roformer/bs_6stem.ckpt", "06fd1dbadac852fca293f306b1791aac4f8e01cb37ea682485a644ee692aa58b"),
    ],
    trozo=588800,
    solape=2,
)
PISTAS_6 = ["bass", "drums", "other", "vocals", "guitar", "piano"]

MODELO_GUIT = dict(
    archivo="lead_rhythm_guitar.ckpt",
    urls=[(HF + "mel_band_roformer/mbr_lead_rhythm_guitar_listra92.ckpt",
           "b3c47bca33609ca1ba0bb2d2076410bfd1eb941b051b72afc1f3e24d12b17eef")],
    trozo=132300,
    solape=4,
)

KARAOKE = "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"
SHA_KARAOKE = "1de20d459332fe8869aeb01327a31df0032262706e1365114e852dc271779813"
MODELO_COROS = dict(
    archivo=KARAOKE,
    urls=[
        ("https://github.com/nomadkaraoke/python-audio-separator/releases/download/model-configs/" + KARAOKE, SHA_KARAOKE),
        ("https://huggingface.co/jarredou/aufr33-viperx-karaoke-melroformer-model/resolve/main/" + KARAOKE, SHA_KARAOKE),
    ],
    trozo=352800,
    solape=2,
)
MODELO_VOZ = dict(  # Whisper, de OpenAI (licencia MIT): 1,62 GB
    archivo="whisper-large-v3-turbo.safetensors",
    urls=[("https://huggingface.co/openai/whisper-large-v3-turbo/resolve/main/model.safetensors",
           "542566a422ae4f3fd23f1ba11add198fca01bbf82e66e6a2857b3f608b1eb9d1")],
)


class ErrorApp(Exception):
    """Error con un mensaje pensado para mostrarlo tal cual."""


class Cancelado(Exception):
    """El usuario ha cancelado. La lanza `aviso`."""


preferido = "auto"  # «auto», «nvidia» o «cpu»: lo elige la persona y lo pone app.py


def dispositivo(cual=None):
    if (cual or preferido) != "cpu" and torch.cuda.is_available():
        try:  # comprueba que esta version de PyTorch admite la tarjeta
            (torch.ones(8, 8, device="cuda") @ torch.ones(8, 8, device="cuda")).sum().item()
            return torch.device("cuda"), torch.cuda.get_device_name(0)
        except Exception:
            pass
    return torch.device("cpu"), "Procesador (sin tarjeta gráfica)"


# ---------- descargas ----------
def _sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def _descargar(url, parcial, aviso):
    """Descarga en `parcial`, siguiendo desde donde se quedó si el servidor lo admite."""
    hecho = parcial.stat().st_size if parcial.exists() else 0
    cab = {"User-Agent": "Divisigence/1.0"} | ({"Range": f"bytes={hecho}-"} if hecho else {})
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=60)
    except urllib.error.HTTPError as e:
        if e.code == 416:  # no queda nada por descargar: lo decide la comprobación del archivo
            return
        raise
    with r:
        if hecho and not (r.status == 206 and (r.headers.get("Content-Range") or "").startswith(f"bytes {hecho}-")):
            hecho = 0  # el servidor envía el archivo desde el principio
        falta = int(r.headers.get("Content-Length") or 0)
        total = hecho + falta if falta else 0
        with open(parcial, "ab" if hecho else "wb") as f:
            while bloque := r.read(1 << 20):
                f.write(bloque)
                hecho += len(bloque)
                aviso(hecho / total if total else 0, f"{hecho >> 20} de {total >> 20} MB")
    if total and hecho != total:
        raise OSError("la descarga se cortó")


def asegurar_modelo(m, carpeta, aviso):
    destino = Path(carpeta) / m["archivo"]
    if destino.exists():
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    fallos = []
    for url, sha in m["urls"]:
        # Un parcial por archivo distinto, para no mezclar trozos de dos versiones
        parcial = destino.with_suffix(".parcial" if sha == m["urls"][0][1] else f".{sha[:8]}.parcial")
        for _ in range(3):
            reanuda = parcial.exists()
            try:
                _descargar(url, parcial, aviso)
            except (OSError, http.client.HTTPException) as e:  # lo descargado se conserva para seguir después
                fallo = str(e)
                if isinstance(e, urllib.error.HTTPError):
                    break
                continue
            if _sha256(parcial) == sha:
                parcial.replace(destino)
                for p in {destino.with_suffix(f".{s[:8]}.parcial") for _, s in m["urls"]} | {destino.with_suffix(".parcial")}:
                    p.unlink(missing_ok=True)
                return destino
            parcial.unlink()
            fallo = "el archivo descargado no coincide con el original"
            if not reanuda:  # estaba entero y es otro: repetir no serviría
                break
        fallos.append(f"{url.split('/')[2]}: {fallo}")
    raise ErrorApp("No se pudo descargar el modelo. Comprueba la conexión y vuelve a intentarlo: seguirá desde donde se quedó. ("
                   + "; ".join(fallos) + ")")


# ---------- carga ----------
def _pesos(ruta):
    # weights_only impide que el archivo ejecute código al abrirse
    d = torch.load(ruta, map_location="cpu", weights_only=True)
    for clave in ("state_dict", "model_state_dict", "model"):
        if isinstance(d, dict) and isinstance(d.get(clave), dict):
            d = d[clave]
    return d


def _expansion(d, dim):
    return d["mask_estimators.0.to_freqs.0.0.0.weight"].shape[0] // dim


def cargar_6(ruta):
    from roformer.bs_roformer import BSRoformer
    d = _pesos(ruta)
    m = BSRoformer(dim=256, depth=12, stereo=True, num_stems=6, time_transformer_depth=1,
                   freq_transformer_depth=1, dim_head=64, heads=8, flash_attn=True, mask_estimator_depth=2,
                   mlp_expansion_factor=_expansion(d, 256), stft_hop_length=512)
    m.load_state_dict(d)
    return m.eval()


def cargar_mel(ruta, capas):
    from roformer.mel_band_roformer import MelBandRoformer
    d = _pesos(ruta)
    m = MelBandRoformer(dim=384, depth=capas, stereo=True, num_stems=1, time_transformer_depth=1,
                        freq_transformer_depth=1, num_bands=60, dim_head=64, heads=8, attn_dropout=0.0,
                        ff_dropout=0.0, flash_attn=True, mask_estimator_depth=2,
                        mlp_expansion_factor=_expansion(d, 384), stft_hop_length=441)
    m.load_state_dict(d)
    return m.eval()


# ---------- inferencia ----------
def _pasada(modelo, x, n_pistas, trozo, solape, disp, media, aviso):
    paso = trozo // solape
    borde = trozo - paso
    n = x.shape[1]
    modo = "reflect" if n > borde else "constant"
    p = torch.nn.functional.pad(x[None], (borde, borde), mode=modo)[0]
    resto = (-(p.shape[1] - trozo)) % paso if p.shape[1] > trozo else trozo - p.shape[1]
    p = torch.nn.functional.pad(p, (0, resto))
    v = torch.hann_window(trozo + 2, periodic=False)[1:-1]
    suma = torch.zeros(n_pistas, 2, p.shape[1])
    peso = torch.zeros(p.shape[1])
    inicios = range(0, p.shape[1] - trozo + 1, paso)
    for k, a in enumerate(inicios):
        with torch.inference_mode(), torch.autocast(disp.type, torch.float16, enabled=media):
            y = modelo(p[None, :, a:a + trozo].to(disp))
        y = y.reshape(n_pistas, 2, -1).float().cpu()
        if not torch.isfinite(y).all():
            raise FloatingPointError
        largo = min(trozo, y.shape[-1])  # el istft puede devolver unas muestras menos
        suma[..., a:a + largo] += y[..., :largo] * v[:largo]
        peso[a:a + largo] += v[:largo]
        aviso((k + 1) / len(inicios))
    return (suma / peso.clamp_min(1e-6))[..., borde:borde + n]


def inferir(modelo, x, n_pistas, cfg, disp, aviso):
    """Procesa por trozos. Si falta memoria gráfica reduce el trozo y, al final, usa el procesador."""
    trozo, media = cfg["trozo"], disp.type == "cuda"
    while True:
        falta = False
        try:
            modelo.to(disp)
            return _pasada(modelo, x, n_pistas, trozo, cfg["solape"], disp, media, aviso)
        except FloatingPointError:
            if not media:
                raise ErrorApp("El modelo ha devuelto un resultado no válido.")
            media = False  # repetir con precisión completa
        except torch.OutOfMemoryError:
            falta = True
        if falta:
            torch.cuda.empty_cache()
            if trozo // 2 >= 88200:
                trozo = trozo // 2 // 1764 * 1764
            elif preferido == "nvidia":
                raise ErrorApp("La tarjeta gráfica no tiene memoria suficiente. Cierra otros programas que la usen o elige "
                               "«Automático» en «Separar con».")
            else:
                disp, media, trozo = torch.device("cpu"), False, cfg["trozo"]


# ---------- audio ----------
def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


OCULTA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def leer_audio(ruta):
    r = subprocess.run([ffmpeg(), "-v", "error", "-i", str(ruta), "-map", "0:a:0", "-f", "f32le", "-ac", "2",
                        "-ar", str(SR), "-"], capture_output=True, creationflags=OCULTA)
    x = np.frombuffer(r.stdout, np.float32)
    if x.size < SR:
        raise ErrorApp("No he podido leer audio de ese archivo. Prueba con un MP3, WAV, FLAC o M4A.")
    return torch.from_numpy(x.reshape(-1, 2).T.copy())


ESCALA = 4  # igual que en index.html: las pistas pueden pasar de 1 y FLAC no lo admite


def ruta_pista(carpeta, nombre):
    """Archivo de una pista, o None. Hasta la 2.0.4 eran WAV."""
    return next((f for e in ("flac", "wav") if (f := Path(carpeta) / f"{nombre}.{e}").exists()), None)


def guardar(carpeta, nombre, x):
    """FLAC con 20 bits, dividido por ESCALA. Si no cabe ni así, WAV sin comprimir."""
    import soundfile as sf
    cabe = x.abs().max() < ESCALA
    ruta = Path(carpeta) / f"{nombre}.{'flac' if cabe else 'wav'}"
    # Con otro nombre hasta que esté entera: si se cierra la aplicación a medias, no se dará por buena
    t = Path(f"{ruta}.tmp")
    try:
        if cabe:
            q = (x.double() / ESCALA * 2 ** 19).round().clamp(-2 ** 19, 2 ** 19 - 1).to(torch.int32) * 2 ** 12
            sf.write(str(t), q.numpy().T, SR, subtype="PCM_24", format="FLAC")
        else:
            sf.write(str(t), x.numpy().T, SR, subtype="FLOAT", format="WAV")
        t.replace(ruta)
    finally:
        t.unlink(missing_ok=True)


def leer_pista(carpeta, nombre):
    import soundfile as sf
    ruta = ruta_pista(carpeta, nombre)
    x = torch.from_numpy(sf.read(str(ruta), dtype="float32", always_2d=True)[0].T.copy())
    return x * ESCALA if ruta.suffix == ".flac" else x


def compactar(carpeta, nombre):
    """Pasa a FLAC una pista WAV antigua. Solo borra el WAV tras comprobar que la copia es igual."""
    import soundfile as sf
    wav, flac = (Path(carpeta) / f"{nombre}.{e}" for e in ("wav", "flac"))
    if not wav.exists():
        return
    x = torch.from_numpy(sf.read(str(wav), dtype="float32", always_2d=True)[0].T.copy())
    if not x.numel() or not x.abs().max() < ESCALA:
        return
    if not flac.exists():
        guardar(carpeta, nombre, x)
    y = leer_pista(carpeta, nombre)
    if y.shape == x.shape and (x - y).abs().max() < 1e-5:
        wav.unlink()
    else:
        flac.unlink()


def por_lado(guitarra, signo):
    """Extrae lo que suena claramente a un lado (-1 izquierda, 1 derecha)."""
    v = torch.hann_window(4096)
    S = torch.stft(guitarra, 4096, 1024, window=v, return_complex=True)
    P = torch.nn.functional.avg_pool2d((S.abs() ** 2)[None], (3, 5), 1, (1, 2), count_include_pad=False)[0]
    pan = (P[1] - P[0]) / (P.sum(0) + 1e-9)
    mascara = torch.sigmoid((signo * pan - 0.45) * 12)
    return torch.istft(S * mascara, 4096, 1024, window=v, length=guitarra.shape[1])


def _usar(cfg, modelos, cargar, x, n, aviso, que, fase):
    """Descarga (si hace falta), carga y aplica un modelo, y libera la memoria."""
    ruta = asegurar_modelo(cfg, modelos, lambda f, d: aviso(f"Descargando el modelo de {que} (solo la primera vez)", f, d))
    aviso(fase, 0, "")
    modelo = cargar(ruta)
    try:
        return inferir(modelo, x, n, cfg, dispositivo()[0], lambda f: aviso(fase, f, ""))
    finally:
        del modelo
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def separar(entrada, salida, modelos, instrumentos, aviso):
    """Calcula solo las pistas que faltan para esos instrumentos. Devuelve advertencias.

    aviso(fase, fraccion, detalle)
    """
    if preferido == "nvidia" and dispositivo()[0].type != "cuda":  # mejor avisar que tardar una hora sin esperarlo
        raise ErrorApp("No se puede usar la tarjeta NVIDIA. Actualiza su controlador, o elige «Automático» o «Procesador» en "
                       "«Separar con», en Ajustes.")
    salida, notas = Path(salida), []
    hay = lambda n: ruta_pista(salida, n)
    for t in [*salida.glob("*.wav.tmp"), *salida.glob("*.flac.tmp")]:  # de un cierre a medias
        t.unlink(missing_ok=True)

    if not all(hay(n) for n in PISTAS_6):
        aviso("Leyendo la canción", 0, "")
        x = leer_audio(entrada)
        med, des = x.mean(), x.std() + 1e-8
        y = _usar(MODELO_6, modelos, cargar_6, (x - med) / des, 6, aviso, "instrumentos", "Separando los instrumentos") * des
        p = dict(zip(PISTAS_6, y))
        # "otros" recoge lo que falta, para que la suma de todo sea la canción original
        p["other"] = x - sum(v for k, v in p.items() if k != "other")
        aviso("Guardando las pistas", 0.5, "")
        for k, v in p.items():
            guardar(salida, k, v)
        del x, y, p

    if instrumentos.get("guitarras", 0) >= 2:
        g = leer_pista(salida, "guitar")
        if not hay("lead_ia"):
            try:
                guardar(salida, "lead_ia", _usar(MODELO_GUIT, modelos, lambda r: cargar_mel(r, 4), g, 1, aviso,
                                                 "guitarras", "Separando solista y rítmica")[0])
            except Cancelado:
                raise
            except Exception as e:  # el resto de la aplicación sigue siendo útil sin este modelo
                print("Modelo de guitarras:", repr(e))
                notas.append(f"No se ha podido usar el modelo de solista y rítmica ({str(e).splitlines()[0][:200]}). "
                             "Puedes repartir las guitarras por lados.")
        aviso("Repartiendo las guitarras", 0.5, "")
        for n, signo in (("lead_izq", -1), ("lead_der", 1)):
            if not hay(n):
                guardar(salida, n, por_lado(g, signo))
        if instrumentos["guitarras"] >= 3 and hay("lead_ia") and not hay("rit_der"):
            guardar(salida, "rit_der", por_lado(g - leer_pista(salida, "lead_ia"), 1))

    if instrumentos.get("voz") and instrumentos.get("coros") and not hay("voz_ia"):
        try:
            # El modelo devuelve la voz principal (comprobado con el real). Los coros son voces menos voz_ia
            guardar(salida, "voz_ia", _usar(MODELO_COROS, modelos, lambda r: cargar_mel(r, 6), leer_pista(salida, "vocals"),
                                            1, aviso, "coros", "Separando voz y coros")[0])
        except Cancelado:
            raise
        except Exception as e:
            print("Modelo de coros:", repr(e))
            notas.append(f"No se han podido separar los coros ({str(e).splitlines()[0][:200]}). Salen junto a la voz.")
    return notas


# ---------- letra ----------
def _voz(carpeta):
    """La voz separada, en mono y a 16 kHz, que es lo que espera Whisper. None si no se canta."""
    ruta = ruta_pista(carpeta, "vocals")
    if not ruta:
        raise ErrorApp("Falta la pista de la voz. Vuelve a separar la canción desde «Instrumentos».")
    r = subprocess.run([ffmpeg(), "-v", "error", "-i", str(ruta), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                       capture_output=True, creationflags=OCULTA)
    x = np.frombuffer(r.stdout, np.float32).copy()
    if x.size < 16000:
        raise ErrorApp("No se ha podido leer la pista de la voz.")
    tope = np.abs(x).max() * (ESCALA if ruta.suffix == ".flac" else 1)
    return x * (.9 / np.abs(x).max()) if tope > .01 else None


def _se_oye(x, a, b):
    """Si en ese tramo hay voz. Whisper a veces inventa frases donde solo queda un resto de otros instrumentos."""
    nivel = lambda y: float(np.sqrt(np.mean(y ** 2))) if y.size else 0.0
    return nivel(x[int(a * 16000):int(b * 16000) + 1]) > .02 * nivel(x[np.abs(x) > .05])


# Lo que escribe Whisper cuando nadie habla: lo aprendió de subtítulos de vídeos
COLETILLAS = re.compile(r"(thank you|thanks)( so much| very much)?( for (watching|listening))?|(muchas )?gracias( por ver.*)?|you|bye|the end|.*amara\.?org.*")


def _inventada(s):
    """Si una frase de Whisper parece salir del ruido y no de la voz."""
    seguro = float(np.mean([p["probability"] for p in s["words"]]))
    x = " ".join(re.sub(r"[^\w\s.]", "", s["text"]).lower().split()).strip(".")
    return s["avg_logprob"] < -1.5 or bool(COLETILLAS.fullmatch(x)) and (seguro < .75 or "amara" in x)


def transcribir(carpeta, modelos, aviso):
    """Escucha la voz separada. Devuelve frases, cada una con sus palabras: [(texto, inicio, fin), ...]"""
    import whisper
    if preferido == "nvidia" and dispositivo()[0].type != "cuda":
        raise ErrorApp("No se puede usar la tarjeta NVIDIA. Actualiza su controlador, o elige «Automático» o «Procesador» en Ajustes.")
    aviso("Leyendo la voz", 0, "")
    x = _voz(carpeta)
    if x is None:
        return []
    ruta = asegurar_modelo(MODELO_VOZ, modelos, lambda f, d: aviso("Descargando el modelo que reconoce la letra (solo la primera vez)", f, d))
    aviso("Preparando el modelo", 0, "")
    disp, m, hecho = dispositivo()[0], whisper.cargar(ruta), 0

    def sigue(f=None):
        nonlocal hecho
        hecho = hecho if f is None else f
        aviso("Escuchando la voz", hecho, "")
    for capa in (*m.encoder.blocks, *m.decoder.blocks):  # para poder cancelar sin esperar a que acabe el tramo
        capa.register_forward_pre_hook(lambda *_: sigue())
    try:
        while True:
            try:
                # cuDNN no está: lo quita ligero.py. Las pocas convoluciones de Whisper funcionan igual sin él
                # Solo reintenta con algo de azar si se queda repitiendo. Hacerlo también al dudar empeora la voz cantada
                torch.manual_seed(0)
                with torch.inference_mode(), torch.backends.cudnn.flags(enabled=False):
                    r = whisper.preparar(m, disp).transcribe(
                        x, temperature=(0.0, 0.2, 0.4), logprob_threshold=None, word_timestamps=True, condition_on_previous_text=False,
                        fp16=disp.type == "cuda", progress=sigue)
                break
            except torch.OutOfMemoryError:
                if preferido == "nvidia":
                    raise ErrorApp("La tarjeta gráfica no tiene memoria suficiente. Cierra otros programas que la usen o elige "
                                   "«Automático» en Ajustes.")
            torch.cuda.empty_cache()
            disp = torch.device("cpu")
    finally:
        del m
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    frases = [[(p["word"], float(p["start"]), float(p["end"])) for p in s["words"]] for s in r["segments"]
              if s["words"] and not _inventada(s)]
    return [f for f in frases if _se_oye(x, f[0][1], f[-1][2])]
