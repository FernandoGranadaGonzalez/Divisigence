"""Comprueba las descargas, el guardado de pistas, la limpieza al arrancar, cancelar y cambiar nombres. No usa internet ni tus canciones.

    python pruebas/probar_datos.py
"""
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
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
import etiquetas  # noqa: E402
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
C = Path(tmp.name) / "pistas"
C.mkdir()
x = torch.randn(2, 44100) * .1
x[0, 100], x[1, 200] = 1.7, -3.9  # una pista separada puede pasar de 1
escribir = soundfile.write


def a_medias(ruta, *a, **k):
    Path(ruta).write_bytes(b"fLaC")
    raise OSError("disco lleno")


soundfile.write = a_medias
try:
    motor.guardar(C, "p", x)
    raise AssertionError("debía fallar")
except OSError:
    pass
soundfile.write = escribir
assert not list(C.iterdir())
motor.guardar(C, "p", x)
assert motor.ruta_pista(C, "p").name == "p.flac" and (motor.leer_pista(C, "p") - x).abs().max() < 1e-5
motor.guardar(C, "alta", x * 2)  # no cabe en FLAC
assert motor.ruta_pista(C, "alta").name == "alta.wav" and torch.equal(motor.leer_pista(C, "alta"), x * 2)
print("Guardado de pistas: bien")

vieja = lambda n, y: soundfile.write(str(C / f"{n}.wav"), y.numpy().T, 44100, subtype="FLOAT", format="WAV")
vieja("v", x)
motor.compactar(C, "v")
assert not (C / "v.wav").exists() and (motor.leer_pista(C, "v") - x).abs().max() < 1e-5
vieja("v", x * .5)  # el FLAC que hay no coincide: no se puede perder el WAV
motor.compactar(C, "v")
assert (C / "v.wav").exists() and not (C / "v.flac").exists()
motor.compactar(C, "alta")
assert (C / "alta.wav").exists()
(C / "rota.wav").write_bytes(b"RIFF")
try:
    motor.compactar(C, "rota")
except Exception:
    pass
assert (C / "rota.wav").exists() and not (C / "rota.flac").exists()
print("Compactar pistas antiguas: bien")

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

# ---------- cancelar y cambiar el nombre ----------
web, H = app.app.test_client(), {"X-Clave": app.CLAVE}


def separar_falso(entrada, salida, modelos, instrumentos, aviso):
    while True:
        aviso("Separando", .5, "")
        time.sleep(.01)


def cancelar(i):
    assert web.post(f"/api/cancion/{i}/separar", json=dict(guitarras=1), headers=H).status_code == 200
    time.sleep(.1)
    web.post(f"/api/trabajo/{i}/cancelar", headers=H)
    for _ in range(300):
        if (e := web.get(f"/api/trabajo/{i}", headers=H).json["estado"]) != "en marcha":
            return e
        time.sleep(.01)


bien, motor.separar = motor.separar, separar_falso
nueva = web.post("/api/subir?nombre=Nueva.mp3", data=b"x", headers=H).json["id"]
assert cancelar(nueva) == "cancelada" and not (app.CANCIONES / nueva).exists()
antes = leer(buena)
assert cancelar(buena.name) == "cancelada" and leer(buena) == antes and motor.ruta_pista(buena, "bass")
with app.turno:  # también mientras espera su turno
    assert cancelar(buena.name) == "cancelada"
assert not app.turno.locked()


def modelo_cancelado(*a):
    raise motor.Cancelado


# separar() no debe confundir la cancelación con un fallo del modelo
motor.separar, usar = bien, motor._usar
motor._usar = modelo_cancelado
for ins in (dict(guitarras=2), dict(voz=True, coros=True)):
    c = app.CANCIONES / ("1" * 12)
    c.mkdir(exist_ok=True)
    for n in P:
        motor.guardar(c, n, x)
    try:
        motor.separar(None, c, None, ins, lambda *a: None)
        raise AssertionError("debía cancelarse")
    except motor.Cancelado:
        pass
print("Cancelar: bien")

# ---------- voz y coros ----------
# El modelo real devuelve la voz principal. Con la mezcla entera quita los instrumentos: así se comprobó
voz, resto = torch.randn(2, 44100) * .1, torch.randn(2, 44100) * .02
motor.guardar(c, "vocals", voz + resto)
motor._usar = lambda *a: voz[None]
motor.separar(None, c, None, dict(voz=True, coros=True), lambda *a: None)
motor._usar = usar
assert (motor.leer_pista(c, "voz_ia") - voz).abs().max() < 1e-5 and not motor.ruta_pista(c, "coros")
html = (Path(app.__file__).parent / "index.html").read_text("utf-8")
assert "pon('voz','Voz',{voz_ia:1});pon('coros','Coros',{vocals:1,voz_ia:-1})" in html
motor.ruta_pista(c, "voz_ia").replace(c / "coros.flac")  # así la guardaba la 2.1.0
app.corregir_coros()
app.corregir_coros()
assert not motor.ruta_pista(c, "coros") and (motor.leer_pista(c, "voz_ia") - voz).abs().max() < 1e-5
print("Voz y coros: bien")

assert web.post(f"/api/cancion/{buena.name}/titulo", json=dict(titulo="  Otro   «nombre»/1 "), headers=H).json["titulo"] == "Otro «nombre»/1"
assert leer(buena) == {**antes, "titulo": "Otro «nombre»/1"}
assert web.post(f"/api/cancion/{buena.name}/titulo", json=dict(titulo="  "), headers=H).status_code == 400
print("Cambiar el nombre: bien")

# ---------- metadatos ----------
FF = motor.ffmpeg()
JPG, PNG = (app.subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64", "-frames:v", "1", "-c:v", f, "-f",
                                "image2pipe", "-"], capture_output=True).stdout for f in ("mjpeg", "png"))
DATOS = dict(titulo="Canción ñ «日本» ; = # \\ x", artista="Estopa", interpretes="Ana & Luis", album="¿La Calle?", artista_album="Varios",
             ano="2004", genero="Rock", compositor="José", pista="3/11", disco="1/2", comentario="uno\ndos = 2")
app.motor.torch.manual_seed(0)
motor.guardar(Path(tmp.name), "tono", torch.randn(2, 44100) * .1)
wav = app.subprocess.run([FF, "-v", "error", "-i", str(Path(tmp.name) / "tono.flac"), "-c:a", "pcm_s16le", "-bitexact", "-f", "wav",
                          str(Path(tmp.name) / "tono.wav")], capture_output=True) and (Path(tmp.name) / "tono.wav").read_bytes()
os.environ["SG_GUARDAR_EN"] = tmp.name


def leer_archivo(f):
    return etiquetas.leer(f, FF)


def sonido(f):
    return app.subprocess.run([FF, "-v", "error", "-i", str(f), "-map", "0:a", "-f", "md5", "-"], capture_output=True).stdout


def exportar(i, tipo, nombre="Prueba - Backing Track"):
    r = web.post(f"/api/guardar?cancion={i}&tipo={tipo}&nombre={nombre}", data=wav, headers=H).json
    assert Path(r["ruta"]).name == f"{nombre}.{tipo}"
    return Path(r["ruta"])


for imagen in (JPG, PNG):
    for tipo, f in (("wav", etiquetas.en_wav(wav, DATOS, imagen)), ("mp3", None)):
        i = web.post(f"/api/subir?nombre=03 archivo.{tipo}", data=f or salida.read_bytes(), headers=H).json["id"]
        c = web.get(f"/api/cancion/{i}", headers=H).json
        assert c["titulo"] == DATOS["titulo"] and c["meta"] == DATOS and c["portada"]  # se leen al subirla
        assert web.get(f"/api/cancion/{i}/portada", headers=H).data == imagen
        salida = exportar(i, "mp3")
        assert leer_archivo(salida) == (DATOS, imagen)  # y se conservan al exportar
        assert leer_archivo(exportar(i, "wav")) == (DATOS, imagen) and sonido(salida.with_suffix(".wav")) == sonido(Path(tmp.name) / "tono.wav")

nuevos = DATOS | dict(titulo="  Otra\x00  ", artista="Nadie", desconocido="x")
r = web.post(f"/api/cancion/{i}/meta", json=nuevos, headers=H).json
assert r["titulo"] == "Otra" and r["meta"] == DATOS | dict(titulo="Otra", artista="Nadie")
assert web.post(f"/api/cancion/{i}/meta", json=dict(titulo=""), headers=H).json["meta"]["titulo"] == "Otra"
web.post(f"/api/cancion/{i}/titulo", json=dict(titulo="Tercera"), headers=H)
assert web.post(f"/api/cancion/{i}/portada", data=b"<svg/>", headers=H).status_code == 400
app.cambiar(app.carpeta(i), lista=True)
con_portada = lambda: next(c["portada"] for c in web.get("/api/estado", headers=H).json["canciones"] if c["id"] == i)
assert con_portada() is True  # la barra lateral solo pide las que existen
web.post(f"/api/cancion/{i}/portada", data=b"", headers=H)
assert con_portada() is False
c = web.get(f"/api/cancion/{i}", headers=H).json
assert c["meta"]["titulo"] == "Tercera" and not c["portada"]  # quitada: no vuelve la del original
assert leer_archivo(exportar(i, "mp3"))[1] is None

i = web.post("/api/subir?nombre=Sin datos.wav", data=wav, headers=H).json["id"]
assert web.get(f"/api/cancion/{i}", headers=H).json["titulo"] == "Sin datos" and leer_archivo(exportar(i, "wav"))[0]["titulo"] == "Sin datos"
f = app.CANCIONES / i / "cancion.json"  # separada con una versión anterior
f.write_text(json.dumps({k: v for k, v in json.loads(f.read_text("utf-8")).items() if k != "meta"}), "utf-8")
assert web.get(f"/api/cancion/{i}", headers=H).json["meta"]["titulo"] == ""
assert etiquetas.leer(Path("no existe"), FF) == (etiquetas.limpiar({}), None)
print("Metadatos: bien")

# ---------- aviso de versión nueva ----------
class GitHub(BaseHTTPRequestHandler):
    respuesta, veces = b"", 0

    def do_GET(self):
        GitHub.veces += 1
        self.send_response(200)
        self.end_headers()
        self.wfile.write(GitHub.respuesta)

    def log_message(self, *a):
        pass


falso = ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
threading.Thread(target=falso.serve_forever, daemon=True).start()
app.ULTIMA = f"http://127.0.0.1:{falso.server_port}/"


def novedad(etiqueta, version="2.3.0"):
    app.VERSION, GitHub.respuesta = version, json.dumps(dict(tag_name=etiqueta)).encode()
    return web.get("/api/novedad", headers=H).json


assert web.get("/api/estado", headers=H).json["avisar"] is False
assert novedad("v9.9.9") == dict(nueva=None) and GitHub.veces == 0  # sin permiso no se conecta
web.post("/api/preferencias", json=dict(avisar=True), headers=H)
assert web.get("/api/estado", headers=H).json["avisar"] is True
assert novedad("v2.3.1")["nueva"] == "2.3.1" and novedad("v2.10.0")["nueva"] == "2.10.0"
for igual in ("v2.3.0", "v2.2.9", "prueba"):
    assert novedad(igual) == dict(nueva=None)
assert novedad("v9.9.9", "en desarrollo") == dict(nueva=None)
GitHub.respuesta = b"<html>"
assert web.get("/api/novedad", headers=H).json == dict(nueva=None, error=True)
app.PREFERENCIAS.write_text("[]")
assert web.get("/api/estado", headers=H).json["avisar"] is False
print("Aviso de versión nueva: bien")

# ---------- letra ----------
import letras  # noqa: E402

letras.BUSCADOR = app.ULTIMA
L = [dict(t=None, x="Sin marcar"), dict(t=9.999, x="  Dos  "), dict(t=1, x="Uno"), dict(t=-4, x="Mal"), "basura", dict(t=20, x="")]
r = web.post(f"/api/cancion/{i}/letra", json=L, headers=H).json["letra"]
assert r == [dict(t=1, x="Uno"), dict(t=10.0, x="Dos"), dict(t=20, x=""), dict(t=None, x="Sin marcar"), dict(t=None, x="Mal")]
assert web.get(f"/api/cancion/{i}", headers=H).json["letra"] == r


def busca(canciones, titulo="Canción (Live)", artista="Alguien"):
    GitHub.veces, GitHub.respuesta = 0, canciones if isinstance(canciones, bytes) else json.dumps(canciones).encode()
    web.post(f"/api/cancion/{i}/meta", json=dict(titulo=titulo, artista=artista), headers=H)
    return web.post(f"/api/cancion/{i}/letra/buscar", json=dict(dura=200), headers=H).json


def c(nombre="Cancion", dura=200, con=None, sin=None, **k):
    return dict(trackName=nombre, duration=dura, syncedLyrics=con, plainLyrics=sin, **k)


assert busca([c(con="x")], artista="") == dict(faltan=True) and GitHub.veces == 0  # sin artista no se conecta
assert busca([]) == dict(nada=True) and GitHub.veces == 2  # también prueba sin «(Live)»
assert busca([c("Otra", con="x"), c(dura=230, con="x")]) == dict(nada=True)  # ni otra canción ni otra versión
assert busca([c(sin="a"), c(dura=207, con="lejos"), c(dura=202, con="cerca")])["lrc"] == "cerca"
assert busca([c(sin="a")]) == dict(lrc="", texto="a", instrumental=False, diferencia=0)
assert busca([c(instrumental=True)])["instrumental"] is True
assert busca(b"<html>") == dict(error=True)
r = web.post(f"/api/guardar?cancion={i}&tipo=lrc&nombre=Letra", data="[00:01.00]Ñu".encode(), headers=H).json
assert Path(r["ruta"]).name == "Letra.lrc" and Path(r["ruta"]).read_text("utf-8") == "[00:01.00]Ñu"
print("Letra: bien")

# ---------- letra a partir de la voz ----------
F = [[(" uno", 1, 1.4), (" dos", 1.4, 2), (" tres", 6, 7)],  # una pausa larga separa dos líneas
     [(" Una", 8, 8.2), (" frase", 8.2, 8.6), (" bastante", 8.6, 9), (" larga,", 9, 9.5), (" que", 9.6, 9.8), (" sigue", 9.8, 10),
      (" después", 10, 10.5), (" de", 10.5, 10.6), (" la", 10.6, 10.7), (" coma", 10.7, 11)],
     [(" ...", 12, 13)], [(" Fin", 30, 31)]]
assert letras.lineas(F) == [dict(t=1, x="Uno dos"), dict(t=6, x="Tres"), dict(t=8, x="Una frase bastante larga"),
                            dict(t=9.6, x="Que sigue después de la coma"), dict(t=12, x=""), dict(t=30, x="Fin")]
assert letras.lineas([]) == []


def analiza(transcribir, cancelar=False):
    motor.transcribir = transcribir
    assert web.post(f"/api/cancion/{i}/letra/analizar", json={}, headers=H).status_code == 200
    assert web.post(f"/api/cancion/{i}/letra/analizar", json={}, headers=H).status_code == 409  # de una en una
    if cancelar:
        web.post(f"/api/trabajo/{i}/cancelar", headers=H)
    for _ in range(100):
        t = web.get(f"/api/trabajo/{i}", headers=H).json
        if t["estado"] != "en marcha":
            return t
        time.sleep(.05)


def lenta(carpeta, modelos, aviso):
    for _ in range(100):
        aviso("Escuchando la voz", .5, "")
        time.sleep(.02)


def rota(*_):
    time.sleep(.2)
    raise ValueError("prueba")


def buena(*_):
    time.sleep(.2)
    return F


transcribir = motor.transcribir
app.cambiar(app.carpeta(i), lista=True)
antes = web.get(f"/api/cancion/{i}", headers=H).json
t = analiza(buena)
assert t["estado"] == "lista" and len(t["letra"]) == 6
assert analiza(lenta, cancelar=True)["estado"] == "cancelada"
t = analiza(rota)
assert t["estado"] == "error" and "análisis de la letra" in t["error"]
assert web.get(f"/api/cancion/{i}", headers=H).json == antes  # ni cancelar ni fallar tocan la canción
motor.transcribir = transcribir
assert web.get("/api/estado", headers=H).json["oido"] is False
print("Letra a partir de la voz: bien")

# ---------- con qué se separa ----------
web.post("/api/preferencias", json=dict(avisar=True), headers=H)
web.post("/api/preferencias", json=dict(separar="cpu"), headers=H)
e = web.get("/api/estado", headers=H).json
assert e["separar"] == "cpu" and e["avisar"] is True and e["gpu"] is False and motor.dispositivo()[0].type == "cpu"
web.post("/api/preferencias", json=dict(separar="tostadora"), headers=H)
assert app.preferencias()["separar"] == "auto" and motor.preferido == "auto"

hay_cuda, torch.cuda.is_available = torch.cuda.is_available, lambda: False
motor.preferido = "nvidia"
try:
    motor.separar(None, tmp.name, None, {}, lambda *a: None)
    raise AssertionError("debía avisar")
except motor.ErrorApp:
    pass  # pidió la tarjeta y no la hay: no debe tardar una hora sin avisar
motor.preferido, torch.cuda.is_available = "auto", hay_cuda

datos, abiertos, cerrada = Path(tmp.name), [], threading.Event()
pedir = lambda x: web.post("/api/edicion", json=dict(edicion=x), headers=H).status_code  # noqa: E731
app.cerrar, app.subprocess = cerrada.set, type("S", (), dict(Popen=abiertos.append))
(datos / "instalado-2.txt").write_text("ok")
assert pedir("cpu") == 400  # sin lanzador no se puede
app.LANZADOR = Path(__file__)
assert pedir("otra") == 400
with app.turno:
    assert pedir("cpu") == 409
assert (datos / "instalado-2.txt").exists() and not abiertos
assert pedir("cpu") == 200 and cerrada.wait(5) and len(abiertos) == 1
assert (datos / "edicion.txt").read_text() == "cpu" and (datos / "cambiando.txt").exists() and not (datos / "instalado-2.txt").exists()
(datos / "mensaje.txt").write_text("Hola", "utf-8")
assert [web.get("/api/estado", headers=H).json["mensaje"] for _ in "12"] == ["Hola", ""]
print("NVIDIA o procesador: bien")
