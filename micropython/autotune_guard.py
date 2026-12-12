"""Ensayo de un único movimiento. Tiempo en ms, posición en cuentas."""
import array
import math
import time

KEYS = ('KP','KI','KD','IL','ZONA','VEL','ACEL','UMAX','ERRORPARAR','RANGO','MAGNITUD')
FORMAT = '>iiiiiiiffffffiiiff'
VERSION = 2
MAGIC = 0x4154
WATCHDOG = 750


def elapsed(a, b):
    return time.ticks_diff(a, b) if hasattr(time, 'ticks_diff') else a - b


def read_values(e):
    p = e.pid1
    return (p.kp,p.ki,p.kd,p.il,e.zonaMuerta,e.tr.VelDeseada,
            e.tr.AcelDeseada,p.UMax,e.errorMaxParar,e.cg.rango,e.cg.magnitud)


def set_values(e, values):
    p = e.pid1
    (p.kp,p.ki,p.kd,p.il,e.zonaMuerta,e.tr.VelDeseada,
     e.tr.AcelDeseada,p.UMax,e.errorMaxParar,e.cg.rango,e.cg.magnitud) = values


class Guard:
    def __init__(self, eje, clock=None):
        self.e = eje
        self.clock = clock or time.ticks_ms
        self.running = False
        self.code = self.n = self.token = 0
        self.data = array.array('i', (0 for _ in range(4000)))

    def start(self, args):
        e = self.e
        token, origin, low, high, goal, duration, tol, kp,ki,kd,il,vel,acc,pwm,err,zone,span,gain = args
        old = read_values(e)
        x = e.lee_sensor()
        if (self.running or e.busy or e.modo or e.pinInicio.edo or e.estado_limites()
                or e.pid1.Hab & 1 or e.pid1.U or not 0 < token < 65536
                or not e.destinations[0] <= low < x < high <= e.destinations[1]
                or not low < goal < high or abs(x-origin) > tol
                or not 1 <= tol < abs(goal-x) or not 600 <= duration <= 9900
                or not ((span == gain == 0) or
                        (1 <= span <= min(err,1000000) and 0 < gain <= 1))
                or not 0 < pwm <= old[7] or not 0 < err <= old[8]
                or not 0 < vel <= old[5]*1.000001 or not 0 < acc <= old[6]*1.000001
                or not 0 <= zone <= max(tol,old[4]) or not 0 < kp or not all(math.isfinite(v) and 0 <= v <= 2*b
                                           for v,b in zip((kp,ki,kd,il),old))):
            raise ValueError('Ensayo fuera de condiciones')
        self.old = old
        self.cap = pwm
        self.token,self.low,self.high,self.goal = token,low,high,goal
        self.duration,self.tol,self.origin = duration,tol,x
        self.n = self.sat = self.stall = self.turns = self.sign = 0
        self.last = x
        self.previous_peak = self.peak = self.growing = 0
        self.code = 1
        e.busy = True
        try:
            self.running = True
            set_values(e,(kp,ki,kd,il,zone,vel,acc,pwm,err,span,gain))
            e.cierra_lazo()
            e.mueve(goal)
            self.begin = self.beat = self.previous = self.clock()
        except Exception:
            self.stop(3)
            raise
        finally:
            e.busy = False

    def stop(self, code=3):
        if self.running:
            # No dejar un ciclo sin supervisión entre la desactivación y ABRE.
            self.e.busy = True
            try:
                self.running = False
                self.code = code
                self.e.abre_lazo()
                set_values(self.e,self.old)
            finally:
                self.e.busy = False

    def pulse(self, token):
        if token != self.token:
            raise ValueError('Sesión inválida')
        now = self.clock()
        if self.running and elapsed(now,self.beat) >= WATCHDOG:
            self.stop(4)
        self.beat = now

    def before(self):
        now = self.clock()
        e = self.e
        if elapsed(now,self.beat) >= WATCHDOG:
            self.stop(4)
        elif elapsed(now,self.previous) > 50:
            self.stop(5)
        elif not self.low < e.lee_sensor() < self.high or e.estado_limites():
            self.stop(6)
        elif not e.pid1.Hab & 1:
            self.stop(7)
        elif elapsed(now,self.begin) > self.duration + 40:
            self.stop(12)
        self.previous = now
        return self.running

    def after(self):
        e = self.e
        x,u = e.pos,e.pid1.U
        t = elapsed(self.previous,self.begin)
        if not e.pid1.Hab & 1 or e.estado_limites() or not self.low < x < self.high:
            self.stop(7)
            return
        i = 4*self.n
        self.data[i] = t
        self.data[i+1] = x
        self.data[i+2] = round((e.tr.Posicion-self.origin)*1000)
        self.data[i+3] = u
        self.n += 1
        self.sat = self.sat+1 if abs(u) >= e.pid1.UMax else 0
        delta = self.goal-x
        self.stall = self.stall+1 if x == self.last and u and abs(delta)>self.tol else 0
        self.last = x
        if abs(delta)>self.tol:
            sign = 1 if delta>0 else -1
            if sign != self.sign:
                if self.turns >= 2:
                    self.growing = self.growing+1 if self.peak > self.previous_peak*1.2 else 0
                self.previous_peak,self.peak = self.peak,0
                self.turns += 1
                self.sign = sign
            self.peak = max(self.peak,abs(delta))
        if self.sat >= 20 or self.stall >= 40:
            self.stop(8)
        elif (x-self.origin)*(self.goal-self.origin)<0 and abs(x-self.origin)>self.tol:
            self.stop(9)
        elif self.turns >= 6 or self.growing >= 2:
            self.stop(10)
        elif t >= self.duration or self.n >= 1000:
            self.stop(2 if t >= self.duration and e.tr.Posicion == self.goal
                      and abs(delta)<=self.tol else 11)

    def summary(self):
        """Se calcula con el motor ya parado, fuera del temporizador."""
        iae = itae = sq = effort = change = overshoot = saturated = 0
        last = prev = outside = first = tail = tail2 = count = peak = 0
        direction = 1 if self.goal > self.origin else -1
        for i in range(0,4*self.n,4):
            t,x,ref,u = self.data[i:i+4]
            dt = (t-last)/1000
            err = abs((x-self.origin)-ref/1000)
            peak = max(peak,err)
            iae += err*dt
            itae += err*dt*t/1000
            sq += err*err*dt
            effort += abs(u)*dt
            change += abs(u-prev)
            overshoot = max(overshoot,(x-self.goal)*direction)
            saturated += int(abs(u)>=self.cap)
            if abs(x-self.origin)>self.tol and not first:
                first = t
            if abs(x-self.goal)>self.tol:
                outside = t
            if t >= self.duration-250:
                tail += x-self.goal
                tail2 += (x-self.goal)**2
                count += 1
            last,prev = t,u
        # Primer instante dentro de la banda después de la última salida.
        if outside:
            for i in range(0,4*self.n,4):
                if self.data[i]>outside:
                    outside = self.data[i]
                    break
        secs = last/1000
        return (iae,itae,math.sqrt(sq/secs),overshoot,outside/1000,
                abs(x-self.goal),math.sqrt(max(0,tail2/count-(tail/count)**2)),
                effort/secs,change/self.n,saturated/self.n,first/1000,peak,secs)
