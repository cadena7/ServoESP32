# ServoESP32

Control de un eje con motor DC, encoder incremental en cuadratura y etapa de potencia externa, para **ESP32 clásico / WROOM y MicroPython 1.26.0**. No es una salida de pulsos para un servomotor RC de 50 Hz.

El [firmware](micropython/) se ejecuta en el ESP32. El original se conserva localmente en `OG/` y queda fuera de GitHub por contener credenciales.

Reporte publicado: [CI-2026-03: ServoESP32](https://ceptiaunam.blogspot.com/2026/10/ci-2026-03-servoesp32-control-de.html).

El [maestro Flask](flask/README.md) se ejecuta en la computadora o Raspberry Pi y permite entonar hasta cuatro ejes por RS485.

## Autotuning PID

Flask propone ganancias y compara la respuesta del eje en ambos sentidos. El ESP32 ejecuta cada movimiento y mide posición, referencia y PWM en el ciclo de control de 10 ms. Se ajusta primero el PID con CGAIN en cero. Después se puede optimizar la ganancia variable y comparar el resultado contra el PID puro.

**Para probar sin abrir el puerto serie**, detén primero el servicio habitual y ejecuta desde la raíz en macOS o Linux.

```sh
cd flask
./install.sh
SERVO_SIM_ONLY=1 .venv/bin/python app.py
```

Abre [el panel local](http://127.0.0.1:5050) y despliega **Autotuning PID** en un eje. El arranque habitual con `./run.sh` sí puede escribir parámetros en los controladores conectados.

**El autotuning viene habilitado y el modo físico es experimental.** El arranque deja el lazo abierto. Con los roles de entrada de fábrica (0, 0, 0), la interfaz informa que faltan los dos límites y bloquea los ensayos físicos. Cada tramo termina sin par. Requiere un PID estable, ambos fines de carrera y supervisión. Consulta la [guía de autotuning](auxiliares/docs/AUTOTUNING.md) antes de habilitarlo. Una mejora validada en banco queda en RAM con el lazo abierto. Descargar el JSON y guardar los ajustes para el próximo arranque de Flask son acciones independientes.

### Diagramas y ecuaciones

- [Arquitectura de Flask y el ESP32](auxiliares/docs/AUTOTUNING.md#arquitectura-del-sistema) · [Cómo se califica cada recorrido](auxiliares/docs/AUTOTUNING.md#cómo-se-calcula-el-costo)
- [Diagrama y ecuaciones del PID](auxiliares/docs/ENTONACION_PID.md#qué-calcula-el-pid-en-cada-muestra) · [Cuándo entra la integral](auxiliares/docs/ENTONACION_PID.md#figura-3-cuándo-entra-la-integral) · [Ejemplo de ocho muestras](auxiliares/docs/ENTONACION_PID.md#ejemplo-reproducible-con-ocho-muestras)

## Documentación

[Historial técnico de cambios desde el firmware original](CHANGELOG.md)

| Tema | Documentos |
| --- | --- |
| Maestro Flask | [Instalación y uso](flask/README.md) · [Puertos serie](flask/PUERTOS.md) · [Configuración del maestro](flask/settings.py) · [Ajustes por eje](flask/ajustes_ejes.py) |
| Autotuning PID | [Simulador, validación y modo físico experimental](auxiliares/docs/AUTOTUNING.md) · [Vista previa](flask/preview/index.html) |
| Entonación del eje | [Entonación PID y ensayo de escalón](auxiliares/docs/ENTONACION_PID.md) · [Parámetros de arranque en config.py](auxiliares/docs/CONFIGURACION.md) |
| Instalación | [Placa, cableado y carga del firmware](auxiliares/docs/INSTALACION.md) |
| Búsqueda de inicio | [Secuencia del maestro, offset y tolerancia](auxiliares/docs/SECUENCIA_DE_INICIO.md) · [Sensor de inicio y fines de carrera](auxiliares/docs/INICIO_Y_LIMITES.md) |
| Control y comunicación | [Límites de recorrido y retirada del eje](auxiliares/docs/LIMITES.md) · [Comandos Modbus, JSON y HTTP](auxiliares/docs/PROTOCOLO.md) |
| Validación | [Pruebas en computadora y en el banco](auxiliares/docs/PRUEBAS.md) · [Revisión y compatibilidad](auxiliares/docs/REVISION.md) · [Manifiesto SHA-256 del firmware original](auxiliares/docs/og-sha256.json) |
| Mantenimiento | [Mejoras propuestas](auxiliares/docs/PROPUESTAS.md) · [Dependencias y licencias](auxiliares/docs/TERCEROS.md) |

## Archivos que se suben al ESP32

**Copia el contenido de [micropython/](micropython/) a la raíz del ESP32.** Conserva la estructura de [lib/](micropython/lib/). En la placa debe quedar `/main.py`, sin una carpeta intermedia.

| Elemento local (rutas del firmware relativas a `micropython/`) | Destino en el ESP32 | ¿Subir? |
| --- | --- | --- |
| `boot.py`, `main.py` | Raíz de la placa | Sí |
| `config.py`, `control.py`, `hardware.py`, `commands.py`, `limits.py` | Raíz de la placa | Sí |
| `modbus_app.py`, `serial_json.py`, `web_app.py` | Raíz de la placa | Sí |
| [autotune_guard.py](micropython/autotune_guard.py) | Raíz de la placa | Sí |
| `lib/` | `/lib/`, incluidas sus subcarpetas | Sí |
| `secrets.py`, si lo creas para Wi-Fi | Raíz de la placa | Solo si usas Wi-Fi |
| [flask/](flask/) | No se carga | No |
| `auxiliares/` | No se carga | No |
| `OG/` | No se carga | No |
| `README.md`, `.gitignore` | No se cargan | No |

Desde la raíz del proyecto puedes cargarlo con:

```sh
python auxiliares/tools/deploy.py --port COM5
```

Sustituye `COM5` por tu puerto. La herramienta selecciona los archivos necesarios y copia `boot.py` y `main.py` al final. Para comprobar la selección sin conectar la placa, agrega `--dry-run`. Consulta [instalación](auxiliares/docs/INSTALACION.md) para preparar MicroPython o cargar desde Thonny, y [auxiliares/README.md](auxiliares/README.md) para las herramientas de computadora.

## Funciones

- PID discreto con saturación de error, integral y salida; zona muerta y parada por error de seguimiento.
- Trayectoria trapezoidal de posición, seguimiento por velocidad y ganancia variable cerca de la referencia.
- Encoder hardware PCNT, tres entradas digitales de uso general (ENT1–ENT3), tres salidas digitales (SAL1–SAL3) y captura de 1000 pares posición/error.
- Detección del cambio de estado de la entrada de inicio y almacenamiento de la posición encontrada.
- Límites de recorrido configurables en ENT1–ENT3: paro de PWM sin abrir el lazo, retirada en sentido contrario y estado Modbus/JSON.
- Modbus RTU con mapa y números de comando originales; JSON por serie y API HTTP opcional.

La búsqueda de inicio **detecta una transición**: no mueve el motor por sí misma ni pone automáticamente el encoder a cero. ENT1–ENT3 pueden usarse como límites negativos o positivos; por defecto permanecen como entradas generales hasta configurar su función y polaridad en `config.py`. Consulta [límites de recorrido](auxiliares/docs/LIMITES.md). El paro de emergencia físico sigue pendiente.

## Comenzar

1. Lee [instalación y puesta en marcha](auxiliares/docs/INSTALACION.md).
2. Revisa el cableado y edita [`config.py`](micropython/config.py). Por defecto: revisión B, Modbus ID 23, UART1 a 9600 8N1, JSON serie habilitado, Wi-Fi deshabilitado, PWM de 10 kHz y control cada 10 ms.
3. Carga MicroPython 1.26.0 y los archivos indicados en la guía.
4. Arranca con motor desconectado de la etapa de potencia y verifica entradas, encoder y PWM. El arranque deja el lazo abierto y PWM en cero.
5. Ajusta los parámetros al mecanismo antes de cerrar el lazo.

## Probar el eje desde Thonny por USB

Conecta el ESP32 y abre la consola (Shell) de Thonny. Cuando aparezca `ServoESP32 / MicroPython … / Modbus ID …`, deja correr el programa. Pega **una línea** y pulsa **Enter**. Si ves el indicador de Python `>>>`, pulsa **Ctrl+D** para reiniciar y espera el mensaje de arranque antes de enviar JSON.

### Consultar sin mover el motor

```json
{"CMD":"EDOJ"}
```

Puedes repetir la consulta. En la respuesta, `X` es la posición medida por el encoder, `XT` es la referencia de la trayectoria y `XD` es el destino solicitado. Con el eje en reposo y el lazo abierto es normal ver `HAB=0` y `U=0`. El campo `ID` identifica la placa física. La dirección Modbus aparece en el mensaje de arranque. Esta consulta comprueba el enlace USB.

| Ejemplo para pegar en Thonny | Qué devuelve |
| --- | --- |
| `{"CMD":"EDOJ"}` | Estado actual del eje, incluida la posición del encoder (`X`), la referencia (`XT`), la habilitación del lazo (`HAB`) y el mando al motor (`U`). |
| `{"CMD":"PARAMETROS"}` | Ajustes vigentes, incluidos PID, velocidad, aceleración y límites de destino. |
| `{"CMD":"DAMEDATOS"}` | El búfer de captura bajo la clave `DATOS`, con 1000 pares consecutivos de posición y error. La respuesta es larga. |

### Comandos que cambian el estado del eje

Cada fila es un ejemplo independiente. **Para mover a una posición**, comprueba el recorrido disponible, envía `CIERRA` y después `MUEVE`. Las órdenes aceptadas normalmente responden `{"status":true}`. Comprueba la llegada consultando `X` con `EDOJ`.

| Ejemplo para pegar en Thonny | Efecto |
| --- | --- |
| `{"CMD":"CIERRA"}` | Cierra el lazo de posición y alinea la referencia con la posición medida. |
| `{"CMD":"MUEVE","PAR":1000}` | Fija el destino absoluto en 1000 cuentas desde el cero del encoder. |
| `{"CMD":"ABRE"}` | Abre el lazo y pone el PWM en cero. |
| `{"CMD":"DAX","PAR":0}` | Abre el lazo y aplica mando manual. Cero corta el PWM. Un valor distinto de cero puede mover el motor directamente. |
| `{"CMD":"CAMBIA","VEL":4.5}` | Cambia la velocidad de trayectoria en cuentas por muestra. Admite también otros parámetros como `ACEL`, `KP` y `VELSEG`. Los ajustes remotos duran hasta el reinicio. |
| `{"CMD":"DESTINOS","MINPOS":-1000,"MAXPOS":1000}` | Limita los destinos absolutos que acepta `MUEVE`. Ajusta ambos extremos al recorrido de tu eje. |
| `{"CMD":"HABSEG"}` | Habilita el seguimiento a la velocidad configurada en `VELSEG`. |
| `{"CMD":"DESHABSEG"}` | Deshabilita el seguimiento por velocidad. |
| `{"CMD":"BUSCAINICIO","ENTRADA":1}` | Arma la captura en ENT1. No inicia movimiento. Consulta `EDOJ`: cuando `BI=2`, la cuenta capturada está en `POSINI`. |
| `{"CMD":"BUSCAINICIO_PARO","ENTRADA":1}` | Arma la captura con paro local. Al detectar la marca, guarda la cuenta, abre el lazo y corta el PWM. |
| `{"CMD":"CANCELA"}` | Cancela la búsqueda de inicio. En la modalidad con paro también abre el lazo y libera el bloqueo de captura. |
| `{"CMD":"RCD"}` | Vuelve al principio del búfer de captura. Con el período predeterminado de 10 ms, espera unos 10 s antes de pedir un búfer nuevo completo con `DAMEDATOS`. |
| `{"CMD":"SALIDAS","FLAGS":2,"BITS":1}` | Enciende SAL1. `FLAGS` elige la acción (2 = encender, 1 = apagar). `BITS` elige la salida (1 = SAL1, 2 = SAL2, 4 = SAL3). |
| `{"CMD":"SALIDAS","FLAGS":1,"BITS":1}` | Apaga SAL1. Se conserva `BITS` en 1 porque la salida elegida sigue siendo SAL1. |
| `{"CMD":"RESTABLECE"}` | Abre el lazo y **pone a cero el encoder y las referencias**. Cambia el origen de los movimientos absolutos. |
| `{"CMD":"MRST"}` | Abre el lazo y reinicia el ESP32. Espera el mensaje de arranque antes de la siguiente consulta. |

Consulta el [protocolo completo](auxiliares/docs/PROTOCOLO.md) para ver los parámetros, las máscaras y sus equivalencias Modbus.

## Organización

Los módulos del ESP32 se encuentran en [micropython/](micropython/). Las rutas de Flask y de los auxiliares parten de la raíz del proyecto.

| Archivo | Responsabilidad |
| --- | --- |
| `boot.py`, `main.py` | Estado inicial, arranque y ciclo de comunicaciones |
| `config.py` | GPIO, comunicaciones y valores de control |
| `control.py` | PID, trayectoria, ganancia variable, captura y eje |
| `hardware.py` | Encoder, PWM, temporizador y GPIO |
| `limits.py` | Interpretación de límites por entrada, polaridad y sentido bloqueado |
| `commands.py` | Validación y despacho compartido de comandos |
| [modbus_app.py](micropython/modbus_app.py) | Mapa Modbus habitual y extensión de autotuning v2 |
| [autotune_guard.py](micropython/autotune_guard.py) | Supervisión, captura y restauración de cada tramo |
| [flask/](flask/README.md) | Panel, maestro Modbus y configuración del banco |
| [flask/autotune/](flask/autotune/) | Simulación, optimización, validación y exportación |
| `serial_json.py`, `web_app.py` | Interfaces JSON y HTTP |
| `lib/` | Dependencias locales necesarias para las interfaces disponibles |
| `auxiliares/tests/`, `auxiliares/tools/` | Pruebas en computadora y herramienta de carga |
| `auxiliares/docs/` | Guías, revisión y manifiesto de integridad del original |
| `OG/` | Original conservado; no se ejecuta ni se carga |

## Pruebas

Desde la raíz, con Python 3 en la computadora:

```sh
python3 -B -m unittest discover -s auxiliares/tests -v
# Con las dependencias del panel ya instaladas
(cd flask && .venv/bin/python -B -m unittest discover -s tests -v)
```

Se prueban la lógica y las tramas con periféricos simulados. Esto no certifica la respuesta física ni el período efectivo del control en un ESP32. Consulta las [pruebas y verificaciones pendientes](auxiliares/docs/PRUEBAS.md). En una copia pública sin `OG/` se omite la prueba de integridad del original.

## Uso de las comunicaciones

**El controlador arranca sin Wi-Fi.** Con `WEB_ENABLED=False` no se intenta conectar. Si habilitas la web, el control y las comunicaciones locales se inician primero; Wi-Fi y HTTP se preparan en segundo plano. Sin credenciales, sin red o ante un fallo de conexión/servidor, se informa en consola y el control continúa. Esto no cambia `AUTO_CLOSE_LOOP=False`: el arranque predeterminado mantiene el lazo abierto hasta recibir `CIERRA`.

La API HTTP no tiene autenticación ni TLS; habilitarla únicamente en una red local de confianza. No publicar sus puertos en Internet. El control mediante temporizador Python no ofrece garantías de tiempo real: comunicaciones, serialización y recolección de basura pueden introducir retardos. Confirmar su comportamiento en el mecanismo real.

## Autoría y distribución

Proyecto original proporcionado por Edgar Omar Cadena Zepeda. No se asigna una licencia nueva al código original; las dependencias conservan sus avisos. Antes de distribuir el repositorio, revisar [TERCEROS.md](auxiliares/docs/TERCEROS.md). **No publiques la carpeta local `OG/` ni `secrets.py`**. Contienen o pueden contener credenciales. Comprueba las exclusiones de Git antes de sincronizar. Al subir archivos manualmente o crear un ZIP de la carpeta, exclúyelos de forma explícita.

## Configurar inicio y fines de carrera

Consulta la [guía paso a paso con ejemplos completos](auxiliares/docs/INICIO_Y_LIMITES.md). Las opciones ya están implementadas en `config.py`; por defecto no hay fines de carrera habilitados.

Ejemplo: **ENT1 límite negativo, ENT2 positivo y ENT3 sensor de inicio**, suponiendo que los límites leen nivel bajo al accionarse:

```python
HOME_INPUT_INDEX = 3             # Número físico: ENT3
LIMIT_INPUT_ROLES = (-1, 1, 0)   # Orden: ENT1, ENT2, ENT3
LIMIT_ACTIVE_LEVELS = (0, 0, 1)  # Medir polaridad real antes de usar el ejemplo
```

Copiar `config.py` al ESP32 y reiniciar. Para armar inicio en la predeterminada, enviar `{"CMD":"BUSCAINICIO"}`. Para elegir otra solo para esa búsqueda, enviar `{"CMD":"BUSCAINICIO","ENTRADA":2}` (ENT2). **Configuración y comandos usan la misma numeración: 1=ENT1, 2=ENT2, 3=ENT3, 4=Z del encoder. El valor predeterminado del proyecto es HOME_INPUT_INDEX=1 (ENT1/GPIO33).** Modbus: escribir `[31,2,0]` en offsets 10–12; `[31,0,0]` usa la predeterminada.

BUSCAINICIO solo registra la posición ante la siguiente transición: no mueve, no para por sí mismo ni pone a cero el encoder. Puede compartir una entrada con un límite sin desactivar su protección. El límite cancela el destino y deja PWM=0, conservando el lazo si ya estaba cerrado; una nueva orden hacia el sentido permitido permite retirarse sin ABRE/CIERRA. Ver estado en offset Modbus 32 (`LIMITS`), BI/POSINI en 24–27 y entrada elegida en 36.

El índice Z de GPIO18 también puede elegirse como **opción 4 de BUSCAINICIO**. Se habilita con `ENCODER_INDEX_ENABLED=True`, captura posición en el flanco configurado y se consulta en registros 33–35; no reinicia el encoder. Consultar [configuración](auxiliares/docs/CONFIGURACION.md) y [protocolo](auxiliares/docs/PROTOCOLO.md).


Para usar el índice de una regla lineal/encoder como inicio, habilita en `config.py`:

```python
ENCODER_INDEX_ENABLED = True
ENCODER_INDEX_ACTIVE_LEVEL = 1  # 1=flanco ascendente, 0=descendente
# HOME_INPUT_INDEX = 4         # Opcional: Z como inicio predeterminado
```

Después de copiar la configuración y reiniciar, enviar `{"CMD":"BUSCAINICIO","ENTRADA":4}` o escribir `[31,4,0]` en offsets Modbus 10–12. `BI=2` indica que el primer flanco posterior al armado quedó registrado en `POSINI`. El índice no se agrega a las tuplas de límites: ENT1–ENT3 siguen siendo las tres entradas generales. [Ejemplo completo](auxiliares/docs/INICIO_Y_LIMITES.md#inicio-mediante-el-índice-z-de-una-regla-o-encoder-opción-4).

## Búsqueda con paro local para el banco Flask

La orden Modbus 58 usa las mismas palabras de selección que la 31. Su equivalente JSON es `{"CMD":"BUSCAINICIO_PARO","ENTRADA":1}`. El registro 30 anuncia esta función en el bit 7 y el armado o captura protegidos en el bit 6. Al capturar la primera transición, el controlador registra POSINI, indica BI=2, abre el lazo, corta PWM y bloquea la potencia hasta liberar la captura. CANCELA durante la búsqueda protegida también abre el lazo. La función histórica 31 conserva la captura sin paro. ENT1–ENT3 usan el ciclo de control y Z usa interrupción de software.

La consulta de los parámetros activos por Modbus FC04, JSON y HTTP se describe en [PROTOCOLO.md](auxiliares/docs/PROTOCOLO.md#lectura-de-parámetros-vigentes).
