"""Whisper, de OpenAI (licencia MIT, en LICENSE): reconoce la letra y cuándo se canta cada palabra.

El código sale de openai-whisper 20250625, con lo justo para usarlo sin más dependencias que PyTorch: sin tiktoken, numba,
Triton ni tqdm. Los demás archivos conservan el original; no reescribirlos.
"""
import json
import struct

import numpy as np
import torch

from .model import LayerNorm, ModelDimensions, Whisper

DIMENSIONES = ModelDimensions(128, 1500, 1280, 20, 32, 51866, 448, 1280, 20, 4)
CABEZAS = b"ABzY8j^C+e0{>%RARaKHP%t(lGR*)0g!tONPyhe`"  # las que siguen el ritmo de las palabras, según OpenAI
# El archivo usa los nombres de Hugging Face. El orden importa
NOMBRES = (("encoder.layer_norm", "encoder.ln_post"), ("decoder.layer_norm", "decoder.ln"), ("layers", "blocks"),
           ("self_attn_layer_norm", "attn_ln"), ("encoder_attn_layer_norm", "cross_attn_ln"), ("final_layer_norm", "mlp_ln"),
           ("encoder_attn", "cross_attn"), ("self_attn", "attn"), ("k_proj", "key"), ("q_proj", "query"), ("v_proj", "value"),
           ("out_proj", "out"), ("fc1", "mlp.0"), ("fc2", "mlp.2"), ("embed_positions.weight", "positional_embedding"),
           ("embed_tokens", "token_embedding"))


def cargar(ruta):
    """Lee un .safetensors, que solo contiene números: no puede ejecutar nada al abrirse."""
    datos = np.memmap(ruta, mode="r", dtype=np.uint8)
    n = struct.unpack("<Q", datos[:8].tobytes())[0]
    pesos = {}
    for k, v in json.loads(datos[8:8 + n].tobytes()).items():
        if k != "__metadata__":
            a, b = v["data_offsets"]
            k = k.removeprefix("model.")
            for hf, aqui in NOMBRES:
                k = k.replace(hf, aqui)
            pesos[k] = torch.from_numpy(datos[8 + n + a:8 + n + b].view(dict(F16=np.float16)[v["dtype"]]).reshape(v["shape"]).copy())
    with torch.device("meta"):
        m = Whisper(DIMENSIONES)
    m.load_state_dict(pesos, assign=True)
    m.decoder.mask = torch.full((DIMENSIONES.n_text_ctx,) * 2, -np.inf).triu_(1)  # no viene en el archivo
    m.set_alignment_heads(CABEZAS)
    return m.eval()


def preparar(m, disp):
    """En la tarjeta, con media precisión salvo las normalizaciones, que la necesitan entera."""
    m.to(disp).to(torch.float16 if disp.type == "cuda" else torch.float32)
    for c in m.modules():
        if isinstance(c, LayerNorm):
            c.float()
    return m
