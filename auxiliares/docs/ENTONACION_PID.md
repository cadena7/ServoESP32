# Cómo entonar un eje de posición con ServoESP32

Un movimiento tiene tres posiciones de interés. El maestro envía un **destino** en cuentas de encoder. En cada muestra, el generador de trayectoria calcula una **referencia intermedia** (`XT`) según la velocidad y la aceleración permitidas. El encoder mide la **posición real** (`X`). El PID usa el error de seguimiento `XT − X` para calcular el mando firmado `U`, expresado en unidades de PWM.

Por ejemplo, con destino 1000, referencia 250 y posición 245, el error que ve el controlador es **5 cuentas**. Si X sigue de cerca a XT pero ambos tardan en llegar a 1000, revisar VEL y ACEL antes de subir KP. Si XT avanza y X se queda atrás, observar el error y cuánto mando está aplicando el controlador.

## Qué calcula el PID en cada muestra

**La acción proporcional y la derivativa se calculan en cada muestra con el lazo cerrado.** La integral se habilita según la velocidad de la **trayectoria generada**. El motor todavía puede estar moviéndose cuando la referencia ya se detuvo. Esa diferencia explica por qué la integral puede empezar a corregir mientras el mecanismo termina de asentarse.

### Figura 1. Lazo de posición

```mermaid
flowchart TD
    A["Destino en cuentas"] --> B["Trayectoria trapezoidal · VEL y ACEL"]
    B -->|XT| C["Error de seguimiento · XT − X"]
    C --> D["Protección y acondicionamiento"]
    D --> E["PID discreto"]
    E -->|U| F["Puente de potencia y motor"]
    F --> G["Encoder incremental"]
    G -->|X| C
    B -.->|Velocidad de referencia| E
    classDef ctrl fill:#153d57,color:#fff,stroke:#4683ab
    class B,D,E ctrl
```

*La realimentación cierra el lazo dentro del ESP32. El maestro puede cambiar el destino y los parámetros sin intervenir en cada cálculo de PWM.*

### Del encoder al error de control

La muestra $k$ se obtiene con un período nominal $T_s = 10$ ms, equivalente a una frecuencia de 100 Hz. La función de saturación simétrica utilizada en las ecuaciones se define para $L \ge 0$ como sigue.

```math
\mathrm{sat}_L(y)=\min(L,\max(-L,y)).
```

En cada muestra, el error de seguimiento es la diferencia entre la referencia y la posición medida.

```math
\varepsilon_k=XT_k-X_k
```

El firmware abre el lazo si `ERRORPARAR` es positivo y $|\varepsilon_k|$ supera ese umbral. Esta comparación utiliza el error original en cuentas, antes de aplicar la ganancia variable, la zona muerta o la saturación. Si continúa el control, el error que reciben las tres ramas es

```math
e_k =
\begin{cases}
0, & |\varepsilon_k| < Z, \\
\mathrm{sat}_{E_{\max}}\left((1+G_k)\,\varepsilon_k\right), & |\varepsilon_k|\ge Z .
\end{cases}
```

Aquí $Z$ corresponde a `ZONA`, $E_{\max}$ a `EMAX` y $G_k$ a la corrección adicional de `CGAIN`. El PID puro utiliza $G_k=0$. La zona muerta se evalúa sobre el error original. En el borde exacto de la zona, el error pasa al PID.

### Figura 2. Ramas proporcional, integral y derivativa

```mermaid
flowchart TD
    E["Error acondicionado eₖ"] --> P["P · KP × eₖ"]
    E --> H{"¿Bit 1 de HAB activo?"}
    E --> D["D · KD × cambio de error"]
    H -->|Sí| I["Acumular KI × eₖ y limitar a ±IL"]
    H -->|No| R["Borrar acumulador · I = 0"]
    P --> S["Sumar P + I + D"]
    I --> S
    R --> S
    D --> S
    S --> U["Limitar a ±UMAX y truncar a entero"]
    classDef integral fill:#10554e,color:#fff,stroke:#37a593
    class H,I,R integral
```

*Las tres ramas usan el mismo error. La rama verde cambia de estado según el bit de integración. La saturación de la integral y el límite de salida actúan en puntos distintos.*

Sea $h_k$ el bit 1 de `HAB` al entrar en [`PidControl.ejec`](../../micropython/control.py). El bit 0 habilita el lazo. Con el lazo cerrado, las ecuaciones implementadas son

```math
\begin{aligned}
P_k &= K_P e_k,\\
D_k &= K_D(e_k-e_{k-1}),\\
I_k &=
\begin{cases}
\mathrm{sat}_{I_L}(I_{k-1}+K_I e_k), & h_k=1,\\
0, & h_k=0,
\end{cases}\\
U_k &= \mathrm{trunc}\left(\mathrm{sat}_{U_{\max}}(P_k+I_k+D_k)\right).
\end{aligned}
```

$U_k$ es el mando calculado antes de las protecciones del actuador. El signo indica sentido. La conversión a entero trunca hacia cero. La derivada emplea la diferencia de errores entre muestras sin un filtro propio.

- **Integral deshabilitada.** El acumulador se borra en esa muestra. Durante un desplazamiento sostenido quedan P y D. Si `KD` vale cero, solo contribuye P.
- **Integral habilitada.** El error persistente puede generar el mando necesario para sostener una carga. Si el error se vuelve cero, la integral puede conservar un valor anterior.
- **Apertura o cierre del lazo.** Se reinician el acumulador y la memoria del error anterior. Al cerrar, `HAB = 1` y la primera muestra comienza sin integración.

### Figura 3. Cuándo entra la integral

En el ciclo normal de [`Eje._cycle`](../../micropython/control.py), el ESP32 calcula el mando **antes** de actualizar el bit de integración. Lee `tr.VelActual` antes de avanzar el generador de trayectoria. Si llamamos $v_k$ a esa velocidad en cuentas por muestra,

```math
h_{k+1} =
\begin{cases}
1, & v_k=0,\\
0, & v_k\ne 0 .
\end{cases}
```

```mermaid
flowchart TD
    A["Muestra k · leer X y XT"] --> B["Calcular U con el bit vigente"]
    B --> C{"¿VelActual es cero?"}
    C -->|Sí| D["Habilitar I para k + 1"]
    C -->|No| E["Deshabilitar I para k + 1"]
    D --> F["Avanzar la trayectoria"]
    E --> F
    F --> G["Muestra siguiente"]
    G --> A
```

*Cuando XT alcanza el destino con velocidad cero, la integración se habilita para la muestra siguiente. Al arrancar desde reposo puede ocurrir el efecto inverso durante una muestra.*

### Ejemplo reproducible con ocho muestras

Esta secuencia se obtuvo ejecutando [el controlador](../../micropython/control.py) con lecturas de encoder simuladas. Se cerró el lazo en cero y se ordenó un destino de 6 cuentas. Se usaron `VEL = 2`, `ACEL = 1`, `EMIN = 0`, `KP = 4`, `KI = 1`, `KD = 2`, `IL = 10`, sin CGAIN ni zona muerta. Son valores didácticos. Los tiempos corresponden al período nominal.

| k | ms | XT | X | VelActual | Integral habilitada | Error | P | I | D | U |
|---:|---:|---:|---:|---:|:---:|---:|---:|---:|---:|---:|
| 0 | 0 | 0 | 0 | 0 | No | 0 | 0 | 0 | 0 | 0 |
| 1 | 10 | 1 | 0 | 1 | Sí | 1 | 4 | 1 | 2 | 7 |
| 2 | 20 | 3 | 2 | 2 | No | 1 | 4 | 0 | 0 | 4 |
| 3 | 30 | 5 | 4 | 2 | No | 1 | 4 | 0 | 0 | 4 |
| **4** | **40** | **6** | **5** | **0** | **No** | **1** | **4** | **0** | **0** | **4** |
| **5** | **50** | **6** | **5** | **0** | **Sí** | **1** | **4** | **1** | **0** | **5** |
| 6 | 60 | 6 | 6 | 0 | Sí | 0 | 0 | 1 | −2 | −1 |
| 7 | 70 | 6 | 6 | 0 | Sí | 0 | 0 | 1 | 0 | 1 |

**Compara las muestras 4 y 5.** La referencia y el encoder no cambiaron. A los 40 ms la trayectoria ya estaba detenida y el controlador habilitó la integral. A los 50 ms la misma cuenta de error elevó el mando de 4 a 5. A los 60 ms desapareció el error y la derivada produjo un pulso negativo. A los 70 ms quedó únicamente el mando acumulado.

### Ley de ganancia variable

Para reproducir `CGAIN.calcula`, sean $a=|\varepsilon_k|$, $R$ el valor de `RANGO` y $M$ el de `MAGNITUD`. Dentro de la ventana $R>0$ y $a\le R$, el firmware efectúa ocho cuadrados sucesivos, equivalentes en aritmética exacta a

```math
q=\left(1+\frac{2-5a/R}{256}\right)^{256},
\qquad
G_k=\frac{M}{7.33}
\begin{cases}
7.33, & q>7,\\
q, & q\le 7 .
\end{cases}
```

Fuera de la ventana o con $R=0$, $G_k=0$. Esta función modifica el error de las tres ramas. Por eso la [segunda etapa del autotuning](AUTOTUNING.md#segunda-etapa-opcional-de-cgain) mantiene las ganancias PID fijas y vuelve a medir el resultado con CGAIN.

### Relación con un PID continuo

En la forma paralela, con integración por Euler y diferencia hacia atrás, las ganancias discretas incorporan el período de muestreo en segundos.

```math
K_P=K_{p,c},\qquad K_I=K_{i,c}T_s,\qquad K_D=\frac{K_{d,c}}{T_s}.
```

Esta conversión describe las ramas lineales cuando están habilitadas. La integración condicional, CGAIN y las saturaciones también determinan la respuesta real. Cambiar el período obliga a revisar las ganancias y las unidades de velocidad y aceleración.

## Parámetros y efecto observable

| Panel o protocolo | Nombre en config.py | Qué cambia en el eje |
| --- | --- | --- |
| KP | PID_KP | Mando proporcional al error actual. Aumentarlo da más corrección por cuenta. Un exceso puede producir sobrepaso u oscilación. |
| KI, IL | PID_KI, PID_IL | KI acumula mando ante error sostenido cuando la integral está habilitada. IL limita la magnitud de esa contribución, en unidades de PWM. Ayudan a corregir error residual bajo carga. |
| KD | PID_KD | Responde al cambio de error. Puede amortiguar la llegada. La cuantización del encoder también produce diferencias entre muestras y puede causar variaciones rápidas del PWM. |
| UMAX, UMIN | PID_UMAX | Límite simétrico del mando firmado, de 0 a 65535 en magnitud. UMIN se deriva de −UMAX. El porcentaje de ciclo útil correspondiente al mando es aproximadamente 100 × abs(U) / 65535. U no mide corriente ni par. |
| EMAX | PID_ERROR_MAX | Limita el error que entra al cálculo P/I/D. El lazo puede seguir cerrado aunque el cálculo alcance ese límite. |
| ERRORPARAR (ERRORMAX en el panel) | MAX_FOLLOWING_ERROR | Abre el lazo cuando el valor absoluto del error de seguimiento original supera el umbral en cuentas. Cero deshabilita esa comprobación. |
| ZONA | DEAD_ZONE | Si el valor absoluto del error original es menor que ZONA, el PID recibe error cero. Una integral ya acumulada aún puede sostener mando. Una zona amplia admite mayor error residual. |
| RANGO, MAGNITUD | GAIN_RANGE, GAIN_MAGNITUDE | Modifican el error que recibe el PID cerca del destino. RANGO fija la ventana en cuentas y MAGNITUD escala la corrección adicional. Afectan P, I y D. RANGO = 0 desactiva esta función para caracterizar el PID base. |
| VEL, ACEL | TRAJECTORY_SPEED, TRAJECTORY_ACCEL | Velocidad máxima en cuentas/muestra y aceleración en cuentas/muestra² del generador de trayectoria. A 10 ms, VEL = 4.5 equivale a 450 cuentas/s y ACEL = 0.05 a 500 cuentas/s². |
| EMIN | TRAJECTORY_TOLERANCE | Distancia en cuentas que permite al generador completar la referencia final. La llegada física se verifica aparte con X. La búsqueda de inicio tiene además su propia tolerancia en el maestro. |
| VELSEG | TRACKING_SPEED | Incremento firmado de referencia por muestra al activar seguimiento continuo. Para caracterizar un movimiento de posición, desactivar el seguimiento. |
| MINPOS, MAXPOS | MINPOS, MAXPOS | Extremos permitidos para un destino absoluto de MUEVE. El mando PWM manual y el seguimiento continuo quedan fuera de esa comprobación. |

## Ensayo de escalón reproducible

1. **Preparar el eje.** Registrar la configuración inicial, la carga, el período de muestreo y la resolución del encoder. Elegir dos posiciones dentro del recorrido conocido, con margen para detenerse. Verificar el sentido del mando y del encoder antes de cerrar el lazo. Conservar un límite de PWM adecuado para el mecanismo.
2. **Medir una referencia inicial.** Cerrar el lazo en la posición actual y ordenar un desplazamiento corto. Registrar tiempo, destino, XT, X y U cuando estén disponibles. Repetir el mismo movimiento en ambos sentidos. Mantener constantes amplitud, carga, VEL y ACEL al comparar ganancias.
3. **Ajustar la respuesta proporcional.** Para una primera caracterización, usar KI y KD en cero y desactivar la ganancia variable. Partir de una KP baja apropiada para el eje y aumentarla en incrementos pequeños. Observar el retraso de X respecto de XT y el sobrepaso. Si U permanece en ±UMAX y el error crece, revisar carga, fricción y exigencia de trayectoria antes de seguir elevando ganancias.
4. **Ajustar la llegada.** Si aparece sobrepaso, ensayar una KD pequeña y comparar el asentamiento y la variación de U cerca del destino. Si el eje queda estable con error residual bajo carga, revisar ZONA y añadir KI gradualmente con IL acotado. Repetir el movimiento después de cada cambio. Holgura o fricción pueden dar resultados distintos según el sentido.
5. **Evaluar con un criterio de uso.** Definir una banda de error en cuentas y cuánto tiempo debe permanecer el eje dentro. Registrar el sobrepaso máximo, el tiempo desde la orden hasta que X permanece en esa banda, el error residual y cualquier saturación o apertura del lazo. Repetir con la carga y el recorrido previstos. El panel sondea más despacio que el PID; una gráfica del maestro puede omitir oscilaciones entre lecturas.
6. **Guardar el resultado por eje.** Copiar los valores aceptados a [config.py](../../micropython/config.py), cargarlo en el ESP32 y reiniciar. En el firmware nuevo, verificar los parámetros vigentes por FC04 o con el comando JSON `PARAMETROS`. MINPOS y MAXPOS también se leen por FC03 en 40–43. Revisar si el maestro escribe un perfil al arrancar o al restablecer el eje, pues esas escrituras cambian los valores en RAM.

Para implementar la confirmación de llegada y la puesta a cero en la aplicación, consultar la [secuencia de búsqueda de inicio](SECUENCIA_DE_INICIO.md). Los formatos de lectura y escritura están en el [protocolo](PROTOCOLO.md).
