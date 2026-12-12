"""Una sesión supervisada por banco. Solo las mejoras validadas pasan a RAM."""
from copy import deepcopy
from datetime import datetime, timezone
import math
import threading
import time

from .experiments import Physical, Simulator, KEYS
from .optimizer import Search, evaluate, PROFILES
from .report import save


def configure(raw):
    if not isinstance(raw,dict) or raw.get('mode') not in ('sim','real'):
        raise ValueError('Indique simulador o banco')
    real = raw['mode']=='real'
    c = {'mode':raw['mode']}
    for k,lo,hi in [('center',-2147483648,2147483647),('low',-2147483648,2147483647),
                    ('high',-2147483648,2147483647),('margin',1,45),('amp',10,1000000),
                    ('pwm',1,65535),('error',1,2147483647),('tol',1,100000),
                    ('budget',4,100),('minutes',1,240),('seconds',.6,9.9),
                    ('inertia',.5,5),('friction',0,500),('backlash',0,100)]:
        v = raw.get(k)
        if type(v) not in (float,int) or not lo<=v<=hi or (k not in ('seconds','inertia') and int(v)!=v):
            raise ValueError('Revise el campo '+k)
        c[k] = v if k in ('seconds','inertia') else int(v)
    for field in ('vel','acel','il','zona'):
        if field not in raw:
            continue
        v = raw[field]
        if type(v) not in (int,float) or not 0 <= v <= 3.4e38:
            raise ValueError('Revise '+field.upper())
        if field in ('vel','acel') and v < 1e-12:
            raise ValueError(field.upper()+' debe ser positiva')
        if field=='zona' and (v!=int(v) or v>2147483647):
            raise ValueError('ZONA requiere cuentas enteras')
        c[field] = int(v) if field=='zona' else v
    c['profile'] = raw.get('profile')
    if c['profile'] not in PROFILES:
        raise ValueError('Perfil inválido')
    w = raw.get('weights') or PROFILES[c['profile']]
    if (not isinstance(w,list) or len(w)!=7 or
            any(type(v) not in (float,int) or not 0<=v<=100 for v in w) or abs(sum(w)-100)>.001):
        raise ValueError('Los siete pesos deben sumar 100')
    c['weights'] = w
    for k in ('extras','trajectory','full','loads'):
        c[k] = raw.get(k) is True
    if c['loads'] and real:
        raise ValueError('El barrido de cargas solo está disponible en simulación')
    c['left'] = c['low']+math.ceil((c['center']-c['low'])*c['margin']/100)
    c['right'] = c['high']-math.ceil((c['high']-c['center'])*c['margin']/100)
    if (c['amp']<=10*c['tol'] or c['center']-c['amp']<=c['left']
            or c['center']+c['amp']>=c['right']):
        raise ValueError('Excursión fuera del margen o insuficiente para la tolerancia')
    if real and not all(raw.get(k) is True for k in ('clear','limits','encoder','estop','attend','stable','free')):
        raise ValueError('Confirme todas las condiciones físicas')
    return c


def prepare(bench,axis,c):
    rig = Physical(bench,axis) if c['mode']=='real' else Simulator(c)
    b = rig.base
    if (not all(math.isfinite(b[k]) for k in KEYS) or b['KP']<=0 or b['VEL']<=0 or b['ACEL']<=0 or
            int(b['ZONA']) != b['ZONA'] or
            c['pwm']>b['UMAX'] or c['error']>b['ERRORPARAR']):
        raise ValueError('Revise PID, PWM y ERRORPARAR. No se permite ampliar las protecciones.')
    if c['mode']=='real':
        if (abs(rig.start-c['center'])>c['tol'] or c['low']<b['MINPOS'] or c['high']>b['MAXPOS']
                or abs(c['center'])+c['amp']>16777215):
            raise ValueError('Revise centro, límites y resolución de posición del ESP32')
    for k,limit in [('VEL',b['VEL']),('ACEL',b['ACEL']),('IL',2*b['IL']),
                    ('ZONA',max(c['tol'],b['ZONA']))]:
        if c.get(k.lower(),b[k])>limit:
            raise ValueError(f'{k} supera el máximo permitido para este ensayo ({limit:g})')
    if c['amp']/c.get('vel',b['VEL'])*.01+.2>=c['seconds']:
        raise ValueError('Ventana insuficiente incluso a velocidad máxima')
    return rig


def apply(b,s,restore,finishing=False):
    r = s.record
    if restore != r['applied']:
        raise ValueError('El estado de aplicación cambió')
    if s.c['mode']!='real' or (r['running'] and not finishing) or not r['approved']:
        raise ValueError('Se requiere validación física')
    original = {k:r['original'][k] for k in KEYS}
    proposal = dict(r['best']['params'],UMAX=s.c['pwm'],ERRORPARAR=s.c['error'])
    previous,target = (proposal,original) if restore else (original,proposal)
    rig = Physical(b,s.axis)
    def matches(values,expected):
        return all(math.isclose(values[k],v,rel_tol=1e-6) for k,v in expected.items())
    fixed = {k:v for k,v in r['original'].items() if k not in KEYS and k!='UMIN'}
    if not matches(rig.base,dict(previous,**fixed)) or abs(rig.start-s.c['center'])>s.c['tol']:
        raise ValueError('La posición o los ajustes cambiaron. Repita la verificación.')
    def write(values):
        for k,v in values.items():
            b.write(s.axis,k,v)
        confirmed = rig.inspect()['active']
        if not matches(confirmed,values):
            raise ValueError('No se confirmó la escritura')
        r['confirmed'] = {k:confirmed[k] for k in KEYS}
        b.sent[s.axis].update(values)
        b.velocities[s.axis] = values['VEL']
    try:
        if finishing:
            s.check()
        write(target)
        if finishing:
            s.check()
    except Exception:
        write(previous)
        raise
    r['applied'] = not restore
    if restore and r.get('saved'):
        save(s.axis,b.axes[s.axis],original)
        r['saved'] = False


class Session:
    def __init__(self,bench,axis,c,rig):
        self.b,self.axis,self.c,self.rig = bench,axis,c,rig
        self.cancel = threading.Event()
        self.zero_requested = False
        self.pause = threading.Event()
        self.started = self.seen = time.monotonic()
        self.start = c['center']
        self.params = {k:rig.base[k] for k in KEYS}
        self.parent = None
        self.params.update(RANGO=0,MAGNITUD=0,UMAX=c['pwm'],ERRORPARAR=c['error'],ZONA=int(rig.base['ZONA']))
        for k in ('VEL','ACEL','IL','ZONA'):
            self.params[k] = c.get(k.lower(),self.params[k])
        self.record = dict(started_utc=datetime.now(timezone.utc).isoformat(),config=c,original=rig.base,history=[],validation=[],traces={},
                           phase='Preparación',running=True,approved=False,applied=False,
                           reason='',iteration=0,discarded=0,elapsed=0)
        self.lock = threading.Lock()

    def second_stage(self):
        r = self.record
        if self.parent or r['running'] or not r['approved'] or (self.c['mode']=='real' and not r['applied']):
            raise ValueError('Se requiere un PID puro validado')
        c = dict(self.c,cgain=True,extras=False,trajectory=False)
        # La etapa CGAIN parte de los parámetros ya validados, incluso si bajó VEL.
        for k in ('VEL','ACEL','IL','ZONA'):
            c[k.lower()] = r['best']['params'][k]
        rig = prepare(self.b,self.axis,c)
        expected = self.rig.base.copy()
        if c['mode']=='real':
            expected.update(r['confirmed'])
            expected['UMIN'] = -expected['UMAX']
        if rig.base != expected:
            raise ValueError('Los ajustes cambiaron desde la validación del PID')
        child = Session(self.b,self.axis,c,rig)
        child.parent = self
        child.params = r['best']['params'].copy()
        return child

    def snapshot(self,full=False):
        with self.lock:
            r = self.record
            if full:
                data = deepcopy(r)
                if self.parent:
                    data['pure_pid'] = self.parent.snapshot(True)
                return data
            d = {k:v for k,v in r.items() if k not in ('history','traces')}
            d['scores'] = [h['score'] for h in r['history']]
            d['traces'] = {k:v for k,v in r['traces'].items() if k in ('base','latest','winner','reference')}
            return deepcopy(d)

    def check(self):
        now = time.monotonic()
        if self.cancel.is_set() or self.b.stopping.is_set():
            raise ValueError('Cancelado por el operador')
        if self.c['mode']=='real' and now-self.seen>3:
            raise ValueError('Se perdió la supervisión del panel')
        if now-self.started>self.c['minutes']*60:
            raise ValueError('Tiempo total agotado')

    def batch(self,p,scale,label,phase):
        c = self.c
        a = round(scale*c['amp'])
        rows = []
        for j,offset in enumerate((a,0,-a,0)):
            self.check()
            while self.pause.is_set():
                self.record['phase'] = 'En pausa · sin par'
                self.check()
                time.sleep(.1)
            goal = c['center']+offset
            self.record.update(phase=phase,goal=goal,stroke=j+1,current=p)
            full = c['full'] or (j==0 and (label=='base' or label.startswith(('winner','reference'))))
            row,trace = self.rig.move(c,p,self.start,goal,self.check,full)
            self.start = goal
            rows.append(row)
            if trace:
                with self.lock:
                    self.record['traces'][f'{label}-{j}'] = trace
                    if not j:
                        self.record['traces']['latest'] = trace
                        if label=='base' or label.startswith(('winner','reference')):
                            self.record['traces'][label.rstrip('0123456789.')] = trace
        score,risk = evaluate(rows,c)
        return dict(label=label,params=p,rows=rows,score=score,risk=risk)

    def optimize(self):
        c,r = self.c,self.record
        search = Search(self.params,c,il_limit=2*self.rig.base['IL'])
        r['baseline'] = self.params.copy()
        r['characterization'] = self.batch(self.params,.25,'probe','Caracterización ±25 %')
        if r['characterization']['risk']>=1:
            raise ValueError('Caracterización fuera de márgenes')
        best = self.batch(self.params,1,'base','Medición original')
        if best['risk']>=1:
            raise ValueError('El PID de referencia no cumple los márgenes')
        r['history'].append(best)
        r['best'] = best
        search.add(self.params,best['score'],best['risk'])
        stale = 0
        for i in range(1,c['budget']+1):
            self.check()
            phase,p = search.propose(best['params'],i)
            if not p:
                r['reason'] = 'Sin más candidatos admisibles'
                break
            r.update(iteration=i,candidate=p)
            trial = self.batch(p,1,str(i),phase)
            search.add(p,trial['score'],trial['risk'])
            r['history'].append(trial)
            if trial['risk']>=1:
                r['discarded'] += 1
            stale += 1
            if trial['risk']<1 and trial['score']<best['score']:
                if trial['score']<.99*best['score']:
                    stale = 0
                best = r['best'] = trial
            r['eta'] = round((time.monotonic()-self.started)/(i+2)*(c['budget']-i+4))
            if stale>=5 and i>=max(6,.65*c['budget']):
                r['reason'] = 'Mejora inferior al 1 % en cinco rondas'
                break
        scenarios = [(.55,1.),(.8,1.)]
        if c['loads']:
            scenarios.extend([(.65,.8),(.75,1.2)])
        for scale,load in scenarios:
            if isinstance(self.rig,Simulator):
                self.rig.load = load
            reference = self.batch(self.params,scale,'reference'+str(scale),'Validación original')
            winner = self.batch(best['params'],scale,'winner'+str(scale),'Validación propuesta')
            r['validation'].append(dict(original=reference,proposal=winner,scale=scale,load=load))
        r['approved'] = best['score']<.99*r['history'][0]['score'] and all(
            max(v['original']['risk'],v['proposal']['risk'])<1 and
            v['proposal']['score']<.99*v['original']['score'] for v in r['validation'])
        r['phase'] = 'Mejora validada' if r['approved'] else (
            'Conservar PID puro' if self.parent else 'Conservar ajuste original')

    def request_stop(self):
        """El botón explícito cancela también el origen. Un fallo automático lo conserva."""
        self.zero_requested = True
        self.cancel.set()
        self.record.update(phase='Parando y verificando',approved=False)
        if self.c['mode']=='real':
            with self.rig.launch:
                self.b.write(self.axis,'abrir')

    def stopped_state(self):
        state = self.rig.bus.exchange(self.rig.addr,parameters=True)
        if state['hab'] & 1 or state['u'] != 0 or state['tracking']:
            raise ValueError('Lazo o mando activo')
        return state

    def reset_after_stop(self):
        b,r = self.b,self.record
        if self.c['mode']=='sim':
            self.rig.g.stop()
            self.rig.e.restablece()
            self.rig.x = self.rig.shaft = self.rig.v = 0
            r.update(phase='Simulación cancelada',reason='Simulador a cero. Sin escritura en el ESP32.')
            return
        b.write(self.axis,'abrir')
        state = self.stopped_state()
        r['output_off'] = True
        original = (self.parent or self).record['original']
        # El supervisor ya restauró el tramo. En CGAIN hay que recuperar además
        # el ajuste anterior al PID puro, sin mover el mecanismo al centro.
        for key in KEYS:
            if state['active'][key] != original[key]:
                b.write(self.axis,key,original[key])
        state = self.stopped_state()
        if state['active'] != original:
            raise ValueError('No se confirmó la configuración previa')
        b.sent[self.axis].update({k:original[k] for k in KEYS})
        b.velocities[self.axis] = original['VEL']
        r['restored'] = True
        last = state['x']
        stable = 0
        for _ in range(20):
            time.sleep(.1)
            x = self.stopped_state()['x']
            stable = stable+1 if x==last else 0
            last = x
            if stable>=3:
                break
        else:
            raise ValueError('El encoder sigue cambiando. No se reinició el contador')
        r['position_before_zero'] = last
        b.write(self.axis,'restablecer')
        b.last_search.pop(self.axis,None)
        for _ in range(2):
            time.sleep(.1)
            state = self.stopped_state()
            if state['x'] or state['xt'] or state['active']!=original:
                raise ValueError('No se confirmaron X, XT y los ajustes originales')
        r.update(phase='Paro verificado',zeroed=True,
                 reason='Lazo abierto · PWM 0 · X y XT 0 · ajustes previos en RAM. Revisa el origen y los límites antes de mover.')
        b.notes[self.axis] = r['reason']

    def run(self):
        try:
            self.optimize()
            self.check()
            if self.c['mode']=='real' and self.record['approved']:
                with self.b.lock:
                    apply(self.b,self,False,finishing=True)
                    self.record['phase'] = 'CGAIN en RAM' if self.parent else 'PID puro en RAM'
        except Exception as exc:
            self.record.update(phase='Interrumpido',reason=str(exc),approved=False)
            if self.c['mode']=='real' and not self.zero_requested:
                try:
                    self.rig.send([0,0])
                    if self.rig.inspect()['active']!=self.rig.base:
                        raise ValueError('Parámetros distintos')
                except Exception as stop:
                    self.record['reason'] += ' · PARO O RESTAURACIÓN SIN CONFIRMAR: '+str(stop)
        finally:
            with self.b.lock:
                if self.zero_requested:
                    self.record.update(approved=False,applied=False,cancelled=True)
                    try:
                        self.reset_after_stop()
                    except Exception as exc:
                        self.record.update(phase='Paro sin verificar por completo',
                            reason='Comprueba el paro físico, el origen y los parámetros. '+str(exc))
                self.record.update(running=False,elapsed=round(time.monotonic()-self.started),eta=0)
