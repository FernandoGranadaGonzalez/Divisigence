"""Comprueba las descargas, el guardado de pistas y la limpieza al arrancar. No usa internet ni tus canciones.

    python pruebas/probar_datos.py
"""
import hashlib
import json
import os
import sys
import tempfile
import threading
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

warnings.filterwarnings("ignore")
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["SG_DATOS"] = tmp.name
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import soundfile  # noqa: E402
import torch  # noqa: E402

import app  # noqa: E402
import motor  # noqa: E402

# ---------- descargas ----------
BUENO, OTRO = os.urandom(3_000_000), os.urandom(2_000_000)
pedidos = []


class Servidor(BaseHTTPRequestHandler):
    """/corta envía como mucho 1 MB cada vez; /sinrango no sabe reanudar; /mal da otro archivo; /no falla."""

    def do_GET(self):
        rango = self.headers.get("Range")
        pedidos.append((self.path, rango))
        if self.path == "/no":
            return self.send_error(404)
        datos = OTRO if self.path in ("/mal", "/otro") else BUENO
        a = int(rango[6:-1]) if rango and self.path != "/sinrango" else 0
        if a >= len(datos):
            return self.send_error(416)
        self.send_response(206 if a else 200)
        if a:
            self.send_header("Content-Range", f"bytes {a}-{len(datos) - 1}/{len(datos)}")
        self.send_header("Content-Length", str(len(datos) - a))
        self.end_headers()
        self.wfile.write(datos[a:a + 1_000_000] if self.path == "/corta" else datos[a:])

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
threading.Thread(target=srv.serve_forever, daemon=True).start()
sha = lambda b: hashlib.sha256(b).hexdigest()


def bajar(caso, *rutas, previo=None):
    pedidos.clear()
    c = Path(tmp.name) / "modelos" / caso
    c.mkdir(parents=True)
    if previo is not None:
        (c / "m.parcial").write_bytes(previo)
    urls = [(f"http://127.0.0.1:{srv.server_port}{r}", s) for r, s in rutas]
    try:
        r = motor.asegurar_modelo(dict(archivo="m.ckpt", urls=urls), c, lambda f, d: None).read_bytes()
        assert [x.name for x in c.iterdir()] == ["m.ckpt"], "quedan restos"
        return r
    except motor.ErrorApp:
        assert not (c / "m.ckpt").exists()
        return None


B, O = sha(BUENO), sha(OTRO)
assert bajar("corta", ("/corta", B)) == BUENO and pedidos[1:] == [("/corta", "bytes=1000000-"), ("/corta", "bytes=2000000-")]
assert bajar("reanuda", ("/bien", B), previo=BUENO[:500]) == BUENO and pedidos == [("/bien", "bytes=500-")]
assert bajar("sinrango", ("/sinrango", B), previo=BUENO[:500]) == BUENO
assert bajar("completo", ("/bien", B), previo=BUENO) == BUENO
assert bajar("dañado", ("/bien", B), previo=b"x" * 500) == BUENO
assert bajar("mal", ("/mal", B)) is None and len(pedidos) == 1
assert bajar("alternativa", ("/no", B), ("/otro", O), previo=BUENO[:500]) == OTRO  # no mezcla versiones
assert bajar("nada", ("/no", B), previo=BUENO[:500]) is None
assert (Path(tmp.name) / "modelos/nada/m.parcial").stat().st_size == 500  # se conserva para seguir
print("Descargas: bien")

# ---------- pistas ----------
f, x = Path(tmp.name) / "p.wav", torch.randn(2, 44100) * .1
escribir = soundfile.write


def a_medias(ruta, *a, **k):
    Path(ruta).write_bytes(b"RIFF")
    raise OSError("disco lleno")


soundfile.write = a_medias
try:
    motor.guardar(f, x)
    raise AssertionError("debía fallar")
except OSError:
    pass
soundfile.write = escribir
assert not f.exists() and not Path(f"{f}.tmp").exists()
motor.guardar(f, x)
assert torch.equal(motor.leer_pista(f), x)
print("Guardado de pistas: bien")

# ---------- limpieza al arrancar ----------


def cancion(i, ficha, pistas):
    c = app.CANCIONES / i
    c.mkdir()
    (c / "original.mp3").write_bytes(b"x")
    if ficha is not None:
        (c / "cancion.json").write_text(ficha, "utf-8")
    for n in pistas:
        (c / f"{n}.wav").write_bytes(b"x")
    return c


P = motor.PISTAS_6
buena = cancion("a" * 12, json.dumps(dict(titulo="Buena", fecha=1, lista=True)), P)
rota = cancion("b" * 12, '{"titulo": "Ro', P)
sinficha = cancion("c" * 12, None, P)
casi = cancion("d" * 12, json.dumps(dict(titulo="Casi", fecha=2, lista=False)), P)
medias = cancion("e" * 12, json.dumps(dict(titulo="Medias", fecha=3, lista=False)), P[:3])
subida = cancion("f" * 12, None, [])
uso = cancion("0" * 12, json.dumps(dict(titulo="En uso", fecha=4, lista=True)), P)
leer = app.leer


def en_uso(c):
    if c == uso:
        raise PermissionError("en uso")
    return leer(c)


app.leer = en_uso
app.limpiar()
app.leer = leer
assert not medias.exists() and not subida.exists()
assert leer(buena) == dict(titulo="Buena", fecha=1, lista=True) and leer(uso)["titulo"] == "En uso"
assert leer(rota)["lista"] and leer(sinficha)["lista"] and (rota / "cancion.json.mal").exists()
assert leer(casi)["titulo"] == "Casi" and leer(casi)["lista"]
titulos = {c["titulo"] for c in app.app.test_client().get("/api/estado", headers={"X-Clave": app.CLAVE}).json["canciones"]}
assert titulos == {"Buena", "Casi", "En uso", "Canción recuperada"}
print("Limpieza al arrancar: bien")
