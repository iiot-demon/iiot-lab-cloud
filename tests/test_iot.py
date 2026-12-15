import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"analytics"))
from iot import IoTAnalyzer


class IoTTests(unittest.TestCase):
    def setUp(self):
        self.t=0
        self.origin=datetime(2026,1,1,tzinfo=timezone.utc)
        self.engine=IoTAnalyzer(clock=lambda:self.t,wall=lambda:self.origin+timedelta(seconds=self.t))

    def sample(self, kind, seq=1, **overrides):
        data={
            "camera":dict(zone="production-restricted",person_count=1,motion_score=.15,visibility=.98,scene_change=.05),
            "environment":dict(zone="production-restricted",ambient_temperature_c=22,humidity_pct=48,co2_ppm=550,pm25_ug_m3=8,smoke_detected=False,ventilation_command_pct=45,ventilation_speed_pct=45),
            "energy":dict(power_kw=2,energy_kwh=.1,voltage_v=230,current_a=8.7,inputs_valid=True),
        }[kind]
        return dict(schema_version=1,category=kind,device_id=kind+"-01",boot_id="boot-a",sequence=seq,timestamp=(self.origin+timedelta(seconds=self.t)).isoformat(),**data)|overrides

    def send(self, kind, seq=1, **overrides):
        return self.engine.ingest(f"factory/ot/{kind}/{kind}-01",self.sample(kind,seq,**overrides))

    def test_camera_and_recovery(self):
        self.assertEqual(self.send("camera")["status"],"normal")
        self.t=2
        e=self.send("camera",2,person_count=7,motion_score=.9)
        self.assertEqual(e["status"],"anomaly")
        self.assertIn("restricted_zone_overcrowding",e["reasons"])
        self.t=4
        e=self.send("camera",3,visibility=.03,person_count=None,motion_score=None)
        self.assertIn("suspected_camera_obstruction",e["reasons"])
        self.assertIsNone(e["sample"]["person_count"])
        self.t=6
        self.assertEqual(self.send("camera",4)["status"],"normal")

    def test_environment_energy(self):
        self.assertIn("ventilation_response_mismatch",self.send("environment",co2_ppm=1800,ventilation_speed_pct=0)["reasons"])
        self.assertIn("high_co2",self.engine.snapshot("environment")["reasons"])
        self.assertIn("high_power_consumption",self.send("energy",power_kw=7)["reasons"])
        self.t=2
        self.assertEqual(self.send("energy",2,inputs_valid=False)["status"],"degraded")

    def test_frozen_timeout_and_boot_recovery(self):
        p=self.sample("camera")
        self.engine.ingest("factory/ot/camera/camera-01",p)
        self.t=13
        self.assertIsNone(self.engine.ingest("factory/ot/camera/camera-01",p))
        self.engine.expire()
        self.assertEqual(self.engine.snapshot("camera")["reasons"],["telemetry_frozen"])
        self.assertEqual(self.engine.snapshot("energy")["reasons"],["telemetry_timeout"])
        self.assertEqual(self.engine.snapshot("vibration")["status"],"waiting")
        self.t=14
        self.assertEqual(self.send("camera",boot_id="boot-b")["status"],"normal")
        self.assertIsNone(self.send("camera",99,boot_id="boot-a"))

    def test_reject_invalid_and_out_of_order(self):
        self.assertIsNone(self.send("camera",person_count=True))
        self.assertIsNone(self.send("energy",power_kw=float("nan")))
        self.assertIsNone(self.engine.ingest("factory/ot/camera/camera-01",self.sample("camera"),retained=True))
        self.send("camera",3)
        self.t=1
        self.assertIsNone(self.send("camera",2))
        self.assertEqual(self.engine.snapshot("camera")["sequence"],3)
        self.assertEqual(self.engine.rejected,4)

    def test_phone_optional_then_stale(self):
        topic="factory/ot/phone/accelerometer"
        p=lambda x: dict(x=x,y=0,z=9.8,received_at=(self.origin+timedelta(seconds=self.t)).isoformat())
        self.assertEqual(self.engine.ingest(topic,p(0))["status"],"normal")
        self.t=1
        self.assertIn("abrupt_acceleration_change",self.engine.ingest(topic,p(5))["reasons"])
        self.t=14
        self.engine.expire()
        self.assertEqual(self.engine.snapshot("vibration")["status"],"stale")
