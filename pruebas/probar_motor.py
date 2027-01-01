"""Comprueba el troceado, la falta de memoria y el reparto por lados. No descarga modelos.

    python pruebas/probar_motor.py
"""
import sys
import warnings
from pathlib import Path

import torch

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import motor  # noqa: E402

CPU = torch.device("cpu")


class Identidad(torch.nn.Module):
    def forward(self, x):
        return x[..., :-176]  # el istft real también devuelve algo menos


class SinMemoria(torch.nn.Module):
    veces = 0

    def forward(self, x):
        self.veces += 1
        if x.shape[-1] > 100000 and self.veces < 9:
            raise torch.OutOfMemoryError("prueba")
        return x


def igual(a, b):
    assert a.shape == b.shape and (a - b).abs().max() < 1e-4


for n in (44100, 132300, 500001, 3000000):
    x = torch.randn(2, n) * .1
    for cfg in (motor.MODELO_6, motor.MODELO_GUIT, motor.MODELO_COROS):
        igual(motor.inferir(Identidad(), x, 1, cfg, CPU, lambda f: None)[0], x)
print("Troceado: bien")

igual(motor.inferir(SinMemoria(), x, 1, motor.MODELO_6, CPU, lambda f: None)[0], x)
print("Falta de memoria: bien")

t = torch.arange(44100 * 3) / 44100
g = (.3 * torch.sin(2 * torch.pi * 220 * t)).repeat(2, 1)  # centro
g[1] += .3 * torch.sin(2 * torch.pi * 880 * t)  # solo a la derecha
der, izq = (motor.por_lado(g, s).pow(2).mean().sqrt().item() for s in (1, -1))
assert der > .1 and izq < .01, (der, izq)
print("Reparto por lados: bien")

# ---------- Whisper, con un modelo diminuto y pesos al azar ----------
import json  # noqa: E402
import struct  # noqa: E402
import tempfile  # noqa: E402

import numpy as np  # noqa: E402
import whisper  # noqa: E402
from whisper.timing import dtw  # noqa: E402
from whisper.tokenizer import get_tokenizer  # noqa: E402

tk = get_tokenizer(True, num_languages=100, language="es")
assert (tk.eot, tk.sot, tk.transcribe, tk.no_speech, tk.no_timestamps, tk.timestamp_begin) == (50257, 50258, 50360, 50363, 50364, 50365)
n = [tk.encoding.ranks[b] for b in (b" A", b"\xc3", b"\xb1", b"o", b" m")]
assert tk.decode(n) == " Año m" and tk.split_to_word_tokens(n)[0] == [" Año", " m"]


def camino(x):  # el cálculo original, casilla a casilla
    N, M = x.shape
    c, t = np.full((N + 1, M + 1), np.inf, np.float32), np.zeros((N + 1, M + 1))
    c[0, 0] = 0
    for j in range(1, M + 1):
        for i in range(1, N + 1):
            a, b, d = c[i - 1, j - 1], c[i - 1, j], c[i, j - 1]
            t[i, j] = 0 if a < b and a < d else 1 if b < a and b < d else 2
            c[i, j] = x[i - 1, j - 1] + (a, b, d)[int(t[i, j])]
    t[0], t[:, 0], i, j, r = 2, 1, N, M, []
    while i or j:
        r.append((i - 1, j - 1))
        i, j = (i - 1, j - 1) if i and j and t[i, j] == 0 else (i - 1, j) if i and (j == 0 or t[i, j] == 1) else (i, j - 1)
    return np.array(r[::-1]).T


for forma in ((1, 1), (7, 60), (40, 300), (30, 9)):
    x = torch.randn(forma)
    assert (dtw(x) == camino(x.double().numpy())).all()

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    whisper.DIMENSIONES = whisper.ModelDimensions(128, 1500, 40, 2, 1, 51866, 448, 40, 20, 4)
    m = whisper.Whisper(whisper.DIMENSIONES)
    torch.nn.init.normal_(m.decoder.positional_embedding)
    cab, datos, p = {"__metadata__": {"a": "b"}}, b"", 0
    for k, v in m.state_dict().items():  # se guarda con los nombres de Hugging Face
        for hf, aqui in reversed(whisper.NOMBRES):
            if aqui == "attn_ln" or aqui == "attn":  # también están dentro de «cross_attn»
                k = ".".join(hf if q == aqui else q for q in k.split("."))
            else:
                k = k.replace(aqui, hf)
        b = v.half().numpy().tobytes()
        cab["model." + k] = dict(dtype="F16", shape=list(v.shape), data_offsets=[p, p + len(b)])
        datos, p = datos + b, p + len(b)
    c = json.dumps(cab).encode()
    (Path(tmp) / "m.safetensors").write_bytes(struct.pack("<Q", len(c)) + c + datos)
    leido = whisper.cargar(Path(tmp) / "m.safetensors")
    for k, v in m.state_dict().items():
        assert torch.equal(leido.state_dict()[k], v.half()), k

    # la voz: fuerte, casi en silencio y sin separar
    motor.asegurar_modelo = lambda *_: Path(tmp) / "m.safetensors"
    motor.preferido = "cpu"
    for fuerza, hay in ((.5, True), (.001, False)):
        motor.guardar(tmp, "vocals", (torch.randn(2, 44100 * 3) * fuerza).clamp(-1, 1))
        v = motor._voz(tmp)
        assert (v is not None and abs(np.abs(v).max() - .9) < 1e-3 and abs(v.size - 48000) < 50) if hay else v is None
        if not hay:
            assert motor.transcribir(tmp, tmp, lambda *_: None) == []

    def para(fase, f, d):
        if fase == "Escuchando la voz":
            raise motor.Cancelado
    motor.guardar(tmp, "vocals", (torch.randn(2, 44100 * 3) * .3).clamp(-1, 1))
    try:
        motor.transcribir(tmp, tmp, para)
        raise AssertionError("debía cancelarse")
    except motor.Cancelado:
        pass
    motor.ruta_pista(tmp, "vocals").unlink()
    try:
        motor.transcribir(tmp, tmp, lambda *_: None)
        raise AssertionError("debía avisar")
    except motor.ErrorApp:
        pass

frase = lambda x, seguro=.9, media=-.3: motor._inventada(dict(text=x, avg_logprob=media, words=[dict(probability=seguro)]))  # noqa: E731
assert frase(" Thank you.", .55) and frase(" Subtítulos por la comunidad de Amara.org") and frase(" Hola", media=-2.7)
assert not frase(" Thank you.") and not frase(" Gracias a ti", .5) and not frase(" Hola", .5)
print("Letra a partir de la voz: bien")
