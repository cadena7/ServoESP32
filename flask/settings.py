"""Configuración local del maestro. Reiniciar el servicio al editar."""
SERIAL_PORT = "/dev/ttyUSB0"  # macOS: /dev/cu.usbserial-...
BAUDRATE = 9600
TIMEOUT = 0.35  # segundos por transacción RTU
PORT = 5050
POLL_MS = 500  # pausa por eje entre lecturas, después de recibir respuesta

# Ajustes de arranque (PID, velocidades, etc.): editar ajustes_ejes.py.
# Una fila por eje habilitado. La dirección debe coincidir con MODBUS_ADDRESS.
AXES = {
    "X": 22,
    "Y": 23,
    # "Z": 25,
    # "W": 26,
}

# Puerto serie real del adaptador (copiar una ruta completa, sin asteriscos).
# Pi de Noche de las Estrellas: /dev/ttyS0, X=22, Y=23, 9600 8N1.
# Pi, UART por GPIO con transceptor RS485: /dev/serial0 (alias primario);
# /dev/ttyS0, /dev/ttyAMA0 u otro ttyAMA según modelo y configuración.
# Verificar el destino de /dev/serial0, especialmente en Pi 5. /dev/serial1
# puede existir como alias secundario. Desactivar consola serie en ese UART.
# Pi, USB–RS485: /dev/ttyUSB0, /dev/ttyUSB1, /dev/ttyACM0, etc.
# Linux: /dev/serial/by-id/... identifica adaptador; by-path/... su conexión.
# Mac, USB–RS485: /dev/cu.usbserial-..., /dev/cu.SLAB_USBtoUART,
# /dev/cu.wchusbserial... o /dev/cu.usbmodem... según chip y controlador.
# Enumerar en ambos sistemas: .venv/bin/python -m serial.tools.list_ports -v
# GPIO UART usa un transceptor con dirección automática o controlado por el SO.

# Valores base si se omite MINPOS o MAXPOS en ajustes_ejes.py. Los cambios del panel se guardan en RAM del ESP32. Ejemplo: {"X": (-5000, 5000), "Y": (-2000, 2000)}
POSITION_LIMITS = {}
SERVO_PERIOD_MS = 10  # Debe coincidir con CONTROL_PERIOD_MS del firmware.

# Cuentas desde la marca capturada hasta el cero de trabajo, con signo.
# None deja el campo vacío para introducirlo en el panel. Ejemplo: "X": -120 retira 120
# cuentas en sentido negativo. Reiniciar Flask después de editar.
HOME_OFFSETS = {"X": None, "Y": None, "Z": None, "W": None}
