"""Divisigence: ventana de escritorio y su canal interno."""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import warnings
import webbrowser
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DATOS = Path(os.environ.get("SG_DATOS") or
             Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "SeparadorGuitarras")
CANCIONES = DATOS / "canciones"
CANCIONES.mkdir(parents=True, exist_ok=True)
if sys.stdout is None:  # en Windows se abre sin consola: los mensajes van a un archivo
    sys.stdout = sys.stderr = open(DATOS / "registro.txt", "w", encoding="utf-8", buffering=1)

from flask import Flask, abort, jsonify, request, send_file  # noqa: E402
from werkzeug.serving import WSGIRequestHandler, make_server  # noqa: E402

warnings.filterwarnings("ignore")
sys.path.insert(0, str(AQUI))
import etiquetas  # noqa: E402
import letras  # noqa: E402
import ligero  # noqa: E402
import motor  # noqa: E402

CLAVE = os.environ.get("SG_CLAVE") or secrets.token_urlsafe(24)
PISTAS = {*motor.PISTAS_6, "lead_ia", "lead_izq", "lead_der", "rit_der", "voz_ia"}
VERSION = (AQUI / "version.txt").read_text().strip() if (AQUI / "version.txt").exists() else "en desarrollo"  # lo crea empaquetar.sh
PREFERENCIAS = DATOS / "preferencias.json"
LANZADOR = AQUI.parent / "Divisigence.exe"
REPO = "FernandoGranadaGonzalez/Divisigence"
ULTIMA = f"https://api.github.com/repos/{REPO}/releases/latest"
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 2 << 30
trabajos, turno, escritura = {}, threading.Lock(), threading.Lock()
ventana = None


@app.before_request
def solo_esta_ventana():
    # Sin la clave de esta sesión, ningún otro programa ni página web puede usar el canal
    dada = request.args.get("clave", "") if request.path == "/" else request.headers.get("X-Clave", "")
    if not secrets.compare_digest(dada.encode(), CLAVE.encode()):
        abort(403)


def carpeta(i):
    if not re.fullmatch(r"[0-9a-f]{12}", i) or not (CANCIONES / i).is_dir():
        abort(404)
    return CANCIONES / i


def leer(c):
    return json.loads((c / "cancion.json").read_text("utf-8"))


def cambiar(c, **datos):
    with escritura:
        f = c / "cancion.json"
        d = (leer(c) if f.exists() else {}) | datos
        t = c / "cancion.tmp"
        t.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
        t.replace(f)


def lista():
    for c in CANCIONES.iterdir():
        try:
            yield c, leer(c)
        except (OSError, ValueError):
            yield c, {}


def corregir_coros():
    """Hasta la 2.1.0 la voz principal se guardaba con el nombre «coros». El audio es bueno: basta con renombrarlo."""
    for c in CANCIONES.iterdir():
        try:
            if (f := motor.ruta_pista(c, "coros")) and not motor.ruta_pista(c, "voz_ia"):
                f.replace(c / f"voz_ia{f.suffix}")
        except OSError as e:  # se intentará la próxima vez
            print("No se pudieron corregir los coros de", c.name, repr(e))


def limpiar():
    """Borra lo que se quedó a medias al cerrar la aplicación. Una canción con sus pistas no se borra nunca."""
    for c in [c for c in CANCIONES.iterdir() if c.is_dir()]:
        f, entera = c / "cancion.json", all(motor.ruta_pista(c, n) for n in motor.PISTAS_6)
        try:
            d = leer(c)
            if not isinstance(d, dict):
                raise ValueError("no es una ficha")
        except (FileNotFoundError, ValueError):  # ficha perdida o dañada
            d = None
        except OSError:  # quizá esté en uso: se deja para la próxima vez
            continue
        if d and d.get("lista"):
            continue
        if not entera:
            shutil.rmtree(c, ignore_errors=True)
            continue
        try:
            if d is None and f.exists():
                f.replace(c / "cancion.json.mal")
            cambiar(c, titulo=(d or {}).get("titulo") or "Canción recuperada", lista=True,
                    fecha=(d or {}).get("fecha") or motor.ruta_pista(c, "guitar").stat().st_mtime,
                    ia=bool(motor.ruta_pista(c, "lead_ia")), coros=bool(motor.ruta_pista(c, "voz_ia")))
        except OSError as e:
            print("No se pudo recuperar", c.name, repr(e))


def compactar():
    """Pasa a FLAC las canciones separadas con versiones anteriores, sin estorbar a las separaciones."""
    for c in list(CANCIONES.iterdir()):
        for n in sorted(PISTAS):
            try:
                with turno:
                    if (c / "cancion.json").exists():
                        motor.compactar(c, n)
            except Exception as e:  # la pista WAV sigue ahí: se intentará la próxima vez
                print("No se pudo compactar", c.name, n, repr(e))


@app.get("/")
def inicio():
    return (AQUI / "index.html").read_text("utf-8").replace("__CLAVE__", CLAVE)


def preferencias():
    """Con valores de fábrica para lo que falte o esté dañado."""
    try:
        d = json.loads(PREFERENCIAS.read_text("utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    return dict(avisar=d.get("avisar") is True, separar=d.get("separar") if d.get("separar") in ("nvidia", "cpu") else "auto")


def preferir(**nuevas):
    with escritura:
        t = PREFERENCIAS.with_suffix(".tmp")
        t.write_text(json.dumps(preferencias() | nuevas), "utf-8")
        t.replace(PREFERENCIAS)
    motor.preferido = preferencias()["separar"]


@app.post("/api/preferencias")
def guardar_preferencias():
    preferir(**{k: v for k, v in request.get_json().items() if k in ("avisar", "separar")})
    return jsonify(ok=True)


@app.post("/api/edicion")
def edicion():
    """Cambia PyTorch entre NVIDIA y procesador. Lo hace el lanzador, con la aplicación ya cerrada."""
    e = request.get_json().get("edicion")
    if e not in ("nvidia", "cpu") or not LANZADOR.exists():
        abort(400)
    if any(t["estado"] == "en marcha" for t in trabajos.values()) or turno.locked():
        abort(409)
    marca, cambiando = DATOS / "instalado-2.txt", DATOS / "cambiando.txt"  # ver preparar.py
    (DATOS / "edicion.txt").write_text(e)
    marca.replace(cambiando)
    try:
        subprocess.Popen([str(LANZADOR)])
    except OSError:
        cambiando.replace(marca)
        (DATOS / "edicion.txt").unlink()
        raise
    preferir(separar="cpu" if e == "cpu" else "auto")
    threading.Timer(.7, cerrar).start()
    return jsonify(ok=True)


def cerrar():
    os._exit(0)


def mensaje():
    """Aviso que haya dejado la preparación. Se enseña una sola vez."""
    f = DATOS / "mensaje.txt"
    try:
        m = f.read_text("utf-8")
        f.unlink()
        return m
    except OSError:
        return ""


def numeros(v):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(v))
    return tuple(map(int, m.groups())) if m else None


@app.get("/api/novedad")
def novedad():
    """Pregunta a GitHub por la última versión, solo si la persona lo ha activado. No envía ningún dato suyo."""
    if not preferencias()["avisar"]:
        return jsonify(nueva=None)
    try:
        p = urllib.request.Request(ULTIMA, headers={"User-Agent": "Divisigence", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(p, timeout=8) as r:
            ultima = numeros(json.loads(r.read(1 << 20))["tag_name"])
    except Exception as e:  # sin internet, o GitHub no responde: no es un problema para seguir trabajando
        print("No se pudo comprobar la versión:", repr(e))
        return jsonify(nueva=None, error=True)
    esta = numeros(VERSION)
    return jsonify(nueva=".".join(map(str, ultima)) if ultima and esta and ultima > esta else None)


@app.post("/api/descarga")
def descarga():
    webbrowser.open(f"https://github.com/{REPO}/releases/latest")
    return jsonify(ok=True)


@app.get("/api/estado")
def estado():
    d, nombre = motor.dispositivo()
    c = [dict(id=c.name, titulo=d["titulo"], fecha=d["fecha"], portada=(c / "portada").exists()) for c, d in lista() if d.get("lista")]
    return jsonify(**preferencias(), version=VERSION, gpu=d.type == "cuda", nombre=nombre, mensaje=mensaje(),
                   oido=(DATOS / "modelos" / motor.MODELO_VOZ["archivo"]).exists(),
                   edicion="nvidia" if motor.torch.version.cuda else "cpu", tarjeta=ligero.hay_nvidia(), cambiable=LANZADOR.exists(),
                   canciones=sorted(c, key=lambda x: -x["fecha"]))


def empezar(i, hacer, que, *algo):
    """Lanza una tarea larga sobre una canción. Solo puede haber una a la vez por canción."""
    if trabajos.get(i, {}).get("estado") == "en marcha":
        abort(409)
    trabajos[i] = dict(estado="en marcha", fase="Preparando", progreso=0, detalle="", cancelar=False)
    threading.Thread(target=trabajar, args=(i, hacer, que, *algo), daemon=True).start()
    return jsonify(ok=True)


def pistas(t, c, aviso, instrumentos):
    notas = motor.separar(next(c.glob("original*")), c, DATOS / "modelos", instrumentos, aviso)
    cambiar(c, lista=True, notas=notas, instrumentos=instrumentos,
            ia=bool(motor.ruta_pista(c, "lead_ia")), coros=bool(motor.ruta_pista(c, "voz_ia")))


def escuchar(t, c, aviso):
    # No se guarda aquí: lo hace la interfaz, y así se puede deshacer
    t["letra"] = letras.lineas(motor.transcribir(c, DATOS / "modelos", aviso))


def trabajar(i, hacer, que, *algo):
    t, c = trabajos[i], CANCIONES / i
    nueva = not leer(c).get("lista")

    def aviso(fase, f, d):
        if t["cancelar"]:
            raise motor.Cancelado
        t.update(fase=fase, progreso=f, detalle=d)
    try:
        while not turno.acquire(timeout=.3):
            aviso("Esperando a que termine otra tarea", 0, "")
        try:
            hacer(t, c, aviso, *algo)
        finally:
            turno.release()
        t["estado"] = "lista"
        return
    except motor.Cancelado:
        if nueva:
            shutil.rmtree(c, ignore_errors=True)
        t["estado"] = "cancelada"
        return
    except motor.ErrorApp as e:
        t.update(estado="error", error=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        t.update(estado="error", error=f"Ha fallado {que}: {type(e).__name__}: {str(e)[:300]}")
    if nueva:
        shutil.rmtree(c, ignore_errors=True)


@app.post("/api/subir")
def subir():
    nombre = request.args.get("nombre", "canción")
    i = uuid.uuid4().hex[:12]
    c = CANCIONES / i
    c.mkdir()
    ext = re.sub(r"[^.a-z0-9]", "", Path(nombre).suffix.lower())[:6]
    with open(c / f"original{ext}", "wb") as f:
        while b := request.stream.read(1 << 20):
            f.write(b)
    leer_metadatos(c)
    cambiar(c, titulo=leer(c)["meta"]["titulo"][:120] or Path(nombre).stem[:120], fecha=time.time(), lista=False)
    return jsonify(id=i)


def leer_metadatos(c):
    """Toma los metadatos y la portada del archivo original. Solo la primera vez: después mandan los de la persona."""
    original = next(c.glob("original*"), None)
    d, portada = etiquetas.leer(original, motor.ffmpeg()) if original else ({}, None)
    if portada and not (c / "portada").exists():
        poner_portada(c, portada)
    cambiar(c, meta=etiquetas.limpiar(d))


def poner_portada(c, datos):
    t = c / "portada.tmp"
    t.write_bytes(datos)
    t.replace(c / "portada")


@app.post("/api/cancion/<i>/meta")
def meta(i):
    c, m = carpeta(i), etiquetas.limpiar(request.get_json())
    # El título es también el nombre de la canción en la aplicación; sin título, conserva el que tenía
    m["titulo"] = m["titulo"][:120] or leer(c)["titulo"]
    cambiar(c, meta=m, titulo=m["titulo"])
    return jsonify(meta=m, titulo=m["titulo"])


@app.get("/api/cancion/<i>/portada")
def portada(i):
    f = carpeta(i) / "portada"
    if not f.exists():
        abort(404)
    b = f.read_bytes()
    return app.response_class(b, mimetype=etiquetas.tipo_imagen(b) or "application/octet-stream", headers={"Cache-Control": "no-store"})


@app.post("/api/cancion/<i>/portada")
def cambiar_portada(i):
    """Sin datos, la quita."""
    c, b = carpeta(i), request.get_data()
    if not b:
        (c / "portada").unlink(missing_ok=True)
    elif etiquetas.tipo_imagen(b) and len(b) <= etiquetas.MAX_PORTADA:
        poner_portada(c, b)
    else:
        abort(400)
    return jsonify(ok=True)


@app.post("/api/cancion/<i>/letra")
def letra(i):
    c = letras.limpiar(request.get_json())
    cambiar(carpeta(i), letra=c)
    return jsonify(letra=c)


@app.post("/api/cancion/<i>/letra/buscar")
def buscar_letra(i):
    """Pregunta a LRCLIB, solo al pulsar el botón. Envía el título y el artista."""
    m = leer(carpeta(i)).get("meta") or {}
    if not m.get("titulo") or not m.get("artista"):
        return jsonify(faltan=True)
    try:
        return jsonify(letras.buscar(m["titulo"], m["artista"], float(request.get_json()["dura"])) or dict(nada=True))
    except Exception as e:
        print("No se pudo buscar la letra:", repr(e))
        return jsonify(error=True)


@app.post("/api/cancion/<i>/separar")
def separar(i):
    c, e = carpeta(i), request.get_json()
    ins = {k: bool(e.get(k)) for k in ("voz", "coros", "bateria", "percusion", "bajo", "piano")}
    ins["guitarras"] = max(0, min(3, int(e.get("guitarras", 0))))
    ins["otros"] = [str(x)[:40] for x in e.get("otros", [])][:20]
    leer(c)
    return empezar(i, pistas, "la separación", ins)


@app.post("/api/cancion/<i>/letra/analizar")
def analizar(i):
    carpeta(i)
    return empezar(i, escuchar, "el análisis de la letra")


@app.post("/api/trabajo/<i>/cancelar")
def cancelar(i):
    (trabajos.get(i) or abort(404))["cancelar"] = True  # se atiende en el siguiente aviso
    return jsonify(ok=True)


@app.get("/api/trabajo/<i>")
def trabajo(i):
    return jsonify(trabajos.get(i) or abort(404))


@app.get("/api/cancion/<i>")
def cancion(i):
    c = carpeta(i)
    if not isinstance(leer(c).get("meta"), dict):  # separada con la 2.4.0 o anterior
        leer_metadatos(c)
    return jsonify(**leer(c), portada=(c / "portada").exists())


@app.post("/api/cancion/<i>/ajustes")
def ajustes(i):
    cambiar(carpeta(i), ajustes=request.get_json())
    return jsonify(ok=True)


@app.post("/api/cancion/<i>/titulo")
def titulo(i):
    c, nuevo = carpeta(i), " ".join(str(request.get_json().get("titulo", "")).split())[:120]
    if not nuevo:
        abort(400)
    m = leer(c).get("meta")
    cambiar(c, titulo=nuevo, **({"meta": m | {"titulo": nuevo}} if isinstance(m, dict) else {}))
    return jsonify(titulo=nuevo)


@app.post("/api/cancion/<i>/borrar")
def borrar(i):
    if trabajos.get(i, {}).get("estado") == "en marcha":
        abort(409)
    shutil.rmtree(carpeta(i), ignore_errors=True)
    return jsonify(ok=True)


@app.get("/api/cancion/<i>/pista/<n>")
def pista(i, n):
    f = motor.ruta_pista(carpeta(i), n) if n in PISTAS else None
    if not f:
        abort(404)
    return send_file(f, mimetype="audio/" + f.suffix[1:])


def elegir_destino(nombre, tipo):
    if d := os.environ.get("SG_GUARDAR_EN"):  # para pruebas automáticas
        return Path(d) / nombre
    import webview
    r = ventana.create_file_dialog(webview.FileDialog.SAVE, save_filename=nombre,
                                   file_types=(f"{'Letra' if tipo == 'lrc' else 'Audio'} {tipo.upper()} (*.{tipo})",))
    r = r if isinstance(r, (str, type(None))) else (r[0] if r else None)
    if not r:
        return None
    return Path(r) if r.lower().endswith("." + tipo) else Path(f"{r}.{tipo}")


@app.post("/api/guardar")
def guardar():
    tipo = request.args.get("tipo")
    tipo = tipo if tipo in ("mp3", "lrc") else "wav"
    datos = request.get_data()
    nombre = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", request.args.get("nombre", "backing track")).strip(" .")
    c = carpeta(request.args.get("cancion", ""))
    d, f = leer(c), c / "portada"
    m = d.get("meta") or {}
    m = m | {"titulo": m.get("titulo") or d.get("titulo", "")}
    imagen = f.read_bytes() if f.exists() else None
    destino = elegir_destino(f"{nombre}.{tipo}", tipo)
    if destino is None:
        return jsonify(cancelado=True)
    if tipo == "mp3":
        r = subprocess.run([motor.ffmpeg(), "-v", "error", "-i", "-", "-b:a", "320k", "-id3v2_version", "0", "-write_id3v1", "0", "-f", "mp3", "-"],
                           input=datos, capture_output=True, creationflags=motor.OCULTA)
        if r.returncode:
            return jsonify(error="No se pudo crear el MP3."), 500
        datos = etiquetas.id3(m, imagen) + r.stdout
    elif tipo == "wav":
        datos = etiquetas.en_wav(datos, m, imagen)
    try:
        destino.write_bytes(datos)
    except OSError as e:
        return jsonify(error=f"No se pudo guardar: {e.strerror}. Prueba en otra carpeta."), 500
    return jsonify(ruta=str(destino))


class Callado(WSGIRequestHandler):
    def log_request(self, *a, **k):
        pass


def comprobar_webview2():
    """La ventana usa WebView2, incluido en Windows 11 y casi siempre en Windows 10."""
    import ctypes
    import winreg
    c = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for raiz, ruta in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node" + "\\" + c),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + c), (winreg.HKEY_CURRENT_USER, "Software\\" + c)):
        try:
            with winreg.OpenKey(raiz, ruta) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    ctypes.windll.user32.MessageBoxW(0, "Falta WebView2, un componente gratuito de Microsoft.\n\nSe abrirá su página de "
                                     "descarga. Instálalo y vuelve a abrir la aplicación.", "Divisigence", 0x40)
    webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/")
    return False


def ya_abierta():
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW(None, False, "Local\\SeparadorDeGuitarras")  # Windows lo libera al cerrar. Nombre antiguo: evita abrirla a la vez que la 2.0.0
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        return False
    ctypes.windll.user32.MessageBoxW(0, "Divisigence ya está en marcha.", "Divisigence", 0x40)
    return True


def principal():
    global ventana
    if sys.platform == "win32" and ya_abierta():
        return
    motor.preferido = preferencias()["separar"]
    corregir_coros()
    limpiar()
    threading.Thread(target=compactar, daemon=True).start()
    srv = make_server("127.0.0.1", int(os.environ.get("SG_PUERTO") or 0), app, threaded=True, request_handler=Callado)
    url = f"http://127.0.0.1:{srv.server_port}/?clave={CLAVE}"
    if "--navegador" in sys.argv:  # para desarrollar en otros sistemas
        print(url, flush=True)
        return srv.serve_forever()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Divisigence")
        if not comprobar_webview2():
            return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import webview
    ventana = webview.create_window("Divisigence", url, width=1200, height=760, min_size=(720, 560), maximized=True,
                                    background_color="#cfe0da")
    webview.start(icon=str(AQUI / "icono.ico"))
    os._exit(0)  # corta también una separación en marcha


if __name__ == "__main__":
    try:
        principal()
    except Exception:
        import traceback
        traceback.print_exc()
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, f"No se ha podido abrir.\n\nEl motivo está en:\n{DATOS / 'registro.txt'}",
                                             "Divisigence", 0x10)
        raise
