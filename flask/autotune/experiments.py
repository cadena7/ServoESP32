"""Mismo núcleo de MicroPython en el simulador. El modo real usa solo RTU."""
import importlib.util
import math
from pathlib import Path
import secrets
import struct
import time
import threading
import sys

from .optimizer import METRICS

ROOT = Path(__file__).resolve().parents[2]/'micropython'


def load(name):
    spec = importlib.util.spec_from_file_location('servo_'+name, ROOT/(name+'.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = load('autotune_guard')
KEYS = guard.KEYS
FAULT = {3:'Cancelado',4:'Sin latido RTU',5:'Ciclo de control tardío',
         6:'Límite de recorrido',7:'Error de seguimiento o lazo abierto',
         8:'Atasco o saturación',9:'Sentido inverso',10:'Oscilación',
         11:'Destino fuera de tolerancia al vencer el plazo',12:'Tiempo agotado'}


def packet(c, p, origin, target):
    return (secrets.randbelow(65535)+1,origin,c['left'],c['right'],target,
            round(c['seconds']*1000),c['tol'],p['KP'],p['KI'],p['KD'],p['IL'],
            p['VEL'],p['ACEL'],c['pwm'],c['error'],p['ZONA'],p['RANGO'],p['MAGNITUD'])


def result(code, values, data, origin, goal):
    if code != 2:
        raise ValueError(FAULT.get(code,'Ensayo interrumpido'))
    return dict(zip(METRICS,values),distance=abs(goal-origin),start=origin,goal=goal),data


class Simulator:
    def __init__(self,c):
        # control.py importa limits como en la raíz del ESP32.
        sys.path.insert(0,str(ROOT))
        try:
            self.e = e = load('control').Eje(None)
        finally:
            sys.path.remove(str(ROOT))
        self.ms = 0
        self.g = e.guard = guard.Guard(e, lambda:self.ms)
        self.x = self.shaft = c['center']
        self.v = 0.
        self.load = 1.
        e.fn_lee_sensor = lambda:round(self.x)
        e.fn_actuador = lambda u:u
        e.cg.rango = 0
        e.tr.ErrorMinimo = 1
        self.base = dict(KP=65.,KI=.8,KD=90.,IL=2000.,ZONA=0,VEL=5.,ACEL=.16,
                         UMAX=16000,ERRORPARAR=350,RANGO=0,MAGNITUD=0)
        guard.set_values(e,tuple(self.base[k] for k in KEYS))
        e.abre_lazo()

    def move(self,c,p,start,goal,check,full):
        g,e = self.g,self.e
        g.start(packet(c,p,start,goal))
        try:
            while g.running:
                check()
                self.ms += 10
                g.pulse(g.token)
                e.ejec_control()
                u = e.pid1.U
                force = math.copysign(max(0,abs(u)-c['friction']),u)
                self.v += (.0015*force-.22*self.v)/(c['inertia']*self.load)
                self.shaft += self.v
                gap = c['backlash']/2
                self.x = min(self.shaft+gap,max(self.shaft-gap,self.x))
            rows = [[t,x,g.origin+r/1000,u] for t,x,r,u in
                    zip(*(g.data[i:g.n*4:4] for i in range(4)))]
            return result(g.code,g.summary() if g.code==2 else (),rows,g.origin,goal)
        finally:
            g.stop()


class Physical:
    def __init__(self,bench,axis):
        self.launch = threading.Lock()
        self.b,self.axis = bench,axis
        self.bus,self.addr = bench.bus,bench.axes[axis]
        state = self.inspect()
        self.base = state['active']
        if not all(math.isfinite(v) for v in self.base.values()):
            raise ValueError('Parámetros no finitos')
        self.start = state['x']

    def inspect(self):
        s = self.bus.exchange(self.addr,parameters=True)
        if (not s.get('device_bounds') or not s.get('active') or s['hab']&1
                or s['u'] or s['tracking'] or s['limits'] or s['bi']):
            raise ValueError('Se requiere eje compatible, libre, lazo abierto y PWM cero.')
        if self.status()[1] == 1:
            raise ValueError('El supervisor ya está ocupado')
        return s

    def status(self):
        magic,version,token,code,n,fault = self.bus.block(self.addr,100,6)
        if (magic,version)==(guard.MAGIC,guard.VERSION) and fault==2:
            raise ValueError('Autotuning habilitado. Configura ambos fines de carrera en LIMIT_INPUT_ROLES para iniciar movimientos.')
        if (magic,version)!=(guard.MAGIC,guard.VERSION) or fault:
            raise ValueError('Firmware sin protección compatible o con fallo.')
        return token,code,n

    def send(self,words):
        self.bus.exchange(self.addr,words,register=100)

    def move(self,c,p,start,goal,check,full):
        if self.inspect()['active']!=self.base:
            raise ValueError('Los parámetros cambiaron entre tramos')
        args = packet(c,p,start,goal)
        token = args[0]
        check()
        try:
            # Evitar que un inicio pendiente se envíe después de ABRE.
            with self.launch:
                check()
                self.send(list(struct.unpack('>36H',struct.pack(guard.FORMAT,*args))))
            until = time.monotonic()+c['seconds']+1
            while True:
                check()
                ident,code,n = self.status()
                if ident != token or time.monotonic()>until:
                    raise ValueError('Sesión o plazo RTU inválido')
                if code!=1:
                    break
                check()
                self.send([1,token])
                time.sleep(.08)
            if code!=2 or not 1<=n<=1000:
                raise ValueError(FAULT.get(code,'Captura inválida'))
        except Exception:
            self.send([0,token])
            raise
        state = self.inspect()
        if state['active'] != self.base or abs(state['x']-goal)>c['tol']:
            raise ValueError('No se confirmó restauración o posición final')
        values = struct.unpack('>13f',struct.pack('>26H',*self.bus.block(self.addr,110,26)))
        rows = []
        for i in range(0,n if full else 1,12):
            check()
            size = 8*min(12,n-i) if full else 8
            raw = self.bus.block(self.addr,200+i*8,size)
            for t,x,r,u in struct.iter_unpack('>iiii',struct.pack(f'>{size}H',*raw)):
                if not rows:
                    origin = x
                rows.append([t,x,origin+r/1000,u])
        if self.status() != (token,2,n) or not all(map(math.isfinite,values)):
            raise ValueError('Captura inconsistente')
        return result(code,values,rows if full else [],origin,goal)
