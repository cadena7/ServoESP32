"""Recorrido completo Flask → tramas RTU → firmware, sin abrir un puerto."""
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

os.environ['SERVO_SIM_ONLY']='1'
sys.path.append(str(Path(__file__).resolve().parents[2]/'auxiliares/tests'))
from test_session import DEMO
import test_autotune
from master import decode,READBACK
from bench import Bench
from autotune.manager import prepare,configure,Session
from autotune.api import apply


class VirtualBus:
    def __init__(self):
        self.link = test_autotune.GuardTests()
        self.link.setUp()
        self.e = self.link.e
        self.link.cmd.execute(dict(CMD='CAMBIA',KP=65,KI=.8,KD=90,IL=2000,
                                   VEL=5,ACEL=.16,ZONA=0,RANGO=0,EMIN=1))
        self.x = self.v = 0.

    def read(self,fn,offset,count):
        return struct.unpack(f'>{count}H',self.link.request(fn,offset,count))

    def block(self,addr,offset,count):
        if offset==100 and self.e.guard.running:
            for _ in range(10):
                self.link.hw.encoder.count=round(self.x)
                self.link.tick()
                self.v += .0015*self.e.pid1.U-.22*self.v
                self.x += self.v
                if not self.e.guard.running:
                    break
        return self.read(4,offset,count)

    def exchange(self,addr,words=None,parameters=False,register=10):
        if words is not None:
            self.link.request(16,register,len(words),struct.pack(f'>{len(words)}H',*words))
            return
        state = decode(self.read(3,20,18))
        if parameters:
            raw = self.read(4,0,33)
            state['active'] = {k:struct.unpack('>i' if raw[-1]&(1<<i) else '>f',
                                struct.pack('>HH',*raw[2*i:2*i+2]))[0] for i,k in enumerate(READBACK)}
            state['device_bounds'] = struct.unpack('>ii',struct.pack('>4H',*self.read(3,40,4)))
            state['active']['MINPOS'],state['active']['MAXPOS'] = state['device_bounds']
        return state


class Bridge(unittest.TestCase):
    def stop_fixture(self):
        c = configure(dict(DEMO,mode='real',stable=True,free=True,encoder=True,
                           limits=True,attend=True,estop=True,clear=True))
        b = Bench(VirtualBus(),{'Y':23})
        s = Session(b,'Y',c,prepare(b,'Y',c))
        b.tuning = s
        return b,s

    def test_cancel_in_motion(self):
        b,s = self.stop_fixture()
        from autotune.experiments import packet
        def moving():
            b.bus.e.guard.start(packet(s.c,s.params,0,400))
            b.bus.link.tick(20)
            b.bus.link.hw.encoder.count=18
            b.bus.link.tick()
            self.assertNotEqual(b.bus.e.pid1.U,0)
            s.request_stop()
            self.assertEqual(b.bus.link.hw.pwm.duty,0)
        s.optimize = moving
        s.run()
        self.assertTrue(s.record['zeroed'])
        self.assertEqual(s.record['position_before_zero'],18)
        self.assertEqual(b.bus.link.hw.encoder.count,0)
        self.assertEqual(b.bus.e.tr.Posicion,0)
        self.assertEqual(b.bus.e.pid1.Hab,0)
        self.assertEqual(s.stopped_state()['active'],s.record['original'])

    def test_cancel_cgain_restores_first_snapshot(self):
        b,s = self.stop_fixture()
        b.write('Y','KP',70)
        b.write('Y','UMAX',12000)
        child = Session(b,'Y',s.c,prepare(b,'Y',s.c))
        child.parent = s
        child.request_stop()
        child.run()
        self.assertTrue(child.record['zeroed'])
        self.assertEqual(child.stopped_state()['active'],s.record['original'])

    def test_drift_never_resets(self):
        b,s = self.stop_fixture()
        def drift(_):
            b.bus.link.hw.encoder.count += 1
            b.bus.link.tick()
        s.request_stop()
        with patch('autotune.manager.time.sleep',side_effect=drift):
            s.run()
        self.assertEqual(b.bus.link.hw.encoder.count,20)
        self.assertNotIn('zeroed',s.record)
        self.assertTrue(s.record['output_off'])

    def test_supervision(self):
        c = configure(dict(DEMO,mode='real',stable=True,free=True,encoder=True,
                           limits=True,attend=True,estop=True,clear=True))
        b = Bench(VirtualBus(),{'Y':23})
        s = Session(b,'Y',c,prepare(b,'Y',c))
        b.tuning = s
        with self.assertRaises(ValueError):
            b.command('Y','mover',100)
        s.seen -= 4
        s.run()
        self.assertIn('supervisión',s.record['reason'])
        self.assertFalse(s.record['approved'])
        self.assertEqual(b.bus.e.guard.n,0)

    def test_physical_json(self):
        from flask import Flask
        from autotune.api import install
        app = Flask(__name__)
        b = Bench(VirtualBus(),{'Y':23})
        b.bus.e.cg.rango,b.bus.e.cg.magnitud = 400,2
        install(app,b)
        client = app.test_client()
        cfg = dict(DEMO,mode='real',action='start',stable=True,free=True,encoder=True,
                   limits=True,attend=True,estop=True,clear=True)
        with patch('autotune.experiments.time.sleep',return_value=None):
            response = client.post('/tune/Y',json=cfg)
            self.assertEqual(response.status_code,200)
            import time
            end = time.monotonic()+5
            while b.tuning.record['running']:
                self.assertLess(time.monotonic(),end)
                b.tuning.seen = time.monotonic()
                b.tuning.cancel.wait(.01)
        data = client.get('/tune/Y?export=params')
        self.assertEqual(data.status_code,200,b.tuning.record['reason'])
        self.assertEqual(data.json['entonacion'],b.tuning.record['confirmed'])
        self.assertEqual(data.json['entonacion']['RANGO'],0)
        self.assertEqual(b.bus.e.cg.magnitud,0)
        apply(b,b.tuning,True)
        self.assertEqual((b.bus.e.cg.rango,b.bus.e.cg.magnitud),(400,2))

    def test_roundtrip(self):
        c = configure(dict(DEMO,mode='real',budget=25,stable=True,free=True,encoder=True,
                           limits=True,attend=True,estop=True,clear=True))
        b = Bench(VirtualBus(),{'Y':23})
        s = Session(b,'Y',c,prepare(b,'Y',c))
        with patch('autotune.experiments.time.sleep',return_value=None):
            s.run()
        self.assertEqual(len(s.record['validation']),2,s.record['reason'])
        self.assertEqual(b.bus.e.pid1.U,0)
        self.assertFalse(b.bus.e.pid1.Hab&1)
        self.assertTrue(s.record['approved'], [(v['original']['score'],v['proposal']['score']) for v in s.record['validation']])
        self.assertTrue(s.record['applied'])
        self.assertEqual(b.bus.e.pid1.UMax,12000)
        self.assertEqual(s.record['confirmed']['MAGNITUD'],0)
        self.assertEqual(s.record['confirmed']['RANGO'],0)
        child = s.second_stage()
        with patch('autotune.experiments.time.sleep',return_value=None):
            child.run()
        self.assertEqual(len(child.record['validation']),2,child.record['reason'])
        if child.record['applied']:
            apply(b,child,True)
        self.assertEqual(b.bus.e.cg.magnitud,0)
        self.assertEqual(b.bus.e.cg.rango,0)
        apply(b,s,True)
        self.assertEqual(b.bus.e.cg.magnitud,s.rig.base['MAGNITUD'])
        self.assertEqual(b.bus.e.pid1.UMax,s.rig.base['UMAX'])
