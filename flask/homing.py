"""Secuencia de inicio supervisada. La captura puede usar paro local o supervisión del maestro."""
import time
from master import number

MAX = 2**31-1


class HomeSearch:
    def __init__(self, manual, values):
        self.manual = manual
        self.phase = "Esperando marca"
        self.mark = self.target = self.previous_x = None
        self.deadline = time.monotonic() + number(values.get("timeout", 60), 1, 3600)
        self.source = number(values.get("source"), 0, 4, True)
        if not manual:
            self.step = number(values.get("step"), -MAX, MAX, True)
            if not self.step:
                raise ValueError("El paso debe tener dirección y magnitud distintas de cero.")
            self.travel = number(values.get("travel"), -MAX, MAX, True)
            if not self.travel or (self.travel > 0) != (self.step > 0):
                raise ValueError("El recorrido debe ser distinto de cero y tener el mismo signo que el paso.")
            self.offset = number(values.get("offset"), -MAX, MAX, True)
            self.tolerance = number(values.get("tolerance"), 0, abs(self.step)-1, True)

    @classmethod
    def start(cls, bench, axis, values, manual):
        if manual and not isinstance(values, dict):
            values = {"source": values}
        if not isinstance(values, dict):
            raise ValueError("Faltan los parámetros de búsqueda.")
        home = cls(manual, values)
        state = bench.state(axis)
        mode = values.get("mode", "protected")
        if mode not in ("auto", "legacy", "protected"):
            raise ValueError("Modo de inicio desconocido.")
        home.protected = state["protected_home"] if mode == "auto" else mode == "protected"
        home.og = not state["protected_home"]
        if home.og and home.source not in (0, 1):
            raise ValueError("El OG usa ENT1 para buscar inicio.")
        if home.protected and home.og:
            raise ValueError("Se requiere firmware con paro local al flanco (función 58).")
        if state["limits"] & 15 or state["bi"] == 1:
            raise ValueError("Compruebe límites y cancele la búsqueda anterior.")
        if home.source == 4 and not state["z"] & 1:
            raise ValueError("El índice Z está deshabilitado.")
        bench.homes[axis] = home
        try:
            bench.write(axis, "abrir")
            bench.end_test(axis)
            bench.write(axis, "dejar_seguir")
            bench.write(axis, "cancelar")
            state = home.read_state(bench, axis)
            home.check_stopped(state)
            home.origin = state["x"]
            if not manual:
                number(0, *bench.bounds[axis], integer=True)
                home.end = home.origin + home.travel
                for position in (home.origin, home.end):
                    number(position, *bench.bounds[axis], integer=True)
            bench.write(axis, "inicio" if home.protected else "inicio_legacy", 0 if home.og else home.source)
            state = home.read_state(bench, axis)
            if not home.armed(state) or (not home.og and home.source and state["home"] != home.source):
                raise ValueError("El controlador no confirmó el armado de la captura.")
            bench.notes.pop(axis, None)
            bench.ensure_worker()
        except Exception:
            bench.abort_home(axis)
            raise
        return {"message": "Captura armada con paro local." if home.protected else "Captura Legacy armada."}

    def armed(self, state):
        return state["bi"] in (1, 2) and bool(state["home_armed_stop"]) == self.protected

    def read_state(self, bench, axis):
        # OG publica el estado después de responder a una petición RTU.
        if self.og:
            bench.state(axis)
        return bench.state(axis)

    @staticmethod
    def check_stopped(state):
        if state["hab"] & 1 or state["u"] or state["tracking"]:
            raise ValueError("El controlador no confirmó lazo abierto, seguimiento apagado y PWM cero.")

    def advance(self, bench, axis):
        if time.monotonic() >= self.deadline:
            raise ValueError("Tiempo de búsqueda agotado.")
        s = self.read_state(bench, axis)
        if s["limits"] & 15 or s["tracking"]:
            raise ValueError("Búsqueda interrumpida por límite o seguimiento.")
        if self.phase == "Confirmando cero con lazo cerrado":
            if not s["hab"] & 1 or s["bi"] or s["home_armed_stop"]:
                raise ValueError("Se perdió el cierre de lazo en el cero final.")
            if s["xt"] == 0 and abs(s["x"]) <= self.tolerance:
                bench.homes.pop(axis)
                bench.notes[axis] = f"Eje listo · marca {self.mark}, offset {self.offset}, referencia 0 y lazo cerrado."
            return
        if self.phase == "Esperando marca":
            if not self.armed(s):
                raise ValueError("Se perdió el armado de la captura.")
            if s["bi"] == 2:
                bench.write(axis, "abrir")
                self.mark = s["posini"]
                self.phase = "Verificando paro en la marca"
                return
            if self.manual:
                return
            if self.target is not None:
                if not s["hab"] & 1:
                    raise ValueError("El controlador abrió el lazo durante el recorrido.")
                if s["xt"] != self.target or abs(s["x"]-self.target) > self.tolerance:
                    return
                bench.write(axis, "abrir")
                if self.target == self.end:
                    if self.read_state(bench, axis)["bi"] == 2:
                        return
                    raise ValueError("Recorrido agotado sin detectar marca.")
            last = self.origin if self.target is None else self.target
            self.target = last + (1 if self.step > 0 else -1)*min(abs(self.step), abs(self.end-last))
            bench.write(axis, "cerrar")
            bench.write(axis, "mover", self.target)
            return
        if self.phase == "Aplicando offset":
            if not s["hab"] & 1:
                raise ValueError("Lazo abierto durante el offset.")
            if s["xt"] == self.target and abs(s["x"]-self.target) <= self.tolerance:
                bench.write(axis, "abrir")
                self.previous_x = None
                self.phase = "Verificando paro en el origen"
            return
        self.check_stopped(s)
        if self.previous_x != s["x"]:
            self.previous_x = s["x"]
            return
        if self.phase == "Verificando paro en la marca":
            if s["bi"] != 2 or s["posini"] != self.mark or not self.armed(s):
                raise ValueError("Captura inválida.")
            if self.manual:
                bench.homes.pop(axis)
                bench.notes[axis] = f"Marca en {self.mark} cuentas · eje detenido. Cancelar libera la captura."
                return
            self.target = self.mark + self.offset
            number(self.target, *bench.bounds[axis], integer=True)
            bench.write(axis, "cancelar")
            s = self.read_state(bench, axis)
            self.check_stopped(s)
            if s["bi"] or s["home_armed_stop"] or s["limits"] & 15:
                raise ValueError("El controlador no confirmó la liberación de la marca.")
            if s["x"] != self.target:
                bench.write(axis, "cerrar")
                bench.write(axis, "mover", self.target)
                self.phase = "Aplicando offset"
                return
        if abs(s["x"]-self.target) > self.tolerance:
            raise ValueError("El eje salió de tolerancia después del paro.")
        bench.write(axis, "restablecer")
        final = self.read_state(bench, axis)
        self.check_stopped(final)
        if final["x"] or (not self.og and final["xt"]) or final["bi"] or final["limits"] & 15 or final["home_armed_stop"]:
            raise ValueError("No se confirmó el cero del encoder.")
        bench.write(axis, "cerrar")
        closed = self.read_state(bench, axis)
        if not closed["hab"] & 1 or closed["limits"] & 15 or closed["tracking"] or closed["bi"]:
            raise ValueError("No se confirmó el cierre de lazo después de definir el cero.")
        bench.write(axis, "mover", 0)
        self.phase = "Confirmando cero con lazo cerrado"
