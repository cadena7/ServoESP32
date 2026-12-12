"""Archivos locales de sesión y ajustes aceptados por el operador."""
import csv
import io
import json
import os
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parents[1]/'autotune_local'


def save(axis,address,params):
    DIRECTORY.mkdir(exist_ok=True)
    path = DIRECTORY/f'{axis}-{address}.json'
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(params,indent=2,allow_nan=False)+'\n')
    os.replace(tmp,path)


def startup(axis,address):
    path = DIRECTORY/f'{axis}-{address}.json'
    return json.loads(path.read_text()) if path.exists() else {}


def export(r,fmt):
    if fmt=='json':
        return json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2),'application/json'
    if fmt=='csv':
        f = io.StringIO()
        w = csv.writer(f)
        w.writerow(['mode','trial','stroke','goal','ms','X','XT','error','U'])
        trials = [r.get('characterization')]+r['history']+[v for pair in r['validation'] for v in (pair['original'],pair['proposal'])]
        for trial in filter(None,trials):
            for i,row in enumerate(trial['rows']):
                for t,x,ref,u in r['traces'].get(f"{trial['label']}-{i}",[]):
                    w.writerow([r['config']['mode'],trial['label'],i+1,row['goal'],t,x,ref,ref-x,u])
        return f.getvalue(),'text/csv'
    out = ['# ServoESP32 · Autotuning '+r['axis'],'',
           r['config']['mode']+' · '+r['phase'],r['reason'],'',
           '## Condiciones','',json.dumps(r['config'],ensure_ascii=False),'',
           '## Ajustes originales','',json.dumps(r['original']),'']
    if r.get('best'):
        out.extend(['## Mejor candidato','',json.dumps(r['best']['params']),''])
    out.extend(['## Evaluaciones','','| Ensayo | Costo | Riesgo relativo |','|---|---:|---:|'])
    for trial in r['history']+[v for pair in r['validation'] for v in (pair['original'],pair['proposal'])]:
        out.append("| {} | {:.6f} | {:.4f} |".format(trial['label'],trial['score'],trial['risk']))
    for v in r['validation']:
        out.extend(['',f"## Recorrido {v['scale']:.0%} · inercia ×{v['load']}",'',
                    '| Promedio | Original | Propuesta |','|---|---:|---:|'])
        for key,name in [('rmse','RMSE (ct)'),('settling','Establecimiento (s)'),
                         ('final','Error final (ct)'),('overshoot','Sobreimpulso (ct)'),
                         ('vibration','Vibración (ct)'),('pwm','PWM absoluto')]:
            values = [sum(row[key] for row in v[k]['rows'])/len(v[k]['rows'])
                      for k in ('original','proposal')]
            out.append(f'| {name} | {values[0]:.4f} | {values[1]:.4f} |')
    out.extend(['','Los resultados solo corresponden a las condiciones ensayadas.'])
    return '\n'.join(out),'text/markdown'
