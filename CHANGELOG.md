# Historial de cambios de ServoESP32

## Autotuning PID supervisado

El paro manual cancela los movimientos pendientes, recupera los ajustes previos a la primera etapa y verifica el PWM cero antes de establecer una nueva referencia en el punto de parada. Los fallos automáticos conservan el contador.

La extensión v2 entona primero el PID con CGAIN en 0, 0. Al validar una mejora física, Flask la deja en RAM con el lazo abierto, verifica la lectura y permite descargar los parámetros en JSON. Después se puede optimizar RANGO y MAGNITUD sin alterar el PID puro. Actualiza juntos el firmware y Flask para este modo.

Se agregó [entonación por eje](auxiliares/docs/AUTOTUNING.md) con simulación, búsqueda bayesiana restringida, gráficas y validación independiente. El firmware incorpora un supervisor opcional y captura por bloques FC04 con inicio y latido FC16. La interfaz está habilitada por defecto. Los ensayos físicos requieren ambos fines de carrera configurados. El maestro solo guarda los ajustes validados tras aceptación explícita.


## Firmware actual frente al original (OG)

Comparación acumulada del firmware de [micropython/](micropython/) con el original conservado en `OG/`. La referencia principal para Modbus y el cableado es la variante `OG/main.py` con `OG/ejexesp.py`. Las variantes originales de JSON y HTTP se integraron en la misma aplicación. MicroPython 1.26.0 es la versión de ejecución de referencia para el ESP32 clásico.

### Control de posición y salida al motor

| Cambio | Comportamiento actual y efecto en el eje |
| --- | --- |
| Trayectoria con posición fraccionaria | OG truncaba la posición a entero en cada muestra. Ahora se acumula la fracción internamente. A 0.25 cuentas/muestra, cuatro incrementos de velocidad constante suman una cuenta. Modbus sigue entregando XT como entero. |
| Frenado al acercarse al destino | Se usa la distancia de frenado v²/(2a), se reduce la velocidad hasta cero y se limita el último paso al recorrido restante. Se eliminó el salto fijo a ±0.1 cuentas/muestra que podía aparecer al frenar. |
| Integral del PID | El cálculo del mando utiliza la integral ya limitada a ±IL. UMAX limita la salida total y UMIN se obtiene de −UMAX. Con RANGO igual a cero se desactiva la ganancia adicional. |
| Apertura, cierre y reset | En lazo abierto siguen la lectura del encoder y la captura de inicio. La trayectoria queda detenida. Cerrar el lazo limpia la memoria del PID y alinea la referencia con la posición medida. RESTABLECE abre el lazo y pone a cero el encoder, las referencias y la captura. |
| Paro por error de seguimiento | Si el valor absoluto de XT − X supera ERRORPARAR, el firmware abre el lazo, limpia el PID y aplica PWM cero. EMAX cumple otra función: limita el error utilizado en el cálculo del PID. |
| Mando manual y puente de potencia | El mando manual respeta UMAX y el rango del PWM de 16 bits. Al invertir el sentido, el firmware baja primero el PWM. Al parar deja las dos líneas de dirección en bajo. |

### Entradas, fines de carrera y búsqueda de inicio

- **Numeración física.** ENT1, ENT2 y ENT3 corresponden a GPIO33, GPIO4 y GPIO19. SAL1, SAL2 y SAL3 corresponden a GPIO21, GPIO22 y GPIO23. GPIO18, que OG incluía en la palabra de entradas, se publica por separado como índice Z opcional del encoder.
- **Límites direccionales.** Cada ENT admite rol general, límite positivo o límite negativo y nivel activo configurable. Al alcanzar un límite en el sentido bloqueado, el controlador cancela el destino y el seguimiento, limpia el PID y fuerza PWM cero. Conserva la habilitación del lazo para aceptar una nueva orden de retirada. Soltar el contacto por sí solo nunca reanuda el movimiento anterior.
- **Captura clásica, comando 31.** El maestro antiguo puede seguir enviando `[31,0,0]`. En el nuevo firmware esto selecciona la fuente de inicio configurada, de fábrica ENT1. También puede elegir ENT1–ENT3 o el índice Z habilitado (opción 4). ENT se comprueba en el ciclo de control con una lectura actualizada del encoder. Z guarda la posición al atender el flanco configurado mediante interrupción de software. La primera marca posterior al armado queda en POSINI con BI=2.
- **Captura con paro local, comando 58.** Al detectar la marca, el ESP32 guarda POSINI, abre el lazo y corta el PWM. La potencia queda bloqueada hasta liberar la captura. En modo clásico, la orden de paro corresponde al maestro. En ambos modos, la aplicación maestra decide los pasos, el recorrido, el offset y la tolerancia, y ordena cuándo establecer el cero. El encoder conserva su cuenta al capturar la marca.

### Modbus y compatibilidad con el maestro

Se conserva la escritura de comandos en los registros 10–12 y el bloque histórico de 12 palabras desde el offset 20. Las ampliaciones se consultan por capacidad. Los números 31, 51, 52 y 58 usados como **comandos** son valores escritos en el registro 10.

| Acceso | Qué puede hacer ahora el maestro |
| --- | --- |
| FC03, registro 30 | Consultar los bits 4 (límites de destino en el ESP32), 5 (lectura de parámetros), 7 (soporte de inicio con paro local) y 6 (captura protegida armada o retenida). |
| FC03, registros 32–37 | Leer los límites activos y paros direccionales (32), estado y posición Z (33–35), fuente de inicio seleccionada (36) y niveles escritos en SAL1–SAL3 (37). Estos últimos reflejan el mando digital aplicado por software. |
| FC04, 33 registros desde 0 | Leer 16 valores vigentes de control, incluidos PID, trayectoria, zona muerta y UMIN. La última palabra indica qué valores se codificaron como int32 y cuáles como float32. Esto permite a Flask mostrar lo que realmente usa el eje. |
| Comandos 51 y 52 | Los comandos históricos del maestro de Noche de las Estrellas ahora aplican MAXPOS (51) y MINPOS (52) por separado en el firmware. El despachador del ESP32 OG omitía ambos. Se conserva el otro extremo y se valida el intervalo antes de modificarlo. |
| FC03 / FC16, registros 40–43 | Leer o escribir MINPOS y MAXPOS como dos int32. La escritura del par se valida y aplica en una sola operación. Estos límites restringen destinos absolutos de MUEVE. El PWM manual y el seguimiento continuo quedan fuera de esa validación. |

El receptor RTU procesa tramas incrementalmente, comprueba longitudes y rangos completos y transmite las palabras como uint16. Los clientes reconstruyen los valores de 32 bits con la palabra alta primero. Al usar el registro 10, el acuse de escritura confirma la recepción de las palabras. Para confirmar el efecto físico o un ajuste, el maestro debe leer el estado o el valor vigente.

### Arranque, configuración y diagnóstico

- El firmware reúne el control en `control.py`, el acceso a pines y temporizador en `hardware.py` y la validación de órdenes en `commands.py`. Modbus RTU, JSON por USB y HTTP comparten el mismo eje. La dirección Modbus se configura por placa. El campo JSON ID se obtiene del identificador físico del ESP32.
- `boot.py` inicializa PWM y direcciones en bajo. El arranque predeterminado deja el lazo abierto. El control local arranca sin esperar al Wi-Fi. HTTP se habilita de forma opcional y la conexión tiene tiempo máximo. Una excepción en el ciclo de control detiene el temporizador y desactiva la salida.
- `config.py` concentra el cableado y los ajustes de arranque, incluidos PID, trayectoria, PWM, MINPOS y MAXPOS. Los comentarios relacionan los nombres internos con los del panel Flask. Las escrituras remotas modifican RAM. Tras un reinicio, el ESP32 vuelve a cargar su configuración y el maestro puede enviar su propio perfil.
- La consola USB acepta una orden JSON por línea. EDOJ devuelve el estado y PARAMETROS devuelve los valores vigentes. La captura de diagnóstico usa un búfer por eje de 1000 pares posición/error. La interfaz HTTP entrega JSON válido y limita el tamaño y el tiempo de recepción de las solicitudes.

### Referencias para migrar o probar

- [Entonación PID, unidades y ensayo de escalón](auxiliares/docs/ENTONACION_PID.md)
- [Secuencia de inicio y criterios de llegada en el maestro](auxiliares/docs/SECUENCIA_DE_INICIO.md)
- [Mapa Modbus y comandos JSON](auxiliares/docs/PROTOCOLO.md)
- [Pruebas en computadora y verificaciones en el banco físico](auxiliares/docs/PRUEBAS.md)
