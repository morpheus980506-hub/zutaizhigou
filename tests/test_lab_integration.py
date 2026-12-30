"""Opt-in real MQTT/PostgreSQL tests in the isolated virtual-lab containers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid

from lab import contract,storage


@unittest.skipUnless(os.environ.get('ZC_LAB_INTEGRATION')=='1','requires the isolated MQTT/PostgreSQL lab')
class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import paho.mqtt.client as mqtt
        storage.migrate()
        cls.clock=contract.now()+timedelta(seconds=8)
        cls.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='zc-lab-test-'+uuid.uuid4().hex)
        ready=threading.Event()
        cls.client.on_connect=lambda *args:ready.set()
        cls.client.connect(os.environ.get('ZC_LAB_MQTT_HOST','broker'),1883,20)
        cls.client.loop_start()
        if not ready.wait(10):raise RuntimeError('test MQTT connect timeout')

    @classmethod
    def tearDownClass(cls):
        cls.client.disconnect();cls.client.loop_stop()

    def event(self,points=None):
        type(self).clock+=timedelta(seconds=1)
        return contract.event('sim-pump-01',int(time.time_ns()%2**50),points or {'frequency':43.25},self.clock)

    def count(self,event_id):
        with storage.connect() as conn:
            return conn.execute('SELECT count(*) FROM zc_lab.events WHERE event_id=%s',(event_id,)).fetchone()[0]

    def wait(self,predicate):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            if predicate():return
            threading.Event().wait(.1)
        self.fail('pipeline condition timed out')

    def publish(self,raw):
        info=self.client.publish(contract.TOPIC,raw,qos=1,retain=False)
        info.wait_for_publish(timeout=5)
        self.assertTrue(info.is_published())

    def test_atomic_rollback_of_event_and_partial_readings(self):
        p=self.event({'pressure':0.55,'frequency':57.125})
        with storage.connect() as conn:
            conn.execute('ALTER TABLE zc_lab.readings ADD CONSTRAINT integration_reject_value CHECK(value <> 57.125)')
        try:
            with self.assertRaises(Exception):storage.ingest(contract.encode(p))
            self.assertEqual(self.count(p['eventId']),0)
            with storage.connect() as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM zc_lab.readings WHERE event_id=%s',(p['eventId'],)).fetchone()[0],0)
        finally:
            with storage.connect() as conn:conn.execute('ALTER TABLE zc_lab.readings DROP CONSTRAINT integration_reject_value')

    def test_concurrent_duplicate_ingestion_is_idempotent(self):
        p=self.event();raw=contract.encode(p)
        with ThreadPoolExecutor(max_workers=12) as pool:results=list(pool.map(storage.ingest,[raw]*24))
        self.assertEqual(sum(results),1)
        self.assertEqual(self.count(p['eventId']),1)
        changed=dict(p,sequence=p['sequence']+1)
        with self.assertRaises(ValueError):storage.ingest(contract.encode(changed))

    def test_delayed_event_does_not_replace_newer_reading(self):
        new=self.event({'frequency':46});old=self.event({'frequency':41})
        old['sourceTimestamp']=(type(self).clock-timedelta(seconds=2)).isoformat()
        storage.ingest(contract.encode(new));storage.ingest(contract.encode(old))
        with storage.connect() as conn:
            row=conn.execute("SELECT event_id,value FROM zc_lab.latest WHERE device_id='sim-pump-01' AND tag='frequency'").fetchone()
        self.assertEqual(str(row[0]),new['eventId']);self.assertEqual(row[1],46)
        self.assertEqual(self.count(old['eventId']),1)

    def test_http_is_read_only_and_labels_virtual_source(self):
        base=os.environ.get('ZC_LAB_HTTP','http://dashboard:8870')
        with urllib.request.urlopen(base+'/api/telemetry') as r:p=json.load(r)
        self.assertEqual(p['source'],'virtual-device');self.assertTrue(p['readOnly'])
        self.assertEqual(p['database'],'PostgreSQL')
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(base+'/api/telemetry',data=b'{}',method='POST'))
        self.assertEqual(e.exception.code,405)

    def test_mqtt_to_database_duplicate_delivery(self):
        p=self.event({'frequency':44.75});raw=contract.encode(p)
        self.publish(raw);self.publish(raw)
        self.wait(lambda:self.count(p['eventId'])==1)
        with storage.connect() as conn:
            self.assertEqual(conn.execute('SELECT count(*),min(value) FROM zc_lab.readings WHERE event_id=%s',(p['eventId'],)).fetchone(),(1,44.75))

    def test_rejected_message_does_not_block_next_good_event(self):
        raw=json.dumps({'invalid':uuid.uuid4().hex}).encode();digest=hashlib.sha256(raw).hexdigest()
        self.publish(raw)
        def rejected():
            with storage.connect() as conn:return conn.execute('SELECT count(*) FROM zc_lab.rejected WHERE digest=%s',(digest,)).fetchone()[0]==1
        self.wait(rejected)
        p=self.event();self.publish(contract.encode(p));self.wait(lambda:self.count(p['eventId'])==1)


if __name__=='__main__':unittest.main()
