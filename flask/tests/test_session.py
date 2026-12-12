"""Integración HTTP sin serial. Ejecutar desde flask con -m unittest discover -s tests."""
import os
import time
import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path

os.environ['SERVO_SIM_ONLY']='1'
from app import app,bench
from autotune import report
from autotune.manager import configure,prepare,Session

DEMO = dict(mode='sim',profile='precision',low=-1000,high=1000,margin=20,amp=400,
            minutes=15,budget=25,center=0,seconds=2,tol=5,pwm=12000,error=250,
            friction=15,inertia=1,backlash=1)


class Panel(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.path = '/tune/'+next(iter(bench.axes))

    def post(self,action,**kwargs):
        return self.client.post(self.path,json=dict(DEMO,action=action,**kwargs))

    def test_view(self):
        page = self.client.get('/')
        self.assertEqual(page.status_code,200)
        self.assertEqual(page.data.count(b'Autotuning PID'),len(bench.axes))

    def test_axis_defaults(self):
        import re,json
        from ajustes_ejes import AJUSTES
        with patch.object(report,'startup',return_value={}):
            html = self.client.get('/').get_data(as_text=True)
        fields = ('VEL','ACEL','IL','ZONA','UMAX','ERRORPARAR')
        for axis,raw in zip(bench.axes,re.findall("data-bank='([^']+)'",html),strict=True):
            self.assertEqual(json.loads(raw),{k:AJUSTES[axis].get(k) for k in fields})

    def test_manual_values(self):
        c = configure(dict(DEMO,vel=4.5,acel=.15,il=1800,zona=1))
        s = Session(bench,'X',c,prepare(bench,'X',c))
        s.run()
        self.assertTrue(s.record['history'],s.record['reason'])
        for trial in s.record['history']:
            self.assertEqual([trial['params'][k] for k in ('VEL','ACEL','IL','ZONA')],
                             [4.5,.15,1800,1])
        for cfg in (dict(vel=6),dict(acel=.2),dict(il=4001),dict(zona=1.5),dict(acel=0)):
            self.assertEqual(self.post('check',**cfg).status_code,400)

    def test_bounds(self):
        for cfg in (dict(error=0),dict(amp=800),dict(pwm=65000),dict(tol=100),
                    dict(mode='real'),dict(weights=[100]),dict(seconds=.5)):
            self.assertEqual(self.post('check',**cfg).status_code,400)

    def test_search(self):
        with patch.object(bench.bus,'exchange',side_effect=AssertionError('acceso RTU')):
            reply = self.post('start')
            self.assertEqual(reply.status_code,200)
            self.wait()
            r = self.client.get(self.path).json
            self.assertTrue(r['approved'],r['reason'])
            self.assertEqual(len(r['validation']),2)
            self.assertLess(r['best']['score'],r['scores'][0])
            self.assertTrue(r['traces']['winner'])
            for action in ('apply','restore','save'):
                out = self.client.post(self.path,headers={'X-Supervisor':reply.json['owner']},json=dict(action=action))
                self.assertEqual(out.status_code,400)
            for ext in ('csv','md','json'):
                export = self.client.get(self.path+'?export='+ext)
                self.assertEqual(export.status_code,200)
                self.assertGreater(len(export.data),200)

    def wait(self):
        until = time.monotonic()+20
        while self.client.get(self.path).json['running']:
            self.assertLess(time.monotonic(),until)
            time.sleep(.02)

    def test_cgain_and_pid_export(self):
        reply = self.post('start')
        headers = {'X-Supervisor':reply.json['owner']}
        self.wait()
        pid = self.client.get(self.path+'?export=params').json
        self.assertEqual(pid['entonacion']['RANGO'],0)
        self.assertEqual(pid['entonacion']['MAGNITUD'],0)
        self.assertEqual(self.client.post(self.path,headers=headers,json={'action':'cgain'}).status_code,200)
        self.wait()
        child = self.client.get(self.path+'?export=json').json
        self.assertIn('pure_pid',child)
        trials = child['history'][1:]
        self.assertTrue(trials)
        for trial in trials:
            for key,v in pid['entonacion'].items():
                if key not in ('RANGO','MAGNITUD'):
                    self.assertEqual(trial['params'][key],v)
                else:
                    self.assertGreater(trial['params'][key],0)
        self.assertEqual(self.client.post(self.path,headers=headers,json={'action':'pure'}).status_code,200)
        self.assertEqual(self.client.get(self.path+'?export=params').json,pid)

    def test_load_change_rejects(self):
        c = configure(dict(DEMO,loads=True))
        s = Session(bench,'X',c,prepare(bench,'X',c))
        s.run()
        self.assertEqual(len(s.record['validation']),4)
        self.assertFalse(s.record['approved'])

    def test_stop(self):
        self.assertEqual(self.post('start',budget=100).status_code,200)
        self.post('pause')
        self.assertEqual(self.post('start').status_code,400)
        self.post('stop')
        self.wait()
        self.assertFalse(self.client.get(self.path).json['approved'])

    def test_config(self):
        with tempfile.TemporaryDirectory() as d, patch.object(report,'DIRECTORY',Path(d)):
            report.save('X',22,{'KP':2})
            self.assertEqual(report.startup('X',22),{'KP':2})
            self.assertEqual(report.startup('X',23),{})

    def test_simulation_variants(self):
        for profile in ('rapido','conservador','equilibrado'):
            c = configure(dict(DEMO,profile=profile,trajectory=True,extras=True,budget=6))
            s = Session(bench,'X',c,prepare(bench,'X',c))
            s.run()
            self.assertEqual(len(s.record['validation']),2,s.record['reason'])
