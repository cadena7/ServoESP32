"""Supervisor real con Timer, encoder y transporte simulados."""
import struct
import unittest
from unittest.mock import patch
import test_project as host
import config
from autotune_guard import FORMAT, MAGIC, read_values


class GuardTests(unittest.TestCase):
    frame = host.ModbusTests.frame
    exchange = host.ModbusTests.exchange

    def setUp(self):
        with patch.multiple(config,PID_KD=.023,TRAJECTORY_SPEED=4.5,
                            LIMIT_INPUT_ROLES=(-1,1,0),
                            LIMIT_ACTIVE_LEVELS=(1,1,1),MAX_FOLLOWING_ERROR=500):
            host.ModbusTests.setUp(self)
        self.e = self.hw.eje
        self.g = self.e.guard
        self.old = read_values(self.e)
        self.args = [65,0,-500,500,100,1000,3,.1,.001,.023,1000,4,.05,10000,250,2,0,0]

    def request(self,fn,addr,count,data=b''):
        req = struct.pack('>BHH',fn,addr,count)
        if data:
            req += bytes([len(data)])+data
        reply = self.exchange(self.frame(req))
        self.assertEqual(reply[1],fn,reply)
        self.assertEqual(reply[-2:],self.itf._calculate_crc16(reply[:-2]))
        return reply[3:-2]

    def tick(self,n=1):
        for _ in range(n):
            host.clock[0] += 10000
            self.e.ejec_control()

    def stopped(self,code):
        self.assertEqual(self.g.code,code)
        self.assertFalse(self.g.running)
        self.assertEqual(self.hw.pwm.duty,0)
        self.assertFalse(self.e.pid1.Hab & 1)
        self.assertEqual(self.old,read_values(self.e))

    def test_factory_status(self):
        self.assertTrue(config.AUTOTUNE_ENABLED)
        with patch.object(config,'LIMIT_INPUT_ROLES',(0,0,0)):
            host.ModbusTests.setUp(self)
        self.hw.start()
        self.hw.eje.ejec_control()
        self.assertEqual(struct.unpack('>6H',self.request(4,100,6)),(MAGIC,2,0,0,0,2))
        raw = struct.pack(FORMAT,*self.args)
        reply = self.exchange(self.frame(struct.pack('>BHHB',16,100,36,len(raw))+raw))
        self.assertEqual(reply[1],0x90)
        self.assertIsNone(self.hw.eje.guard)
        self.assertEqual(self.hw.pwm.duty,0)
        self.assertEqual(self.hw.eje.pid1.Hab,0)

    def test_rtu_cycle(self):
        self.assertEqual(struct.unpack('>6H',self.request(4,100,6))[:2],(MAGIC,2))
        self.request(16,100,36,struct.pack(FORMAT,*self.args))
        for _ in range(5):
            self.request(16,100,2,struct.pack('>HH',1,65))
            for _ in range(20):
                self.hw.encoder.count = round(self.e.tr.Posicion)
                self.tick()
        self.stopped(2)
        self.assertEqual(len(self.request(4,110,26)),52)
        self.assertEqual(len(self.request(4,200,96)),192)

    def test_timeout(self):
        self.g.start(self.args)
        for _ in range(76):
            self.hw.encoder.count = round(self.e.tr.Posicion)
            self.tick()
        self.stopped(4)

    def test_stall(self):
        self.g.start(self.args)
        self.tick(70)
        self.stopped(8)

    def test_timing(self):
        self.g.start(self.args)
        host.clock[0]+=60000
        self.tick()
        self.stopped(5)

    def test_limit(self):
        self.g.start(self.args)
        self.hw.inputs[0].on()
        self.tick()
        self.stopped(6)

    def test_position(self):
        self.g.start(self.args)
        self.hw.encoder.count = 500
        self.tick()
        self.stopped(6)

    def test_direction(self):
        self.g.start(self.args)
        self.hw.encoder.count = -12
        self.tick()
        self.stopped(9)

    def test_exclusive(self):
        self.g.start(self.args)
        with self.assertRaises(ValueError):
            self.cmd.execute({'CMD':'DAX','PAR':50})
        self.cmd.execute({'CMD':'ABRE'})
        self.stopped(3)

    def test_cgain_restore(self):
        for initial, trial in [((400,2),(0,0)),((0,0),(40,.25))]:
            self.e.cg.rango,self.e.cg.magnitud = initial
            self.old = read_values(self.e)
            self.g.start(self.args[:-2]+list(trial))
            self.assertEqual(read_values(self.e)[-2:],trial)
            self.g.stop()
            self.stopped(3)

    def test_wrong_heartbeat(self):
        self.g.start(self.args)
        with self.assertRaises(ValueError):
            self.g.pulse(42)
        self.request(16,100,2,struct.pack('>HH',0,0))
        self.stopped(3)

    def test_following_error(self):
        self.g.start(self.args)
        self.hw.encoder.count=300
        self.tick()
        self.stopped(7)

    def test_oscillation(self):
        self.g.start(self.args)
        for x in (0,110,90,110,90,110):
            self.hw.encoder.count=x
            self.tick()
        self.stopped(10)

    def test_reject(self):
        for index,value in ((15,5),(16,1.1),(15,float("nan")),(4,501),(7,float('nan')),(13,65535),(14,0),(14,501),(1,20)):
            args=self.args.copy()
            args[index]=value
            with self.assertRaises(ValueError):
                self.g.start(args)
            self.stopped(0)
