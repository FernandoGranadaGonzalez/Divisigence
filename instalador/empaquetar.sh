#!/usr/bin/env bash
# Crea el instalador de Windows. Se ejecuta en Linux (Ubuntu/Debian) o en GitHub Actions.
#   sudo apt install nsis gcc-mingw-w64-x86-64 python3-pip
#   instalador/empaquetar.sh 2.0.0
set -euo pipefail
V=${1:?Indica la versión, por ejemplo 2.0.0}; V=${V#v}
[[ $V =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "La versión debe ser como 2.0.0"; exit 1; }
cd "$(dirname "$0")"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
D="$T/paquete"; mkdir -p "$D" ../dist

cp -r ../app "$D/app"
echo "$V" > "$D/app/version.txt"
find "$D" -name __pycache__ -prune -exec rm -rf {} +
cp ../LICENSE "$D/LICENCIA.txt"

python3 -m pip download --quiet --no-deps --only-binary :all: --platform win_amd64 --dest "$T/uv" uv==0.14.0
python3 - "$T/uv" "$D" <<'PY'
import pathlib, sys, zipfile
z = zipfile.ZipFile(next(pathlib.Path(sys.argv[1]).glob("uv-*.whl")))
d = pathlib.Path(sys.argv[2])
(d / "uv.exe").write_bytes(z.read(next(n for n in z.namelist() if n.endswith("/uv.exe"))))
lic = sorted(n for n in z.namelist() if ".dist-info/" in n and "LICENSE" in n)  # MIT y Apache 2.0: hay que incluirlas
assert lic, "el paquete de uv no trae su licencia"
(d / "LICENCIA-uv.txt").write_bytes(b"\n\n".join(z.read(n) for n in lic))
PY

x86_64-w64-mingw32-windres -DVERSION_COMAS="${V//./,},0" lanzador.rc -O coff -o "$T/rc.o"
x86_64-w64-mingw32-gcc -O2 -Wall -Wextra -finput-charset=UTF-8 -municode -mwindows -static lanzador.c "$T/rc.o" \
  -o "$D/Divisigence.exe" -lcomctl32 -lshell32 -lgdi32

makensis -V2 -INPUTCHARSET UTF8 -DVERSION="$V" -DORIGEN="$D" -DSALIDA="$PWD/../dist/Instalar-Divisigence-$V.exe" instalador.nsi
ls -lh ../dist
