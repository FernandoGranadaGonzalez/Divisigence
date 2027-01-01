# Divisigence

Aplicación de Windows que separa una canción en instrumentos, distingue la guitarra **solista** de la **rítmica** y te prepara un *backing track* en el que tú eliges qué tocas en cada parte.

Todo se procesa en tu ordenador: sin cuentas, sin suscripciones y sin subir tu música a ningún sitio. Si lo activas, al abrir pregunta a GitHub si hay una versión nueva; de fábrica está apagado. Si pulsas el botón de buscar la letra, envía a LRCLIB el título y el artista de esa canción.

## Qué hace

- Al cargar una canción pregunta qué instrumentos suenan y muestra solo esos.
- Separa voz, coros, batería, bajo, piano y hasta tres guitarras. El resto (sintetizador, cuerdas, vientos…) sale en una sola pista.
- Divide la canción en partes y, en cada una, quita lo que vas a tocar tú.
- Permite practicar más despacio o más rápido (del 50 al 120 %) sin cambiar el tono, y subir o bajar la tonalidad hasta seis semitonos.
- Puede dar una cuenta atrás de cuatro golpes, al tempo de la canción, antes de empezar.
- Permite deshacer y rehacer los cambios en las partes, la mezcla, los metadatos y la letra (Ctrl+Z y Ctrl+Y).
- Lee los metadatos de la canción (título, artista, álbum, portada…), permite editarlos y los conserva al exportar.
- Enseña la letra mientras suena la canción. Se puede buscar en [LRCLIB](https://lrclib.net), importar de un archivo LRC, escribir línea a línea o crear a partir de la voz separada, y descargarla en LRC.
- Guarda el resultado en MP3 o WAV, y también cada pista por separado.
- Conserva las canciones separadas, comprimidas sin pérdida audible, y permite cambiarles el nombre.

## Instalación

Descarga el instalador de la sección **Releases** y ábrelo. La primera vez que uses la aplicación descargará PyTorch (de 0,2 a 3,3 GB, según tu tarjeta) y los modelos.

- Windows 10 u 11 de 64 bits.
- Con tarjeta NVIDIA ocupa unos 3 GB y conviene tener 15 GB libres durante la preparación. Sin ella, unos 0,6 GB. Los modelos ocupan hasta 1,8 GB más, y otros 1,6 GB si usas el que crea la letra.
- Muy recomendable una tarjeta NVIDIA: se detecta sola. Sin ella, una canción puede tardar más de una hora. Las tarjetas AMD e Intel no se aprovechan.
- En Ajustes se puede elegir si separar con la tarjeta o con el procesador.
- El instalador no está firmado, así que Windows puede mostrar un aviso: «Más información» y «Ejecutar de todas formas».

## Límites

- La separación entre solista y rítmica no es perfecta, sobre todo con mucha distorsión. Se puede corregir a mano en cada parte.
- Con tres guitarras, las dos rítmicas solo se distinguen si cada una suena hacia un lado.

- Al cambiar mucho la velocidad o la tonalidad, el sonido pierde naturalidad.
- El tempo se calcula a partir de la batería. A veces sale el doble o la mitad: se puede corregir a mano.
- La letra creada a partir de la voz es un borrador. En nuestras pruebas, con cuatro canciones, falló el 15 % de las palabras (entre el 9 y el 27 % según la canción). Con una tarjeta NVIDIA tarda menos de un minuto; sin ella, entre 5 y 10.

## Letras

Este repositorio y el instalador **no incluyen ninguna letra**. Las letras pertenecen a sus autores: úsalas solo para uso personal.

## Modelos

Este repositorio **no incluye modelos**. La aplicación los descarga de su origen la primera vez que los necesita:

| Uso | Modelo |
|---|---|
| Instrumentos | BS-Roformer SW (6 pistas) |
| Solista y rítmica | Mel-Band Roformer de listra92 |
| Voz y coros | Mel-Band Roformer Karaoke de aufr33 y viperx |
| Letra a partir de la voz | [Whisper](https://huggingface.co/openai/whisper-large-v3-turbo) large-v3-turbo, de OpenAI (MIT) |

El de la letra solo se descarga si se pide, después de avisar de su tamaño. Los demás los publica la comunidad y **no hemos encontrado una licencia clara para ellos**. La licencia de este repositorio no los cubre. Comprueba sus condiciones antes de darles un uso que no sea personal, y respeta los derechos de la música que proceses.

## Desarrollo

```
app/          aplicación (Python, PyTorch y una interfaz HTML)
instalador/   lanzador en C, instalador NSIS y script para generarlo
pruebas/      comprobaciones que no necesitan modelos
```

Para probar la interfaz en cualquier sistema, sin ventana propia:

```
pip install torch==2.7.1 -r app/requisitos.txt
python app/app.py --navegador
```

Para generar el instalador en Ubuntu o Debian:

```
sudo apt install nsis gcc-mingw-w64-x86-64 python3-pip
bash instalador/empaquetar.sh 2.0.0
```

En GitHub se genera solo al publicar una etiqueta: `git tag v2.0.0 && git push --tags`.

## Licencia

MIT. `app/roformer` procede de [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) (MIT, ver `app/roformer/LICENSE`) y `app/whisper`, de [openai-whisper](https://github.com/openai/whisper) (MIT, ver `app/whisper/LICENSE`). El instalador incluye [uv](https://github.com/astral-sh/uv) (MIT o Apache 2.0).
