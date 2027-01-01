# Divisigence

Aplicación de escritorio para Windows (ventana propia, sin navegador) que separa una canción en instrumentos y prepara un backing track. El usuario habla español: interfaz, comentarios, mensajes y commits en español.

## Estructura

- `app/app.py`: ventana (pywebview con WebView2) y servidor Flask interno en 127.0.0.1, con puerto aleatorio y una clave por sesión. Los trabajos van en un hilo, de uno en uno.
- `app/motor.py`: descarga de modelos, inferencia por trozos y audio. `separar()` calcula solo las pistas que faltan.
- `app/index.html`: toda la interfaz, en un solo archivo y sin dependencias externas.
- `app/roformer/`: modelos tomados de python-audio-separator (MIT), con cambios mínimos. No reescribir.
- `app/whisper/`: Whisper, de openai-whisper (MIT), sin tiktoken, numba ni tqdm. Solo `__init__.py` es nuestro; lo demás, sin reescribir.
- `app/preparar.py`: instala PyTorch y dependencias, y cambia de versión. Lo ejecuta el lanzador cuando falta una de sus marcas.
- `app/ligero.py`: detecta la tarjeta y quita de PyTorch lo que no se usa.
- `instalador/`: lanzador en C, instalador NSIS y `empaquetar.sh`.
- `pruebas/`: comprobaciones que no necesitan modelos.

## Cómo encaja el audio

- Las pistas se guardan en FLAC divididas por `ESCALA` (en `motor.py` y en `index.html`, con el mismo valor), porque pueden pasar de 1. Usar siempre `guardar()`, `leer_pista()` y `ruta_pista()`. Las WAV de versiones anteriores se convierten al arrancar (`compactar()`).
- `aviso()` lanza `Cancelado` si el usuario cancela: cualquier `except Exception` alrededor de un modelo debe dejarla pasar.
- Primero 6 pistas (BS-Roformer SW). `other` se recalcula como el original menos el resto.
- `lead_ia` sale de la pista de guitarra. La rítmica NO se guarda: es guitarra menos solista.
- `rit_der` (tercera guitarra) es la parte de la rítmica situada a la derecha.
- `voz_ia` (voz principal) sale de la pista de voces. Los coros NO se guardan: son voces menos `voz_ia`. Hasta la 2.1.0 ese archivo se llamaba `coros` y salían intercambiados; `corregir_coros()` lo renombra al arrancar.
- En `index.html` cada canal es una suma de pistas con signo (`hacerCanales`, `compGuit`). Regla que hay que mantener: con todo activado, la suma es la canción original.
- Los instrumentos sin marcar van a `otros` o al canal «Resto», que se oculta si apenas suena.
- Velocidad y tonalidad se aplican a la mezcla, no a cada pista: así las restas de pistas siguen siendo exactas. `playbackRate` cambia la velocidad y el nodo `tono` (el código está en `<script id="estirador">`) corrige la altura. La batería va por una entrada aparte y nunca cambia de tono. A velocidad y tono originales el nodo no se usa.
- El nodo retrasa el sonido 8192 muestras (`RET` y `RETRASO`, el mismo valor en los dos sitios). `lanzar()` y `render()` lo compensan.
- Reproducción y exportación comparten `montar()` y `ganancias()`. No duplicar esa lógica.

## Interfaz

- Diseño pedido por el usuario en la 2.6.0 con prototipos: barra lateral que se abre al pasar el ratón, cabecera y pestañas Metadatos, Ecualizador, Letra y Descargas. Mantener la paleta verde pastel.
- Los iconos son dibujos propios: `<symbol id="i-…">` al principio de `index.html`; desde el código, `ico('…')`. Dentro de un `symbol`, los estilos se aplican con `symbol .f`, no con `.i .f`.
- El color de cada instrumento está en `COLOR`: el de la onda y otro más oscuro para el texto.
- El lienzo se repinta con un `ResizeObserver`, porque la barra lateral cambia el ancho. Los cortes de ventana estrecha miden `main` (`@container`), no la ventana.
- Mientras se separa, `ocupar(true)` bloquea la barra lateral. `regresar()` vuelve a la canción abierta, o al inicio si no hay.

## Metadatos

- `app/etiquetas.py` los lee del original con FFmpeg y los escribe a mano (ID3v2.3 en MP3; INFO e ID3 en WAV), para no añadir dependencias. Un campo nuevo se añade en `CAMPOS` y en `DATOS` de `index.html`.
- Se guardan en `meta` dentro de `cancion.json`, y la imagen en `portada` (sin extensión, JPEG o PNG). Se leen del original solo la primera vez.
- Comprobado con el Explorador de Windows: los comentarios necesitan el idioma `XXX`, y los campos INFO, codificación cp1252.
- `meta.titulo` y el nombre de la canción son lo mismo en cuanto se edita. Lo exportado se llama «Título - Backing Track» o «Título - Voz»; la etiqueta del título no lleva ese añadido.
- Los atajos de teclado no deben actuar en campos de texto (`escribe()`).

## Letra

- Se guarda en `letra` dentro de `cancion.json`: líneas `{t, x}`. Sin `t` están pendientes de marcar (LRCLIB a veces solo tiene el texto); con `x` vacío son un silencio.
- `app/letras.py` busca en LRCLIB solo al pulsar el botón y envía únicamente título y artista. Descarta las versiones con más de 10 s de diferencia: los tiempos no servirían.
- No incluir letras reales en el repositorio, las pruebas ni las capturas. No publicar letras en LRCLIB desde la aplicación.
- Los mandos del reproductor son un solo elemento (`#mandos`) que `pestana()` mueve entre Ecualizador y Letra.
- En el LRC de la versión editada, los tiempos se dividen por la velocidad. Se llama igual que el backing track para que los reproductores lo encuentren.
- Crear la letra a partir de la voz: `motor.transcribir()` pasa Whisper large-v3-turbo (1,62 GB) por `vocals`, y `letras.lineas()` divide las frases en versos. Con la voz separada falla el 15 % de las palabras; con la canción entera, el 19 %.
- El servidor no guarda ese borrador: lo devuelve en el trabajo y lo guarda la interfaz con `cambiarLetra()`, para que se pueda deshacer. Avisar siempre del tamaño antes de la primera descarga.
- Whisper usa convoluciones: fuera de `torch.backends.cudnn.flags(enabled=False)` cierra el programa entero, porque `ligero.py` quita cuDNN.
- No poner los reintentos al azar de Whisper cuando duda (`logprob_threshold=None`): con ellos una misma canción fallaba entre el 22 y el 44 % según la suerte.
- Donde no se canta, Whisper se inventa frases como «Thank you». Las quitan `_inventada()` y `_se_oye()`.

## Deshacer y versión nueva

- `guardar()` llama a `anotar()`, que compara las partes, la mezcla, los metadatos y la letra con la copia anterior: todo cambio que acabe en `actualizar()` se puede deshacer sin hacer nada más. «Escuchar», la velocidad y la tonalidad quedan fuera a propósito. Las portadas usadas se guardan en `portadas` y la copia solo lleva su número.
- Las únicas conexiones que no descargan modelos son `/api/novedad` y la búsqueda de letras. La primera solo se hace si la persona marca la casilla (`preferencias.json`); no activarla por defecto. Una copia «en desarrollo» nunca avisa.

## PyTorch: versiones y tamaño

- `torch==2.7.1+cu126` (o cu128) si hay una tarjeta NVIDIA en el registro de Windows; si no, `+cpu`. `edicion.txt` guarda lo que se haya pedido desde la aplicación.
- `ligero.aligerar()` aparta archivos, hace una separación diminuta en otro proceso y los borra solo si sale bien. Lo que quita de NVIDIA (cuDNN y otras) vale mientras los modelos **no usen convoluciones, LSTM ni números al azar en la tarjeta**. Con un modelo nuevo, añadirlo a `prueba()` y volver a comprobarlo.
- Marcas en la carpeta de datos: `instalado-2.txt` (todo instalado) y `ligero-1.txt` (aligerado). Si falta la segunda, solo aligera y no descarga.
- Cambiar de versión: `/api/edicion` escribe `edicion.txt`, pasa `instalado-2.txt` a `cambiando.txt`, abre el lanzador y se cierra. Si la descarga falla, `preparar.py` recupera la marca y deja `mensaje.txt` para enseñarlo.
- `motor.preferido`: con «nvidia», si la tarjeta falla hay error; con «auto», sigue con el procesador.

## Nombre

La aplicación se llama Divisigence; hasta la 2.0.0 era «Separador de guitarras». Conservan el nombre antiguo a propósito, para que quien actualice no pierda canciones ni vuelva a descargar varios GB: la carpeta de datos `SeparadorGuitarras`, la de instalación y la clave de desinstalación `SeparadorDeGuitarras`, el mutex de `app.py` y las variables `SG_*`. No renombrarlos sin migrar los datos.

## Ejecutar y probar

Con la aplicación ya instalada, en PowerShell y con la aplicación cerrada:

    $py = "$env:LOCALAPPDATA\SeparadorGuitarras\env\Scripts\python.exe"
    & $py app\app.py                  # ventana, con el código de esta carpeta
    & $py app\app.py --navegador      # imprime una URL, para depurar
    & $py pruebas\probar_motor.py
    & $py pruebas\probar_datos.py
    & $py pruebas\probar_ligero.py
    node pruebas\probar_sonido.js     # necesita Node.js

Datos en `%LOCALAPPDATA%\SeparadorGuitarras`: `env`, `modelos`, `canciones`, `registro.txt` (aplicación) e `instalacion.txt` (preparación). `SG_DATOS` cambia esa carpeta: úsala en pruebas para no tocar las canciones del usuario.

## Instalador

`bash instalador/empaquetar.sh 2.0.0` solo funciona en Linux (o WSL). GitHub Actions lo genera al subir una etiqueta `v2.0.0`.

Si cambian las dependencias, hay que subir el número de `instalado-2.txt` en `lanzador.c` Y en `preparar.py`. Si no, quien actualice no las recibirá.

El instalador y el desinstalador no siguen mientras la aplicación esté abierta (mutex de `app.py` y ventana `DivisigencePreparar` de `lanzador.c`). Si se cambia uno de esos nombres, cambiarlo también en `instalador.nsi`.

## Cuidado con

- Las pistas se escriben con `motor.guardar()`, que solo les da su nombre cuando están enteras: `separar()` da por buena cualquier pista que exista.
- Cada dirección de un modelo lleva el SHA-256 de su archivo. Si cambia una, hay que cambiar también el hash.
- No subir modelos, canciones ni audio al repositorio. Los modelos no tienen una licencia clara.
- PyTorch 2.7.1: cu128 para RTX 50 y cu126 para el resto. Las versiones nuevas dejan fuera tarjetas antiguas.
- Cargar modelos siempre con `weights_only=True`.

## Sin comprobar todavía (25-12-2026)

- Cómo suenan al oído la velocidad, la tonalidad y los coros: solo se han medido.
- Tarjetas AMD o Intel y equipos sin NVIDIA.
