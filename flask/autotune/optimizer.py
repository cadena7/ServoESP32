"""Proceso gaussiano con región local y restricciones experimentales."""
import numpy as np

METRICS = 'iae itae rmse overshoot settling final vibration pwm variation saturation delay peak seconds'.split()
PROFILES = {
    'precision': [25,20,15,20,10,5,5],
    'equilibrado': [25,15,25,10,10,10,5],
    'rapido': [20,10,45,10,5,5,5],
    'conservador': [15,30,10,10,20,5,10],
}


def evaluate(rows, cfg):
    scores, risks = [], []
    for r in rows:
        t, a, tol = r['seconds'], r['distance'], cfg['tol']
        features = [2*r['itae']/(a*t*t), r['overshoot']/a, r['settling']/t,
                    r['final']/tol, r['vibration']/tol, r['pwm']/cfg['pwm'],
                    r['variation']/cfg['pwm']]
        scores.append(sum(w*x for w,x in zip(cfg['weights'], features))/100)
        risks.append(max(r['peak']/cfg['error'],r['saturation']/.12,
                         r['overshoot']/max(tol,a*.12), (r['settling']+.2)/t))
    return .65*sum(scores)/len(scores)+.35*max(scores), max(risks)


class Search:
    def __init__(self, base, cfg, il_limit=None):
        self.il_limit = il_limit
        self.base, self.cfg = base, cfg
        self.keys = ['KP','KD','KI']
        if cfg.get('extras'):
            self.keys.extend(['IL','ZONA'])
        if cfg.get('trajectory'):
            self.keys.extend(['VEL','ACEL'])
        if cfg.get('cgain'):
            self.keys = ['RANGO','MAGNITUD']
            self.span = min(cfg['amp'],cfg['error'],1000000)
        self.rng = np.random.default_rng(32)
        self.samples = []

    def vector(self, params):
        if self.cfg.get('cgain'):
            # Con magnitud nula cualquier rango describe el mismo PID puro.
            gain = params['MAGNITUD']
            return np.array([gain*params['RANGO']/self.span,gain])
        return np.array([(params[k]-self.base[k])/max(self.base[k],1e-12)
                         if k != 'ZONA' else (params[k]-self.base[k])/self.cfg['tol']
                         for k in self.keys])

    def add(self, params, score, risk):
        self.samples.append((self.vector(params),score,risk))

    def propose(self, best, step):
        fraction = step / self.cfg['budget']
        if self.cfg.get('cgain'):
            phase,keys = 'Ganancia variable',self.keys
        elif fraction <= .3:
            phase, keys = 'Dinámica', ['KP','KD']
        elif fraction <= .55 and self.base['KI']:
            phase, keys = 'Precisión final', ['KI','IL','ZONA']
        else:
            phase, keys = 'Refinamiento conjunto', self.keys
        candidates = []
        for _ in range(320):
            p = best.copy()
            for k in self.keys:
                if k not in keys:
                    continue
                b = self.base[k]
                if k == 'RANGO':
                    p[k] = int(self.rng.integers(1,self.span+1))
                elif k == 'MAGNITUD':
                    ceiling = min(1.,.15+best[k])
                    p[k] = float(np.float32(self.rng.uniform(.01,ceiling)))
                elif k == 'ZONA':
                    p[k] = int(self.rng.integers(0,self.cfg['tol']+1))
                else:
                    hi = 1 if k in ('VEL','ACEL') else 1.6
                    upper = min(hi*b,self.il_limit) if k=='IL' and self.il_limit is not None else hi*b
                    p[k] = float(np.float32(np.clip(best[k]+b*self.rng.normal(0,.14),.55*b,upper)))
            candidates.append(p)
        x,y,r = map(np.array,zip(*self.samples))
        z = np.array([self.vector(p) for p in candidates])

        def kernel(a,b):
            return np.exp(-np.sum((a[:,None]-b[None,:])**2,axis=2)/.24)

        k = kernel(z,x)
        chol = np.linalg.cholesky(kernel(x,x)+np.eye(len(x))*.003)
        v = np.linalg.solve(chol,k.T)
        sigma = np.sqrt(np.maximum(0,1-(v*v).sum(axis=0)))
        def predict(values):
            return values.mean()+v.T@np.linalg.solve(chol,values-values.mean())
        # Cota heurística de riesgo, además de las restricciones físicas locales.
        valid = (predict(r)+.35*sigma < 1) & (k.max(axis=1)<.99999)
        if not valid.any():
            return phase,None
        cost = predict(y)-1.4*max(y.std(),.08*y.mean())*sigma
        return phase,candidates[int(np.argmin(np.where(valid,cost,np.inf)))]
