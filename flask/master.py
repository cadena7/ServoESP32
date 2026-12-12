"""Maestro RTU. Una sola conexión para las peticiones de todos los ejes."""
import math
import struct
import threading

import os

SIM_ONLY = os.getenv('SERVO_SIM_ONLY') == '1'
if not SIM_ONLY:
    from pymodbus import ModbusException
    from pymodbus.client import ModbusSerialClient
    from serial import SerialException

import settings

# función, formato, mínimo, máximo, unidad
PARAMS = {
    "KP": (4, "f", 0, None, ""), "KI": (5, "f", 0, None, ""),
    "KD": (6, "f", 0, None, ""), "IL": (7, "f", 0, None, ""),
    "UMAX": (8, "f", 0, 65535, "PWM"),
    "ACEL": (20, "f", 1e-12, None, "cuentas/muestra²"),
    "VEL": (21, "f", 1e-12, None, "cuentas/muestra"),
    "VELSEG": (22, "f", None, None, "cuentas/muestra"),
    "RANGO": (23, "f", 0, None, "cuentas"), "MAGNITUD": (24, "f", 0, None, ""),
    "ZONA": (53, "i", 0, 2147483647, "cuentas"),
    "ERRORPARAR": (54, "i", 0, 2147483647, "cuentas"),
}
# FC04: dos registros por valor y una máscara final de tipos, palabra alta primero.
READBACK = ("KP", "KI", "KD", "IL", "UMAX", "EMAX", "HAB", "ACEL", "VEL",
            "EMIN", "VELSEG", "RANGO", "MAGNITUD", "ZONA", "ERRORPARAR", "UMIN")
SIMPLE = {"cerrar": 2, "abrir": 3, "restablecer": 30, "cancelar": 32,
          "seguir": 9, "dejar_seguir": 10}


def number(value, low, high, integer=False):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Se requiere un número finito.")
    if (low is not None and value < low) or (high is not None and value > high):
        raise ValueError("Valor fuera de rango.")
    if integer and int(value) != value:
        raise ValueError("Se requiere un entero.")
    return int(value) if integer else value


def encode(cmd, value):
    if cmd in SIMPLE:
        return [SIMPLE[cmd], 0, 0]
    if cmd in ("inicio", "inicio_legacy"):
        return [31 if cmd == "inicio_legacy" else 58, number(value, 0, 4, True), 0]
    if cmd in ("encender", "apagar"):
        return [57, 2 if cmd == "encender" else 1, 1 << (number(value, 1, 3, True) - 1)]
    if cmd == "mover":
        fn, fmt, low, high = 1, "i", -2147483648, 2147483647
    elif cmd == "manual":
        fn, fmt, low, high = 50, "i", -65535, 65535
    elif cmd in PARAMS:
        fn, fmt, low, high, _ = PARAMS[cmd]
    else:
        raise ValueError("Comando desconocido.")
    value = number(value, low, high, fmt == "i" or cmd == "UMAX")
    payload = struct.pack(">" + fmt, value)
    # Validar también el valor que recibirá MicroPython después del redondeo.
    number(struct.unpack(">" + fmt, payload)[0], low, high)
    return [fn, *struct.unpack(">HH", payload)]


def decode(registers):
    def signed(i):
        return struct.unpack(">i", struct.pack(">HH", *registers[i:i+2]))[0]
    return dict(x=signed(0), xt=signed(2), bi=signed(4), posini=signed(6),
                u=signed(8), inputs=(registers[10] >> 8) & 7, tracking=registers[10] & 1,
                has_bounds=bool(registers[10] & 16), has_parameters=bool(registers[10] & 32), protected_home=bool(registers[10] & 128), home_armed_stop=bool(registers[10] & 64),
                hab=registers[11], limits=registers[12], z=registers[13],
                zpos=signed(14), home=registers[16],
                outputs=registers[17] if len(registers) == 18 else None)


class Bus:
    def __init__(self):
        if SIM_ONLY:
            return
        self.client = ModbusSerialClient(settings.SERIAL_PORT, baudrate=settings.BAUDRATE,
                                         timeout=settings.TIMEOUT, retries=0)
        self.lock = threading.Lock()

    def exchange(self, address, words=None, *, parameters=False, register=10):
        if SIM_ONLY:
            raise OSError('Simulador exclusivo · puerto serie deshabilitado')
        with self.lock:
            try:
                if not self.client.connect():
                    raise OSError("No se pudo abrir " + settings.SERIAL_PORT)
                if words is None:
                    reply = self.client.read_holding_registers(20, count=18, device_id=address)
                    if getattr(reply, "exception_code", 0) == 2:
                        reply = self.client.read_holding_registers(20, count=17, device_id=address)
                else:
                    reply = self.client.write_registers(register, words, device_id=address)
                if reply.isError():
                    raise OSError(f"Respuesta Modbus de excepción: {reply}")
                if words is None:
                    if len(reply.registers) not in (17, 18):
                        raise OSError("Estado RTU incompleto.")
                    state = decode(reply.registers)
                    if parameters and state["has_parameters"]:
                        count = 2 * len(READBACK) + 1
                        reply = self.client.read_input_registers(0, count=count, device_id=address)
                        if reply.isError() or len(reply.registers) != count:
                            raise OSError("Lectura de parámetros RTU incompleta.")
                        raw = struct.pack(f">{count}H", *reply.registers)
                        types = reply.registers[-1]
                        state["active"] = {
                            name: struct.unpack_from(">i" if types & (1 << i) else ">f", raw, 4*i)[0]
                            for i, name in enumerate(READBACK)
                        }
                    if parameters and state["has_bounds"]:
                        reply = self.client.read_holding_registers(40, count=4, device_id=address)
                        if reply.isError() or len(reply.registers) != 4:
                            raise OSError("Lectura de destinos incompleta.")
                        state["device_bounds"] = struct.unpack(">ii", struct.pack(">4H", *reply.registers))
                        state["active"]["MINPOS"], state["active"]["MAXPOS"] = state["device_bounds"]
                    return state
                if reply.address != register or reply.count != len(words):
                    raise OSError("Confirmación RTU inesperada.")
            except (ModbusException, SerialException, OSError) as exc:
                self.client.close()
                raise OSError(f"RTU {address} · {exc}") from exc

    def block(self, address, offset, count):
        if SIM_ONLY:
            raise OSError('Simulador exclusivo · puerto serie deshabilitado')
        with self.lock:
            try:
                if not self.client.connect():
                    raise OSError("Puerto RTU no disponible")
                reply = self.client.read_input_registers(offset, count=count, device_id=address)
                if reply.isError() or len(reply.registers) != count:
                    raise OSError("Autotuning no disponible o bloque FC04 incompleto")
                return reply.registers
            except (ModbusException, SerialException, OSError) as exc:
                self.client.close()
                raise OSError(str(exc)) from exc
