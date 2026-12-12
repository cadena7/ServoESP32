# Puertos serie del maestro

La Raspberry Pi de Noche de las Estrellas ejecutaba `python app0.py /dev/ttyS0 9600` con direcciones X=22 e Y=23. Para repetir ese cableado con el maestro Flask, seleccionar en settings.py:

```python
SERIAL_PORT = "/dev/ttyS0"
BAUDRATE = 9600
AXES = {"X": 22, "Y": 23}
```

| Equipo y conexión | Ejemplos de SERIAL_PORT |
| --- | --- |
| Raspberry Pi, UART con transceptor RS485 | /dev/serial0, /dev/ttyS0, /dev/ttyAMA0. Otros ttyAMA dependen de la placa y de los UART habilitados. /dev/serial1 puede existir como alias secundario. |
| Raspberry Pi, adaptador USB–RS485 | /dev/ttyUSB0, /dev/ttyUSB1, /dev/ttyACM0 |
| Linux, identificación persistente | Ruta completa dentro de /dev/serial/by-id o de /dev/serial/by-path |
| Mac, adaptador USB–RS485 | /dev/cu.usbserial-…, /dev/cu.SLAB_USBtoUART, /dev/cu.wchusbserial…, /dev/cu.usbmodem… |

Desde el directorio del maestro, ejecutar `.venv/bin/python -m serial.tools.list_ports -v`. En la Pi, consultar también `ls -l /dev/serial0 /dev/serial1` para identificar los alias presentes. Copiar el nombre completo que muestre el sistema. Si se usa UART en el conector GPIO, comprobar el modelo de Pi, el UART habilitado, la consola serie y la dirección del transceptor RS485. El puerto de programación del ESP32 corresponde a otro protocolo si el firmware usa esa UART para JSON.

El maestro y todos los ejes deben coincidir en baudios y formato (9600 8N1 de fábrica). Cada eje requiere una dirección distinta. Detener el maestro de la demo antes de abrir el mismo bus desde Flask.
