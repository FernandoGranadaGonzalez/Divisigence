"""Letras: las busca en LRCLIB, solo cuando la persona lo pide, y da forma a las que se guardan."""
import json
import re
import unicodedata
import urllib.parse
import urllib.request

BUSCADOR = "https://lrclib.net/api/search"
MARGEN = 10  # segundos de diferencia a partir de los cuales ya es otra versión de la canción


def limpiar(lista):
    """Líneas [{t: segundos o None si falta marcarla, x: texto}], en orden. Un texto vacío es un silencio."""
    o = []
    for v in lista[:3000] if isinstance(lista, list) else []:
        if isinstance(v, dict):
            t = v.get("t")
            bien = isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t < 36000
            o.append(dict(t=round(t, 2) if bien else None, x=" ".join(str(v.get("x") or "").split())[:300]))
    return sorted(o, key=lambda v: (v["t"] is None, v["t"] or 0))


def igualar(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower() or t.lower()
    return " ".join(re.sub(r"[\W_]+", " ", t).split())


def corto(titulo):
    """Sin añadidos como «(Remastered 2009)», «[Live]» o «- Single Version»."""
    return re.split(r"\s+-\s+|\s*[(\[]", titulo)[0].strip() or titulo


def buscar(titulo, artista, dura):
    """La letra más parecida, o None. Solo envía el título y el artista."""
    for t in dict.fromkeys((titulo, corto(titulo))):
        q = urllib.parse.urlencode(dict(track_name=t, artist_name=artista))
        p = urllib.request.Request(f"{BUSCADOR}?{q}", headers={"User-Agent": "Divisigence"})
        with urllib.request.urlopen(p, timeout=15) as r:
            todas = json.loads(r.read(20 << 20))
        buenas = [c for c in todas if igualar(corto(c.get("trackName") or "")) == igualar(corto(t))
                  and abs((c.get("duration") or 0) - dura) <= MARGEN
                  and (c.get("syncedLyrics") or c.get("plainLyrics") or c.get("instrumental"))]
        if buenas:
            # primero las que traen tiempos y, entre ellas, la de duración más parecida
            m = min(buenas, key=lambda c: (not c.get("syncedLyrics"), not c.get("plainLyrics"), abs(c["duration"] - dura)))
            return dict(lrc=m.get("syncedLyrics") or "", texto=m.get("plainLyrics") or "", instrumental=bool(m.get("instrumental")),
                        diferencia=round(abs(m["duration"] - dura), 1))
    return None


LARGO = 42  # letras a partir de las cuales una línea se parte, si hay por dónde


def _partir(p):
    """Divide una frase [(palabra, inicio, fin), ...] donde más claro parece el cambio de verso."""
    largo = lambda q: len("".join(w for w, _, _ in q).strip())
    mejor, punto = 0, None
    for i in range(1, len(p)):
        antes, pausa = p[i - 1][0].rstrip(), p[i][1] - p[i - 1][2]
        menor = min(largo(p[:i]), largo(p[i:]))
        frase, coma = antes[-1:] in ".!?…。！？", antes[-1:] in ",;:、，"
        mayus = p[i][0].strip()[:1].isupper() and p[i][0].split("'")[0].strip() != "I"
        obliga = pausa > 1.5 or frase and menor > 8
        if not obliga and (largo(p) <= LARGO or menor < 10):
            continue
        v = min(pausa, 2) * 2 + frase * 2 + coma + mayus * .8 + menor / largo(p) + .1
        if (obliga or pausa > .25 or coma or mayus or largo(p) > 2 * LARGO) and v > mejor:
            mejor, punto = v, i
    return _partir(p[:punto]) + _partir(p[punto:]) if punto else [p]


def lineas(frases):
    """De las frases que entiende Whisper a las líneas de la letra, con un silencio donde se deja de cantar un buen rato."""
    o, fin = [], None
    for p in [q for f in frases for q in _partir(f)]:
        x = "".join(w for w, _, _ in p).strip()
        if not re.search(r"\w", x):
            continue
        if fin is not None and p[0][1] - fin > 8:
            o.append(dict(t=fin + 1, x=""))
        o.append(dict(t=p[0][1], x=x[:1].upper() + x[1:].rstrip(" ,;")))
        fin = p[-1][2]
    return limpiar(o)
