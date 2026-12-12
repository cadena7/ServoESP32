"""Ajustes de banco y generación de referencias por eje."""
import math
import struct
import random
from collections import deque
from homing import HomeSearch
import threading
import time

from master import PARAMS, encode, number
import settings

LOW, HIGH = -(2**31), 2**31-1


class Bench:
    def __init__(self, bus, axes):
        self.bus = bus
        self.tuning = None
        self.axes = dict(axes)
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.bounds = {}
        for axis in axes:
            low, high = settings.POSITION_LIMITS.get(axis, (LOW, HIGH))
            self.bounds[axis] = self.validate_bounds(low, high)
        self.sent = {axis: {} for axis in axes}
        self.tests = {}
        self.homes = {}
        self.notes = {}
        self.targets = dict.fromkeys(axes)
        self.velocities = dict.fromkeys(axes)
        self.records = {}
        self.worker = None
        self.startup_errors = {}
        self.last_search = {}

    def apply_startup(self):
        # Importación diferida: un error de sintaxis en los ajustes no impide stop.sh.
        from ajustes_ejes import AJUSTES
        from autotune.report import startup

        plan = []
        bounds = {}
        for axis in self.axes:
            params = AJUSTES.get(axis, {})
            if not isinstance(params, dict):
                raise ValueError(f"{axis}: se requiere un diccionario de ajustes")
            params = dict(params, **startup(axis,self.axes[axis]))
            low, high = self.bounds[axis]
            if params.get("MINPOS") is not None:
                low = params["MINPOS"]
            if params.get("MAXPOS") is not None:
                high = params["MAXPOS"]
            try:
                bounds[axis] = self.validate_bounds(low, high)
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"{axis} · MINPOS/MAXPOS: {exc}") from exc
            for key, value in params.items():
                if key in ("MINPOS", "MAXPOS"):
                    continue
                if key == "UMIN" and value is None:
                    continue  # Archivos de ajustes de la versión anterior.
                if key not in PARAMS:
                    raise ValueError(f"{axis}: parámetro desconocido {key}")
                if value is not None:
                    try:
                        words = encode(key, value)
                    except (ValueError, OverflowError) as exc:
                        raise ValueError(f"{axis} · {key}: {exc}") from exc
                    plan.append((axis, key, value, words))

        for axis, pair in bounds.items():
            config = AJUSTES.get(axis, {})
            explicit = settings.POSITION_LIMITS.get(axis, (None, None))
            low = config.get("MINPOS") if config.get("MINPOS") is not None else explicit[0]
            high = config.get("MAXPOS") if config.get("MAXPOS") is not None else explicit[1]
            if low is None and high is None:
                continue
            try:
                state = self.state(axis, parameters=True)
                if state.get("has_bounds"):
                    current = state["device_bounds"]
                    self.set_bounds(axis, low if low is not None else current[0],
                                    high if high is not None else current[1])
                else:
                    self.bounds[axis] = pair
            except (OSError, ValueError) as exc:
                self.startup_errors[axis] = f"Arranque incompleto en recorrido: {exc}"
        for axis, key, value, words in plan:
            if self.stopping.is_set():
                break
            if axis in self.startup_errors:
                continue
            try:
                self.bus.exchange(self.axes[axis], words)
            except OSError as exc:
                self.startup_errors[axis] = f"Arranque incompleto en {key}: {exc}"
            else:
                self.sent[axis][key] = value
                if key == "VEL":
                    self.velocities[axis] = value
        return self.startup_errors.copy()

    @staticmethod
    def validate_bounds(low, high):
        low = number(low, LOW, HIGH, True)
        high = number(high, LOW, HIGH, True)
        if low >= high:
            raise ValueError("MINPOS debe ser menor que MAXPOS.")
        return low, high

    def set_bounds(self, axis, low, high):
        pair = self.validate_bounds(low, high)
        words = struct.unpack(">4H", struct.pack(">ii", *pair))
        self.bus.exchange(self.axes[axis], list(words), register=40)
        self.sent[axis].update(MINPOS=low, MAXPOS=high)
        state = self.state(axis, parameters=True)
        if state.get("device_bounds") != pair:
            raise ValueError("El recorrido leído del ESP32 difiere del enviado.")

    def state(self, axis, *, parameters=False):
        try:
            data = self.bus.exchange(self.axes[axis], parameters=parameters)
        except OSError:
            self.targets[axis] = None
            raise
        if "device_bounds" in data:
            self.bounds[axis] = data["device_bounds"]
        if data["limits"] & 15 or not data["hab"] & 1 or data["tracking"]:
            self.targets[axis] = None
        test = self.tests.get(axis)
        home = self.homes.get(axis)
        return dict(data, last_search=self.last_search.get(axis), startup_error=self.startup_errors.get(axis), bounds=self.bounds[axis],
                    sent=self.sent[axis].copy(), target=self.targets[axis], last_vel=self.velocities[axis],
                    notice=self.notes.get(axis), home_phase=home.phase if home else None,
                    pattern=test["mode"] if test else "NORMAL",
                    capture=bool(self.records.get(axis)))

    def write(self, axis, cmd, value=None):
        if cmd == "mover":
            number(value, *self.bounds[axis], integer=True)
        if cmd in ("mover","cerrar","abrir","manual","restablecer","seguir","cancelar"):
            self.targets[axis] = None
        if cmd == "VEL":
            self.velocities[axis] = None
        self.bus.exchange(self.axes[axis], encode(cmd, value))
        if cmd == "mover":
            self.targets[axis] = value
        if cmd == "VEL":
            self.velocities[axis] = value

    def end_test(self, axis):
        test = self.tests.pop(axis, None)
        if test and test["auto_vel"]:
            self.write(axis, "VEL", self.sent[axis]["VEL"])

    def plan_test(self, axis, v):
        if axis in self.homes:
            raise ValueError("Búsqueda de inicio en curso.")
        if not isinstance(v, dict) or v.get("mode") not in ("ESCALON","ALEATORIO","SENO"):
            raise ValueError("Seleccione el ensayo.")
        amp = number(v.get("amplitude"), 1, HIGH, True)
        lo, hi = self.bounds[axis]
        if -amp < lo or amp > hi:
            raise ValueError("El recorrido ±amplitud excede MINPOS/MAXPOS.")
        period = number(v.get("interval", 10), 0.1, 86400)
        freq = number(v.get("frequency", 0.05), 0.000001, 100)
        factor = number(v.get("factor", 1), 0.000001, 100)
        phase = math.radians(number(v.get("phase", 0), -360, 360))
        self.check_motion(self.state(axis))
        auto = v.get("auto_vel", True)
        if type(auto) is not bool:
            raise ValueError("Ajuste VEL inválido.")
        auto = auto and v["mode"] == "SENO"
        speed = None
        if v["mode"] == "SENO":
            base = self.sent[axis].get("VEL")
            accel = self.sent[axis].get("ACEL")
            if base is None or accel is None:
                raise ValueError("Envíe VEL y ACEL antes del ensayo seno.")
            omega = 2*math.pi*freq*settings.SERVO_PERIOD_MS/1000
            required = amp*omega
            speed = required*factor if auto else base
            if max(required, speed) > base or amp*omega**2 > accel:
                raise ValueError("El seno supera VEL o ACEL.")
        return dict(mode=v["mode"], amp=amp, period=period, freq=freq, phase=phase,
                    auto_vel=auto, speed=speed, next=0, sign=1)

    def configure_tests(self, plans, live=False):
        if not isinstance(plans, dict) or not plans or not plans.keys() <= self.axes.keys():
            raise ValueError("Seleccione ejes habilitados.")
        prepared = {}
        for axis, values in plans.items():
            if (axis in self.tests) != live:
                raise ValueError(f"{axis}: compruebe si el ensayo está en marcha.")
            prepared[axis] = self.plan_test(axis, values)
        changed = []
        try:
            for axis, plan in prepared.items():
                old = self.tests.get(axis)
                if plan["auto_vel"] or (old and old["auto_vel"]):
                    changed.append(axis)
                    self.write(axis, "VEL", plan["speed"] if plan["auto_vel"] else self.sent[axis]["VEL"])
        except OSError:
            for axis in changed:
                self.tests.pop(axis, None)
                try:
                    self.write(axis, "VEL", self.sent[axis]["VEL"])
                except OSError as exc:
                    self.notes[axis] = f"Compruebe VEL tras error de comunicación: {exc}"
            raise
        epoch = time.monotonic()
        for axis, plan in prepared.items():
            old = self.tests.get(axis)
            plan["started"] = old["started"] if old and old["mode"] == plan["mode"] else epoch
            self.tests[axis] = plan
            self.notes.pop(axis, None)
            if plan["mode"] == "ESCALON" and not (old and old["mode"] == "ESCALON"):
                self.records[axis] = deque(maxlen=7200)
        self.ensure_worker()
        return {"message": "Ensayo actualizado." if live else "Ensayo iniciado."}

    def ensure_worker(self):
        if self.worker is None or not self.worker.is_alive():
            self.worker = threading.Thread(target=self.run, daemon=True, name="servo-banco")
            self.worker.start()

    def abort_home(self, axis):
        home = self.homes.get(axis)
        if home:
            home.phase = "Paro pendiente"
            home.retry_at = time.monotonic() + 1
            self.ensure_worker()
        errors = []
        for cmd in ("abrir", "cancelar"):
            try:
                self.write(axis, cmd)
            except OSError as exc:
                errors.append(str(exc))
        st = self.state(axis)
        if errors or st["u"] or st["hab"] & 1 or st["bi"] == 1:
            raise OSError("Paro sin confirmar. " + " ".join(errors))
        self.homes.pop(axis, None)

    def run(self):
        while not self.stopping.wait(0.10):
            for axis in self.axes:
                with self.lock:
                    if self.stopping.is_set():
                        return
                    try:
                        if axis in self.homes:
                            home = self.homes[axis]
                            if home.phase == "Paro pendiente":
                                if time.monotonic() >= home.retry_at:
                                    self.abort_home(axis)
                                    self.notes[axis] = "Secuencia interrumpida · paro confirmado."
                            else:
                                home.advance(self, axis)
                        elif axis in self.tests:
                            self.step(axis)
                    except Exception as exc:
                        msg = str(exc)
                        try:
                            if axis in self.homes:
                                if self.homes[axis].phase != "Paro pendiente":
                                    self.abort_home(axis)
                            else:
                                self.end_test(axis)
                        except Exception as stop_exc:
                            msg += f" · Compruebe el eje: {stop_exc}"
                        self.notes[axis] = msg

    @staticmethod
    def check_motion(state):
        if not state["hab"] & 1 or state["limits"] & 15 or state["tracking"] or state["bi"] == 1:
            raise ValueError("El ensayo requiere lazo cerrado, límites libres, sin seguimiento ni búsqueda.")

    def step(self, axis):
        test = self.tests[axis]
        now = time.monotonic()
        state = self.state(axis)
        self.check_motion(state)
        if test["mode"] == "ESCALON":
            self.records[axis].append((now-test["started"], state["target"], state["xt"],
                                       state["x"], state["xt"]-state["x"], state["u"]))
        if now < test["next"]:
            return
        amp, mode = test["amp"], test["mode"]
        if mode == "ESCALON":
            target = test["sign"]*amp
            test["sign"] *= -1
        elif mode == "ALEATORIO":
            target = random.randint(-amp, amp)
        else:
            angle = 2*math.pi*test["freq"]*(now-test["started"]) + test["phase"]
            target = round(amp*math.sin(angle))
        self.write(axis, "mover", target)
        test["next"] = now + (0.1 if mode == "SENO" else test["period"])

    def command(self, axis, cmd, v):
        if self.tuning and self.tuning.record['running'] and self.tuning.c['mode']=='real':
            if cmd != 'abrir':
                raise ValueError('Banco reservado para autotuning')
            self.tuning.cancel.set()
        home = self.homes.get(axis)
        if cmd == "cancelar" or (cmd == "abrir" and home):
            self.abort_home(axis)
            self.end_test(axis)
            self.notes[axis] = "Búsqueda cancelada · paro confirmado."
            return {"message": self.notes[axis]}
        if home and not (home.manual and cmd in ("mover","relativo","relativo_destino") and home.phase == "Esperando marca"):
            raise ValueError("Finalice o cancele la búsqueda antes de otra orden.")
        if cmd in ("inicio_marca", "inicio_offset"):
            if not isinstance(v, dict):
                raise ValueError("Faltan los parámetros de búsqueda.")
            offset = v.get("offset", settings.HOME_OFFSETS.get(axis)) if cmd == "inicio_offset" else 0
            if offset is None:
                raise ValueError("Indique el offset para esta búsqueda.")
            v = dict(v, offset=offset)
            cmd = "inicio_auto"
        if cmd in ("inicio", "inicio_auto"):
            result = HomeSearch.start(self, axis, v, manual=cmd=="inicio")
            if cmd == "inicio_auto":
                self.last_search[axis] = dict(modo="protected" if self.homes[axis].protected else "legacy", fuente_seleccionada=v["source"], paso_cuentas=v["step"],
                                              recorrido_maximo_cuentas=v["travel"], offset_cuentas=v["offset"],
                                              tolerancia_cuentas=v["tolerance"], tiempo_maximo_s=v.get("timeout", 60))
            return result
        if cmd == "ensayo_grupo":
            return self.configure_tests(v)
        if cmd == "seguir_con_velocidad":
            speed = encode("VELSEG", v)
            self.end_test(axis)
            self.bus.exchange(self.axes[axis], speed)
            self.sent[axis]["VELSEG"] = v
            self.write(axis, "seguir")
            return {"message": "VELSEG enviada y activación escrita por RTU."}
        if cmd in ("ensayo", "ajustar_ensayo"):
            return self.configure_tests({axis:v}, live=cmd=="ajustar_ensayo")
        if cmd == "normal":
            self.end_test(axis)
        elif cmd in ("MINPOS", "MAXPOS"):
            state = self.state(axis, parameters=True)
            low, high = state.get("device_bounds", self.bounds[axis])
            pair = self.validate_bounds(v if cmd == "MINPOS" else low, v if cmd == "MAXPOS" else high)
            self.end_test(axis)
            if state.get("has_bounds"):
                self.set_bounds(axis, *pair)
                return {"message": "Recorrido verificado en el ESP32."}
            self.bounds[axis] = pair
            return {"message": "Recorrido aplicado en Flask."}
        elif cmd == "limites":
            if not isinstance(v, dict):
                raise ValueError("Indique MINPOS y MAXPOS.")
            bounds = self.validate_bounds(v.get("min"), v.get("max"))
            self.end_test(axis)
            if self.state(axis).get("has_bounds"):
                self.set_bounds(axis, *bounds)
                return {"message": "Recorrido verificado en el ESP32."}
            self.bounds[axis] = bounds
        else:
            # Prioridad al paro incluso si la restauración de VEL falla.
            if cmd in ("abrir", "restablecer"):
                self.write(axis, cmd)
                self.end_test(axis)
            else:
                if cmd in ("mover","relativo","relativo_destino","manual","seguir","inicio","cerrar","VEL","ACEL"):
                    self.end_test(axis)
                if cmd in ("relativo","relativo_destino"):
                    delta = number(v, LOW, HIGH, True)
                    state = self.state(axis)
                    base = state["x"] if cmd == "relativo" else state["target"]
                    if base is None:
                        raise ValueError("Primero envíe un destino absoluto con lazo cerrado.")
                    v = base + delta
                    cmd = "mover"
                if home and home.manual and cmd == "mover":
                    number(v, *self.bounds[axis], integer=True)
                    state = home.read_state(self, axis)
                    if state["bi"] != 1 or not home.armed(state) or state["limits"] & 15:
                        raise ValueError("Armado o límites impiden el movimiento.")
                    if not state["hab"] & 1:
                        self.write(axis, "cerrar")
                self.write(axis, cmd, v)
            if cmd in PARAMS:
                self.sent[axis][cmd] = v
            return {"message": "Escritura confirmada por RTU."}
        return {"message": "Ajuste del maestro aplicado."}

    def shutdown(self):
        """Bloquear nuevos mandos, abrir todos y después comprobar HAB y PWM."""
        self.stopping.set()
        report = {}
        with self.lock:
            for axis in self.axes:
                try:
                    self.write(axis, "abrir")
                    report[axis] = []
                except Exception as exc:
                    report[axis] = [f"ABRE sin confirmación ({exc})"]
            for axis, errors in report.items():
                try:
                    if axis in self.homes:
                        self.abort_home(axis)
                    self.end_test(axis)
                except Exception as exc:
                    errors.append(f"restauración VEL: {exc}")
                try:
                    state = self.bus.exchange(self.axes[axis])
                    if state["hab"] & 1 or state["u"] != 0:
                        errors.append(f"HAB={state['hab']}, U={state['u']}")
                except Exception as exc:
                    errors.append(f"verificación: {exc}")
        return report
