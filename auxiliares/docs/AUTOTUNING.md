# Autotuning PID por eje

[Proyecto](../../README.md) · [Panel Flask](../../flask/README.md) · [Protocolo](PROTOCOLO.md) · [Ajuste manual](ENTONACION_PID.md)

## Arquitectura del sistema

**Flask selecciona los parámetros de cada ensayo. El ESP32 calcula el PWM de cada muestra.** Entre una propuesta y la siguiente, el motor puede completar cientos de ciclos de control sin que la computadora tenga que enviar un mando por ciclo. La [ley de control y el ejemplo de ocho muestras](ENTONACION_PID.md#qué-calcula-el-pid-en-cada-muestra) explican qué ocurre dentro de ese lazo.

### Figura 1. Del optimizador al motor y de regreso

```mermaid
flowchart TD
    subgraph PC["Computadora o Raspberry Pi · Flask"]
        A["Panel del operador"] --> B["Optimizador bayesiano"]
        B --> C["Secuencia de ensayos"]
    end
    subgraph MCU["ESP32 · MicroPython"]
        D["Supervisor de cada tramo"] --> E["Trayectoria y PID · 10 ms"]
        E --> F["Captura de X, XT, U y tiempo"]
        F --> G["Resumen de 13 indicadores"]
    end
    C -->|FC16 · parámetros y destino| D
    E -->|PWM| H["Etapa de potencia y motor"]
    H --> I["Encoder"]
    I -->|Posición X| E
    G -->|FC04 · resultados| B
    classDef host fill:#153d57,color:#fff,stroke:#4683ab
    classDef device fill:#10554e,color:#fff,stroke:#37a593
    class A,B,C host
    class D,E,F,G device
```

*El lazo rápido sigue la trayectoria mediante el encoder. El ciclo experimental compara recorridos completos y elige los parámetros de la siguiente prueba. Las consultas de la gráfica de Flask no fijan el período del PID.*

### Figura 2. Secuencia de un movimiento físico

```mermaid
sequenceDiagram
    participant F as Flask
    participant S as Supervisor ESP32
    participant P as Control del eje
    F->>S: Consultar estado y ajustes vigentes
    F->>S: Enviar destino, ganancias y límites
    S->>S: Guardar ajustes previos
    S->>P: Cerrar lazo y ordenar movimiento
    par Supervisión por RS485
        F->>S: Consultar estado y renovar latido
    and Control local
        loop Cada 10 ms nominales
            S->>P: Verificar condiciones y ejecutar ciclo
            P-->>S: Posición, referencia y mando
        end
    end
    S->>P: Abrir lazo, retirar PWM y restaurar ajustes
    alt Tramo completado
        F->>S: Solicitar resumen y curvas seleccionadas
        S-->>F: Indicadores y muestras
    else Tramo interrumpido
        S-->>F: Código de paro si hay comunicación
        F->>F: Cancelar la secuencia
    end
```

*El supervisor restaura los ajustes temporales al final de cada tramo. Flask escribe el resultado definitivo en RAM después de validar la etapa completa. El [mapa Modbus v2](PROTOCOLO.md#extensión-opcional-de-autotuning-v2) detalla las tramas.*

## Primer ensayo sin puerto serie

Desde la raíz, en macOS o Linux, instala las dependencias del panel y arranca la instancia aislada con el servicio habitual detenido.

```sh
cd flask
./install.sh
SERVO_SIM_ONLY=1 .venv/bin/python app.py
```

Abre [el panel local](http://127.0.0.1:5050). Despliega **Autotuning PID** en el eje deseado y pulsa **Verificar** e **Iniciar simulación**. Para salir pulsa Ctrl+C en la terminal. El indicador del puerto mostrará que la comunicación serie está deshabilitada.

En este modo no se abre el adaptador ni se escriben ajustes al arrancar. En cambio, el servicio normal iniciado con `./run.sh` sí envía sus ajustes de arranque, incluso si después se elige una simulación. La [vista previa sin servidor](../../flask/preview/index.html) muestra resultados precalculados.

El simulador usa el código de [control](../../micropython/control.py) y el [supervisor](../../micropython/autotune_guard.py) del repositorio. Conserva juntas las carpetas `flask/` y `micropython/`. El modelo DC es ilustrativo. Integra velocidad y posición cada 10 ms, descuenta una fricción en unidades PWM, incluye amortiguamiento viscoso, holgura y cuantización del encoder. No identifica automáticamente la planta del usuario.

**Ejemplo reproducible.** Con los valores iniciales del simulador, 25 propuestas máximas y perfil Precisión, la búsqueda se detuvo en la propuesta 17. En una ejecución el costo pasó de 0.05546 a 0.05447 al 55 % del recorrido y de 0.07078 a 0.06964 al 80 %. Al marcar la validación con cambios de inercia, el costo subió de 0.06772 a 0.11132 con 20 % más de inercia. La aplicación conservó el ajuste original. Los números pueden variar con la plataforma. Ningún resultado simulado se puede aplicar o guardar como PID del banco.

## Alcance del modo físico experimental

**Pendiente de validación en placa y mecanismo.** Esta versión requiere un eje con un PID estable ya comprobado, dos fines de carrera físicos configurados, un operador presente y un paro físico independiente. Cada tramo comienza y termina con el lazo abierto. El motor pierde el par entre movimientos, incluso durante la descarga de datos. No usar en ejes que puedan caer, derivar o perder su referencia al retirar el par. Las protecciones de software dependen de que el procesador y el temporizador sigan ejecutándose. No cubren una falla eléctrica de la etapa, bloqueo total del procesador o inercia después de cortar el PWM.

1. Revisa [instalación](INSTALACION.md) y [límites](INICIO_Y_LIMITES.md). Verifica con la potencia desconectada las entradas, la polaridad, los estados de ambos extremos y el paro independiente. Comprueba por separado el sentido del encoder, la capacidad de frenado y el PID de partida bajo supervisión. Un motor desconocido requiere puesta en marcha manual.
2. En [config.py](../../micropython/config.py) la interfaz viene habilitada con `AUTOTUNE_ENABLED=True`. No inicia movimientos al encender. Los roles predeterminados (0, 0, 0) dejan el banco bloqueado para ensayos físicos. El firmware permite movimientos experimentales cuando `AUTO_CLOSE_LOOP=False`, el periodo es de 10 ms y se configuraron ambos roles de límite. Selecciona los roles según el cableado. Actualiza el firmware completo. Un eje OG puede seguir usando los mandos tradicionales.
3. Revisa los ajustes de arranque, la dirección Modbus y el puerto. Usa un solo maestro y deja los demás ejes en reposo. Verifica primero el funcionamiento del temporizador, la memoria libre y los abortos sin potencia. La captura adicional requiere unos 16 kB de datos más memoria para el módulo y las respuestas.
4. Lleva el mecanismo manualmente a una posición central, detén el seguimiento y la búsqueda, abre el lazo y verifica PWM cero. En **Banco físico**, pulsa **Leer PID y usar X como centro**. La referencia es virtual y conserva el cero del encoder. Confirma que la posición no deriva.
5. Introduce mínimo y máximo absolutos dentro de MINPOS y MAXPOS. Reserva margen suficiente en cada lado para frenado, retardo y sobreimpulso. Define una excursión estrictamente interior, superior a diez tolerancias. El porcentaje de margen se aplica a cada distancia entre centro y extremo. El sistema limita las posiciones del ensayo real a la zona de resolución entera de float32.
6. Selecciona topes de PWM y error positivos, como máximo los vigentes. La ventana de 0.6 a 9.9 s incluye la trayectoria y el asentamiento. Empieza con recorridos pequeños y tiempo suficiente. Confirma las condiciones y pulsa **Verificar**. Esta lectura no comprueba físicamente el cableado ni el frenado.
7. **Iniciar en banco** solicita confirmación de movimiento. Mantén visible la sección y la pestaña. Pausar espera al final del tramo actual. El botón rojo cancela la sesión y solicita retirar el mando. Si existe peligro, usa el paro físico. Ante cualquier aborto revisa el equipo y verifica la posición antes de volver a iniciar. No hay regreso automático al centro tras un fallo.

## Paro manual durante el autotuning

**PARO · cancelar y poner a cero** se puede pulsar en cualquier tramo o durante la pausa. Durante los ensayos físicos también se muestra un botón fijo con el nombre del eje. No solicita confirmación. Es un mando de software sujeto a las latencias de Flask y RS485. Ante peligro usa el paro físico independiente.

1. Flask cancela las pruebas pendientes y envía ABRE. El ESP32 abre el lazo, retira el PWM y restaura el tramo activo.
2. El maestro comprueba el lazo abierto, PWM cero y seguimiento desactivado. Recupera los parámetros en RAM anteriores a la primera etapa, incluso si cancelaste durante CGAIN. Los archivos de arranque ya guardados quedan intactos.
3. Flask espera tres intervalos consecutivos de al menos 100 ms sin cambios en las cuentas. Si siguen cambiando tras 20 intervalos, conserva el contador y avisa. Si se estabiliza, envía RESTABLECE y comprueba dos veces que X, XT y PWM estén en cero y que los ajustes coincidan.
4. **La posición de parada pasa a ser el nuevo cero.** El motor no regresa al centro. Se pierde la referencia anterior y se invalida la captura de índice Z. Antes de volver a mover, restablece la referencia física y revisa los límites absolutos y los destinos del panel. El JSON de sesión registra la posición anterior a la puesta a cero.

La pantalla solo indica «Paro verificado» si recibe las confirmaciones. Si falla la comunicación, comprueba el estado real en el banco. Los abortos automáticos y el mando normal de abrir lazo conservan el contador. La pausa conserva la sesión para continuarla.

## Valores editables del banco

Al elegir **Banco físico**, Flask toma los ajustes de [ajustes_ejes.py](../../flask/ajustes_ejes.py) con prioridad para los guardados al arranque por eje y dirección. **Recuperar ajustes de arranque** repone los seis campos. **Leer PID y usar X como centro** muestra la lectura vigente y completa únicamente los campos vacíos de este grupo. El simulador usa sus propios valores.

| Parámetro | X | Y |
|---|---:|---:|
| VEL (cuentas/muestra) | 30 | 400 |
| ACEL (cuentas/muestra²) | 0.25 | 2.5 |
| IL (límite integral) | 200000 | 200000 |
| ZONA (cuentas) | 0 | 0 |
| UMAX (PWM) | 55000 | 55000 |
| ERRORPARAR (cuentas) | 350 | 3500 |

UMAX 55000 equivale al 83.9 % de 65535 y fija UMIN en −55000. IL limita el acumulador integral antes de saturar el mando final. Los valores del banco no constituyen una recomendación para un motor desconocido. El operador define el recorrido y los márgenes.

Con las opciones adicionales desmarcadas se mantienen los valores elegidos en cada ensayo. VEL, ACEL, UMAX y ERRORPARAR no pueden superar sus valores vigentes. IL admite de cero al doble del valor vigente. ZONA requiere cuentas enteras no negativas hasta el mayor entre la tolerancia y la zona vigente. La segunda etapa conserva los parámetros validados en la primera.

## Diseño del experimento

Cada evaluación contiene cuatro tramos desde el centro, con destinos +A, centro, −A y centro. La prueba inicial al 25 % de A mide el retardo hasta salir de la tolerancia, errores y diferencias entre sentidos. La referencia original se evalúa al 100 %. Durante la búsqueda se mantienen los topes elegidos y la ley PID discreta del equipo, incluida la [habilitación de la integral para la muestra siguiente](ENTONACION_PID.md#figura-3-cuándo-entra-la-integral). EMAX y EMIN permanecen fijos. La referencia de la primera etapa y sus candidatos usan RANGO y MAGNITUD en cero. Si el eje tenía CGAIN activa, la mejora se calcula contra las ganancias iniciales con CGAIN apagada.

### Figura 3. Búsqueda y validación de una etapa

```mermaid
flowchart TD
    A["Comprobar condiciones y guardar ajustes"] --> B["Caracterizar al 25 % de la excursión"]
    B --> C["Evaluar la referencia al 100 %"]
    C --> D{"¿Referencia admisible?"}
    D -->|No| X["Interrumpir y revisar el eje"]
    D -->|Sí| E["Actualizar modelo de costo y riesgo"]
    E --> F{"¿Quedan propuestas admisibles y presupuesto?"}
    F -->|Sí| G["Elegir una combinación"]
    G --> H["Medir cuatro tramos"]
    H --> I{"¿Fallo del supervisor?"}
    I -->|Sí| X
    I -->|No| J["Calcular costo y riesgo"]
    J --> E
    F -->|No| K["Comparar referencia y candidato al 55 % y 80 %"]
    K --> L{"¿Supera todas las comparaciones?"}
    L -->|Sí| M["Aceptar mejora"]
    L -->|No| N["Conservar ajustes previos"]
    classDef fail fill:#792d3d,color:#fff,stroke:#dd8896
    classDef pass fill:#10554e,color:#fff,stroke:#37a593
    class X fail
    class M pass
```

*Cada combinación se prueba en ambos sentidos. Una evaluación completa que excede el criterio de riesgo informa al modelo, pero no puede ganar. Un fallo local del supervisor interrumpe la sesión. El tiempo máximo también puede interrumpirla antes de la validación.*

El [optimizador](../../flask/autotune/optimizer.py) utiliza regresión por proceso gaussiano con kernel gaussiano y factorización de Cholesky. Genera 320 propuestas locales por ronda. Descarta duplicados y candidatos cuya predicción de riesgo más un margen de incertidumbre alcance 1. Después minimiza una cota inferior del costo. Es una heurística de optimización restringida, sin garantía matemática de estabilidad ni de óptimo global.

- Primer 30 % del presupuesto. Ajuste de KP y KD.
- Hasta 55 %. Ajuste de KI y, si se habilitan, IL y ZONA. Si KI es cero pasa al refinamiento.
- Resto. Ajuste conjunto con opción de reducir VEL y ACEL. Los factores continuos varían entre 55 % y 160 % del original, con tope de 100 % para VEL y ACEL. Una ganancia que comienza en cero continúa en cero. ZONA explora enteros entre cero y la tolerancia. Se requiere una ZONA inicial entera.
- El usuario define de 4 a 100 propuestas. Presupuestos sugeridos de 10, 25 o 50. El sistema puede terminar antes si no quedan propuestas admisibles o tras cinco rondas sin mejora mayor al 1 % en la etapa final. Alcanzar el tiempo total interrumpe la sesión sin autorizar la aplicación.

**Duración.** Sin terminación anticipada, con N propuestas hay 4 × (N + 6) movimientos. Para N = 25 y una ventana de 2 s son 248 s de adquisición más transporte, cálculo y pausas. A 9600 baudios una curva de 200 muestras contiene 3200 bytes de datos antes de cabeceras, silencios y consultas. Guardar todas las curvas puede dominar el tiempo total. La estimación del panel es aproximada.

### Evaluación y aceptación

Con T en segundos, A como desplazamiento medido al inicio, ε como tolerancia y P como tope PWM, la función combina siete términos por tramo.

| Término | Normalización | Peso de precisión |
|---|---|---:|
| Error de seguimiento ponderado | 2 ITAE / (A T²) | 25 |
| Sobreimpulso | Exceso en la dirección de avance / A | 20 |
| Establecimiento | Tiempo desde el arranque hasta mantenerse dentro de ε / T | 15 |
| Error final | Error absoluto al final / ε | 20 |
| Vibración | Desviación de posición en los últimos 250 ms / ε | 10 |
| Esfuerzo | Promedio del valor absoluto de U / P | 5 |
| Variación | Promedio del cambio absoluto de U / P | 5 |

Los perfiles Precisión, Conservador, Equilibrado y Rápido admiten pesos personalizados que sumen 100. El costo de un recorrido combina 65 % de la media y 35 % del peor tramo. Un costo menor indica mejor desempeño bajo esos pesos. IAE, RMSE, pico de error, retardo y saturación se conservan para diagnóstico. El error de seguimiento se mide respecto a XT. El establecimiento y sobreimpulso se miden respecto al destino final.

### Cómo se calcula el costo

Sea $\varepsilon_k=XT_k-X_k$ el error de seguimiento en cuentas, $t_k$ el tiempo desde el inicio del tramo y $\Delta t_k=t_k-t_{k-1}$ el intervalo medido en segundos. El [supervisor del ESP32](../../micropython/autotune_guard.py) emplea los tiempos registrados para calcular

```math
\begin{aligned}
\mathrm{IAE} &= \sum_k |\varepsilon_k|\,\Delta t_k,\\
\mathrm{ITAE} &= \sum_k t_k\,|\varepsilon_k|\,\Delta t_k,\\
\mathrm{RMSE} &= \sqrt{\frac{1}{T}\sum_k \varepsilon_k^2\,\Delta t_k}.
\end{aligned}
```

El IAE acumula error absoluto. El ITAE penaliza más una cuenta de error que persiste hasta el final. El RMSE expresa el error en las mismas unidades que el encoder. De estos tres, el ITAE entra directamente al costo.

Sea $f_{j,m}$ el término normalizado de la fila $m$ de la tabla anterior para el tramo $j$, y $w_m$ su peso en porcentaje. El [optimizador de Flask](../../flask/autotune/optimizer.py) combina los cuatro tramos mediante

```math
J_j=\frac{1}{100}\sum_{m=1}^{7}w_m f_{j,m},
\qquad
J=0.65\,\frac{J_1+J_2+J_3+J_4}{4}
+0.35\,\max_j J_j .
```

**Ejemplo de cálculo.** Si los costos de los cuatro tramos son 0.08, 0.10, 0.12 y 0.18, la media es 0.12 y el costo combinado es **0.141**. El peor tramo penaliza una mala respuesta en un sentido aunque el promedio sea favorable.

Se excluye una evaluación si alcanza el umbral de error, el 12 % de muestras saturadas, un sobreimpulso de al menos el mayor entre ε y el 12 % del desplazamiento, o si quedan 200 ms o menos de asentamiento. Un fallo local aborta la sesión completa. La validación compara de nuevo el original y el candidato al 55 % y al 80 % de A. Se exige más de 1 % de mejora en el recorrido principal y en cada comparación. El simulador puede repetir al 65 % y al 75 % con inercia de 0.8 y 1.2 veces la nominal. Esta comparación no cuantifica la incertidumbre estadística de ensayos físicos repetidos.

## Segunda etapa opcional de CGAIN

Una vez validado el PID puro puedes conservarlo o pulsar **Optimizar CGAIN**. Si partes de 0, 0, no necesitas proponer una ganancia inicial. El algoritmo mantiene fijos el PID, la zona muerta y la trayectoria. Explora RANGO de 1 al menor entre la excursión, el error permitido y 1 000 000 de cuentas. MAGNITUD parte de 0.01 a 0.15 y puede crecer hasta 1 en incrementos máximos de 0.15 sobre la mejor propuesta. Estos topes corresponden a los ensayos automáticos y no limitan los mandos normales.

La segunda etapa repite las pruebas y el presupuesto de la primera, ahora con el PID puro como referencia. Requiere confirmar nuevos movimientos. Si no supera la validación, se conserva el PID puro. **Volver al PID puro** recupera la sesión anterior y restaura ese PID si CGAIN se había aplicado. Exporta antes los resultados de la segunda etapa. Desde la primera puedes restaurar la configuración previa completa, incluida CGAIN.

### Figura 4. Qué se conserva al finalizar

```mermaid
flowchart TD
    A["Etapa 1 · PID con CGAIN en cero"] --> B{"¿Mejora validada?"}
    B -->|No| C["Mantener ajustes de entrada"]
    B -->|Sí| D["PID puro en RAM · lazo abierto"]
    D --> E{"¿El operador elige optimizar CGAIN?"}
    E -->|No| F["Conservar PID puro"]
    E -->|Sí| G["Etapa 2 · ajustar RANGO y MAGNITUD"]
    G --> H{"¿Mejora frente al PID puro?"}
    H -->|No| F
    H -->|Sí| I["PID con CGAIN en RAM"]
    I -->|Volver al PID puro| F
    F --> J["Exportar JSON o guardar al arranque"]
    I --> J
    classDef result fill:#10554e,color:#fff,stroke:#37a593
    class D,F,I result
```

*El diagrama representa la finalización normal en banco físico. El [paro manual](#paro-manual-durante-el-autotuning) tiene otra secuencia. Durante la simulación, el resultado permanece en la computadora.*

## Resultados y persistencia

- Al terminar cada tramo se reponen los ajustes previos. Cuando termina una etapa física con mejora validada, Flask escribe automáticamente el resultado en RAM, incluidos los topes de PWM y error, y confirma por lectura los once parámetros. El eje queda con lazo abierto y PWM cero. Si se interrumpe el ensayo, se conservan los valores anteriores. Si falla la escritura, el maestro intenta restaurarlos. Comprueba el estado del mecanismo tras cualquier fallo de comunicación.
- **Descargar parámetros PID · JSON** exporta el resultado validado de la etapa, con eje, dirección, origen, fecha y el bloque `entonacion`. La columna RAM verificada muestra la lectura al aplicar. Es una instantánea. Los cambios manuales posteriores no actualizan ese archivo. Tras restaurar, la descarga corresponde al candidato validado. La simulación se identifica explícitamente. La RAM se pierde al reiniciar el ESP32.
- **Guardar al arranque** solicita confirmación y escribe un archivo local por eje y dirección en `flask/autotune_local/`, excluido de Git. Tiene prioridad sobre los mismos campos de [ajustes_ejes.py](../../flask/ajustes_ejes.py). No modifica config.py en el ESP32. **Restaurar originales** recupera los valores de la sesión, incluidos los guardados si se persistieron en ella. Revisa estos archivos antes de reutilizar una dirección con otro motor.
- Exporta antes de recargar la página, iniciar otra sesión del mismo eje o reiniciar el servicio. JSON contiene el historial y los indicadores. CSV contiene las curvas adquiridas. Markdown resume las comparaciones. En RTU se descargan por defecto las curvas del primer tramo de referencia y validación. La opción de captura completa descarga cada tramo. El simulador conserva todas.
- La pestaña que inicia el ensayo conserva la autorización para reanudar, aplicar y guardar. Al ocultarla, cerrarla o plegar la sección durante una sesión real se pierde la supervisión tras 3 s. El ESP32 vigila el latido RTU con un plazo independiente de 750 ms durante cada tramo. Un cierre inesperado puede impedir confirmar el paro por software.
