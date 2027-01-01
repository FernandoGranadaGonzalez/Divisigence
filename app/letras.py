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
