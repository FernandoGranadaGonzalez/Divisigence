"""Metadatos y portada: se leen del archivo original con FFmpeg y se escriben en los MP3 y WAV exportados."""
import re
import struct
import subprocess

OCULTA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# campo: (nombres con los que lo da FFmpeg, marco ID3v2.3, campo INFO de WAV)
CAMPOS = {
    "titulo": (("title",), "TIT2", "INAM"),
    "artista": (("artist",), "TPE1", "IART"),
    "interpretes": (("performer",), "TXXX", None),  # ID3 no tiene un campo propio: PERFORMER es el nombre más extendido
    "album": (("album",), "TALB", "IPRD"),
    "artista_album": (("album_artist", "albumartist"), "TPE2", None),
    "ano": (("date", "year", "originalyear"), "TYER", "ICRD"),
    "genero": (("genre",), "TCON", "IGNR"),
    "compositor": (("composer",), "TCOM", None),
    "pista": (("track", "tracknumber"), "TRCK", "ITRK"),
    "disco": (("disc", "discnumber"), "TPOS", None),
    "comentario": (("comment",), "COMM", "ICMT"),
}
MAX_PORTADA = 10 << 20


def limpiar(d):
    """Deja solo los campos conocidos, como texto y sin caracteres de control."""
    r = {}
    for c in CAMPOS:
        t = str((d if isinstance(d, dict) else {}).get(c) or "").replace("\r\n", "\n")
        if c != "comentario":
            t = t.replace("\n", " ")
        r[c] = re.sub(r"[\x00-\x09\x0b-\x1f\x7f\ud800-\udfff]", "", t).strip()[:2000 if c == "comentario" else 300]
    return r


def tipo_imagen(b):
    return "image/jpeg" if b[:3] == b"\xff\xd8\xff" else "image/png" if b[:8] == b"\x89PNG\r\n\x1a\n" else None


def leer(ruta, ffmpeg):
    """Devuelve (campos, portada). Nunca falla: sin metadatos, da campos vacíos y None."""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(ruta), "-map", "0:a:0", "-c", "copy", "-f", "ffmetadata", "-"],
                           capture_output=True, creationflags=OCULTA, timeout=60)
        crudo, partes = {}, re.split(r"(?m)^\[(\w+)\]\n", r.stdout.decode("utf-8", "replace").replace("\r\n", "\n"))
        for nombre, texto in zip(["", *partes[1::2]], partes[0::2]):
            if nombre not in ("", "STREAM"):  # en OGG los datos van en el STREAM; los capítulos no interesan
                continue
            for m in re.finditer(r"(?m)^((?:\\[^\n]|[^=\\;\n])+)=((?:\\[\s\S]|[^\\\n])*)$", texto):
                k, v = (re.sub(r"\\([\s\S])", r"\1", x) for x in m.groups())
                crudo.setdefault(k.lower(), v)
        d = limpiar({c: next((crudo[n] for n in nombres if crudo.get(n)), "") for c, (nombres, _, _) in CAMPOS.items()})
        if m := re.match(r"\d{4}", d["ano"]):
            d["ano"] = m[0]
        portada = None
        if m := re.search(rb"Stream #0:(\d+).*: Video: .*\(attached pic\)", r.stderr):
            for como in (["-c", "copy"], ["-c:v", "mjpeg", "-q:v", "2"]):  # si no es JPEG ni PNG, se convierte
                p = subprocess.run([ffmpeg, "-v", "error", "-i", str(ruta), "-map", f"0:{int(m[1])}", "-frames:v", "1", *como,
                                    "-f", "image2pipe", "-"], capture_output=True, creationflags=OCULTA, timeout=60).stdout
                if tipo_imagen(p) and len(p) <= MAX_PORTADA:
                    portada = p
                    break
        return d, portada
    except (OSError, subprocess.SubprocessError) as e:
        print("No se pudieron leer los metadatos:", repr(e))
        return limpiar({}), None


def id3(d, portada):
    """Etiqueta ID3v2.3, la que mejor entienden Windows y los reproductores."""
    d, marcos = limpiar(d), b""

    def marco(nombre, datos):
        return nombre.encode() + struct.pack(">IH", len(datos), 0) + datos

    def texto(*t):
        """Con varios textos, van separados por un carácter nulo."""
        if all(x.isascii() for x in t):
            return b"\0", b"\0".join(x.encode() for x in t)
        return b"\1", b"\0\0".join(x.encode("utf-16") for x in t)
    for c, (_, nombre, _) in CAMPOS.items():
        v = d[c]
        if not v:
            continue
        if nombre == "TYER":
            if not (m := re.search(r"\d{4}", v)):
                continue
            v = m[0]
        if nombre == "TXXX":
            cod, t = texto("PERFORMER", v)
        elif nombre == "COMM":
            cod, t = texto("", v)
            t = b"XXX" + t  # idioma sin indicar: con «spa» o «eng», Windows no lo enseña
        else:
            cod, t = texto(v)
        marcos += marco(nombre, cod + t)
    if portada and (tipo := tipo_imagen(portada)):
        marcos += marco("APIC", b"\0" + tipo.encode() + b"\0\3\0" + portada)
    if not marcos:
        return b""
    n = len(marcos)
    return b"ID3\3\0\0" + bytes(n >> k & 127 for k in (21, 14, 7, 0)) + marcos


def en_wav(wav, d, portada):
    """Añade los datos detrás del sonido, que no cambia: INFO e ID3 (con la portada).

    El Explorador de Windows lee INFO con su codificación antigua; lo que no quepa en ella sigue bien en ID3."""
    d = limpiar(d)

    def trozo(nombre, datos):
        return nombre + struct.pack("<I", len(datos)) + datos + b"\0" * (len(datos) & 1)
    info = b"".join(trozo(i.encode(), d[c].encode("cp1252", "replace") + b"\0") for c, (_, _, i) in CAMPOS.items() if i and d[c])
    extra = (trozo(b"LIST", b"INFO" + info) if info else b"") + (trozo(b"id3 ", e) if (e := id3(d, portada)) else b"")
    wav = wav + b"\0" * (len(wav) & 1)
    return wav[:4] + struct.pack("<I", len(wav) + len(extra) - 8) + wav[8:] + extra
