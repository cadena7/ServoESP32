# ServoESP32 maestro

[Proyecto principal](../README.md) · [Firmware](../micropython/) · [Puertos serie](PUERTOS.md) · [Entonación PID](../auxiliares/docs/ENTONACION_PID.md) · [Secuencia de inicio](../auxiliares/docs/SECUENCIA_DE_INICIO.md)

Panel Flask local para probar y entonar entre uno y cuatro controladores en un bus RS485. Ejecutar en la computadora o Raspberry Pi conectada a un adaptador USB–RS485 con dirección automática. Cerrar cualquier otro maestro que use el puerto, incluido el de la demostración Node-RED.

## Autotuning PID

La extensión v2 entona primero el PID con CGAIN en 0, 0. Al validar una mejora física, Flask la deja en RAM con el lazo abierto, verifica la lectura y permite descargar los parámetros en JSON. Después se puede optimizar RANGO y MAGNITUD sin alterar el PID puro. Actualiza juntos el firmware y Flask para este modo.

Cada eje incluye un [asistente de entonación](../auxiliares/docs/AUTOTUNING.md) con simulación, adquisición RTU opcional, cuatro perfiles, validación y exportación. Reinstala las dependencias para incluir NumPy. Desde `flask/`, con el servicio habitual detenido, usa `SERVO_SIM_ONLY=1 .venv/bin/python app.py` para abrir el panel sin acceso al puerto serie. El modo físico experimental requiere firmware compatible y retira el par al terminar cada tramo.

El [paro manual del autotuning](../auxiliares/docs/AUTOTUNING.md#paro-manual-durante-el-autotuning) cancela el ensayo, abre el lazo y recupera los ajustes en RAM previos a la primera etapa. Al estabilizarse la lectura, pone el contador a cero donde se detuvo el mecanismo. Revisa el origen y los límites antes de volver a moverlo.

## Instalación y arranque

En Linux o macOS, con Python 3.10 o superior y soporte para venv, desde la raíz del proyecto:

```sh
cd flask
./install.sh
# Editar SERIAL_PORT y AXES en settings.py
./run.sh
```

Abrir **http://127.0.0.1:5050**. El servicio queda en segundo plano. Para identificar el puerto se puede ejecutar `.venv/bin/python -m serial.tools.list_ports -v`. La cuenta que inicia el servicio necesita acceso al dispositivo. En Raspberry Pi OS suele concederlo el grupo dialout. La instalación descarga Flask y PyModbus con su transporte pySerial. La interfaz y la gráfica funcionan sin internet.

En [settings.py](settings.py) se habilita una fila por columna. Por ejemplo, `AXES = {"X": 22, "Y": 23}`. Ajustar [MODBUS_ADDRESS](../micropython/config.py) en cada ESP32 para que coincida, seleccionar la misma velocidad (9600 8N1 de fábrica) y reiniciar el servicio después de editar. Cada controlador requiere una dirección única. El panel abre aunque el adaptador esté desconectado y reintenta las lecturas automáticamente.

```sh
./stop.sh       # Terminar el servidor web
./uninstall.sh  # Detenerlo y retirar .venv
```

El registro del servidor está en server.log. **stop.sh abre los lazos de todos los ejes configurados**, incluso si el servidor ya terminó. Durante el cierre bloquea nuevos mandos, envía ABRE a cada dirección y después comprueba el bit de lazo en HAB y U=0. Imprime un resultado por eje y retorna un código distinto de cero ante cualquier fallo. Un eje sin comunicación queda sin verificar. Cerrar la pestaña deja los ensayos ejecutándose en Flask. Al terminar un ensayo, pulsar **Finalizar ensayo** para restaurar VEL y después **Abrir lazo** si se desea quitar el mando.

## Prueba de un eje

1. Verificar que ENT1–ENT3 cambian al accionar las entradas. El foquito muestra el nivel eléctrico del GPIO. Un límite activo bajo puede aparecer accionado con ENT en 0. La indicación de límites aplica la polaridad que configuraste en el ESP32.
2. Accionar SAL1–SAL3 individualmente. El panel lee en el registro 37 los niveles que escribió el firmware, incluso si la orden llegó por otro protocolo. La realimentación de un relevador o de su carga requeriría una entrada física. Con la versión anterior que publica hasta el registro 36, las salidas aparecen con «—» y siguen admitiendo órdenes.
3. Cerrar el lazo, escribir un destino absoluto en cuentas y pulsar **Mover**. La gráfica conserva 60 segundos por eje con X medida y XT generada por la trayectoria. XT puede diferir del destino durante la rampa. Las muestras son lecturas RTU del navegador, más lentas que el ciclo interno del PID.
4. En **Entonación** enviar un parámetro por vez y repetir el movimiento. VEL y ACEL usan cuentas por muestra y por muestra² (10 ms de fábrica). «Vigente en ESP32» se consulta en cada refresco por FC04, incluso antes de enviar el primer ajuste. «Último enviado» conserva el valor escrito por este maestro. Con firmware anterior, la columna vigente queda sin lectura. MINPOS y MAXPOS se leen del ESP32 mediante FC03. El panel identifica los límites locales al conectar firmware anterior. Para conservar un ajuste tras reiniciar, trasladarlo a config.py del firmware.
5. En **Búsqueda de inicio** elegir la fuente y armar la captura antes de ordenar movimiento. ENT1–ENT3 capturan una transición; el índice Z requiere habilitación en el firmware. El panel publica POSINI cuando BI llega a 2. Cancelar finaliza la espera. Restablecer abre el lazo y pone a cero el encoder.

Las escrituras usan FC16 con tres registros desde el offset 10. Las lecturas usan FC03 desde 20, con palabras altas primero. El acceso al bus está serializado para todos los ejes. Al arrancar se envían los ajustes definidos en ajustes_ejes.py. Una escritura con respuesta incierta no se reintenta automáticamente.


## Vista previa

Abrir [preview/index.html](preview/index.html) con doble clic. Usa la plantilla del panel con dos ejes simulados y funciona desde file://. Los controles y la gráfica ilustran el panel con datos sintéticos.

## Correspondencia con Noche de las Estrellas

Se contrastaron flow_produccion.json, la forma EjeDatos y los modos de demo/app0.py con la tabla de funciones de prmodbus/drvejemodbus.py.

| Ajuste en la demostración | En el banco Flask |
| --- | --- |
| KP, KI, KD, IL, VEL, ACEL | Una fila por parámetro y eje, con el último valor enviado por el maestro. |
| ERRORMAX | Función 54, ERRORPARAR en este firmware. Es el umbral de paro por error de seguimiento. |
| MAXPOS, MINPOS | Destinos absolutos permitidos en RAM del ESP32. Se aplican a MUEVE desde cualquier interfaz. El mando PWM y el seguimiento continuo quedan fuera de esta protección. |
| UMAX, VELSEG, ZONAMUERTA, CGAN_RANGO | UMAX, VELSEG, ZONA, RANGO y MAGNITUD de ganancia. |
| Modo normal, paletas de desplazamiento | Destino absoluto y desplazamiento relativo a X medida o al último destino escrito por el maestro. |
| ESCALON, ALEATORIO, SENO | Ensayos independientes por eje, centrados en cero. Amplitud en cuentas. El intervalo define la permanencia del escalón y del valor aleatorio. En seno se configuran Hz y factor de velocidad. |
| Tiempo de escalón, amplitud X/Y, factor seno | Editables por eje. Aplicar cambios durante el ensayo desde su columna. |
| Switch de inicio, lectura y borrado de salidas | Selector de inicio, ENT1–3, índice Z, SAL1–3 y comandos por eje. |

El seno requiere haber enviado VEL y ACEL desde este maestro. Se comprueban las exigencias de velocidad y aceleración según SERVO_PERIOD_MS y se aplica el factor a la velocidad calculada. Finalizar el ensayo restaura la VEL enviada antes de iniciarlo. El servidor genera las referencias aunque se cierre la pestaña. El sondeo y las escrituras comparten el puerto serie. La carga y velocidad del bus limitan el muestreo efectivo. El modo normal conserva el último destino. Las constantes de recorrido y offset de la rutina de búsqueda específica del montaje público no se cargan en los ejes del banco. El selector por eje aplica a la captura manual y a las búsquedas automáticas. Automático usa 31 en OG (ENT1) y 58 en firmware con paro local. Legacy permite usar 31 también en el firmware nuevo.

Para la Pi de producción, el comando original usa /dev/ttyS0 a 9600, X=22 e Y=23. Los candidatos para Pi, Mac y adaptadores USB están comentados en settings.py. El puerto debe corresponder al transceptor del bus Modbus. El USB de programación de la placa puede corresponder a la consola JSON.

## Ajustes de arranque por eje

Los valores base se leen de [ajustes_ejes.py](ajustes_ejes.py). Si usaste **Guardar al arranque**, los campos del archivo local `autotune_local/<eje>-<dirección>.json` tienen prioridad para ese eje y dirección. Estos archivos no se incluyen en Git. Antes de cambiar de motor revisa ambas fuentes. La descarga **Parámetros PID · JSON** es una copia para el operador y no cambia el arranque.

Editar `ajustes_ejes.py`. En el diccionario de cada eje escribir únicamente los valores que se desean cargar. Por ejemplo, en X se puede definir `"KP": 0.25, "KI": 0, "VELSEG": -0.5` y dejar el resto en `None`. Para ejes con nombres personalizados, usar exactamente los nombres de settings.AXES.

En OG el panel aplica MINPOS y MAXPOS localmente. En el firmware nuevo se envían juntos y se verifican por lectura. En el arranque del maestro un extremo sin valor en ajustes_ejes.py ni en POSITION_LIMITS conserva el que informa la placa. Si ambos están sin configurar, solo se consultan. UMIN siempre es −UMAX. Cada fila MINPOS/MAXPOS permite cambiar ese extremo conservando el otro leído del ESP32. El botón de exportación descarga un JSON del eje con la entonación vigente y, por separado, el formulario de búsqueda y la última búsqueda automática iniciada durante la sesión del servicio. Los campos vacíos se exportan como null. Fuente 0 indica la predeterminada del firmware. El panel distingue lo enviado de los valores leídos en cada refresco.

Al iniciar un proceso nuevo con ./run.sh, el maestro valida todos los valores de los ejes habilitados antes de la primera escritura. Se omiten los ejes deshabilitados y las claves ausentes o con None. Cero es un valor explícito. El maestro envía únicamente parámetros de entonación. Cada escritura RTU confirmada aparece en «Enviado». Ante un fallo de comunicación corta la carga de ese eje, informa del parámetro en la terminal y continúa con los demás. Los cambios anteriores al fallo pueden haber llegado al micro. Los refrescos del navegador y un segundo run.sh con el servicio activo no repiten la carga.

En **Mando manual y seguimiento**, introducir la velocidad con signo en cuentas por muestra y pulsar **Activar seguimiento**. Primero se escribe VELSEG y tras la confirmación RTU se solicita el seguimiento. Con 10 ms por muestra, −0.5 equivale a −50 cuentas/s. **Quitar seguimiento** funciona sin rellenar el campo. Configurar VELSEG al arranque solo escribe la velocidad.

## Ensayos y búsqueda protegida

El inicio conjunto usa los parámetros de cada columna seleccionada y un reloj común para los senos. Las escrituras RTU se transmiten en serie. La fase se expresa en grados. El factor se aplica solo con el ajuste automático de VEL. La columna distingue la última VEL escrita por el maestro de la base usada para restauración. El CSV del último escalón conserva hasta 7200 muestras por eje en memoria.

El firmware del proyecto incorpora BUSCAINICIO_PARO. Actualizar juntos control.py, hardware.py, commands.py y modbus_app.py y reiniciar el ESP32. El modo Mejorado se habilita cuando el registro 30 anuncia esta capacidad. Al armar, el maestro abre el lazo y verifica PWM cero. La captura manual espera detenida hasta que se ordena un desplazamiento explícito. El maestro cancela la espera manual tras 60 s. La búsqueda automática avanza por pasos con signo, limitados por el recorrido total y MINPOS/MAXPOS. Introducir el paso y recorrido para el montaje antes de iniciarla.

En Legacy el eje captura POSINI y Flask abre el lazo al recibir BI=2. El tiempo hasta el paro depende del sondeo y la comunicación. En Mejorado, al detectar la transición, el micro corta el PWM, abre el lazo y bloquea nuevos mandos de potencia. ENT1–ENT3 se muestrean en el ciclo de control y Z usa el flanco configurado del encoder. Flask vuelve a ordenar ABRE y comprueba HAB, U y dos lecturas consecutivas de posición iguales. La captura manual conserva POSINI hasta cancelar. En automático, el maestro aplica el offset respecto de POSINI y pone el encoder a cero después de verificar la posición detenida dentro de tolerancia. Después de verificar el cero, cierra el lazo, manda destino 0 y comprueba HAB, XT y X antes de indicar «Eje listo». Un límite activo, tiempo agotado, falta de marca o pérdida de comunicación interrumpe la secuencia. Un fallo de comunicación puede impedir confirmar el paro. PWM cero permite desplazamiento por inercia. La distancia de parada y la duración mínima detectable de los pulsos ENT deben comprobarse en el montaje.

**Buscar inicio en la marca** usa la cuenta capturada en el flanco. Si el eje se pasó por inercia, regresa a esa cuenta. **Buscar inicio con offset** usa la misma captura y su destino final es marca + offset del formulario. HOME_OFFSETS precarga el campo por eje. Puede editarse para cada prueba. El paso y el recorrido máximo deben compartir signo. Desde X=500, un recorrido de −1000 permite buscar hasta X=−500. El cero inicial mencionado en el armado es PWM cero. El encoder se pone a cero únicamente al verificar el destino final. La captura manual sirve para diagnóstico: se arma y después se manda un destino absoluto o relativo desde Movimiento. Conserva la cuenta al parar, con el lazo abierto.
