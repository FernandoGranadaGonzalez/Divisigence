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
