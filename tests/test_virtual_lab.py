"""Pure contract/outbox failure tests; does not require a broker or database."""
import copy
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from lab import contract
from lab.gateway import Outbox, sample


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.p=contract.event('sim-pump-01',1,{'frequency':43,'pressure':0.55})

    def reject(self, mutate):
        p=copy.deepcopy(self.p);mutate(p)
        with self.assertRaises(ValueError):
            contract.parse(json.dumps(p,ensure_ascii=False).encode())

    def test_valid_catalog_and_samples(self):
        for tick in range(40):
            for event in sample(tick):
                self.assertEqual(contract.parse(contract.encode(event)),event)

    def test_physical_device_or_control_payload_rejected(self):
        self.reject(lambda p:p.update(source='physical-device'))
        self.reject(lambda p:p.update(deviceId='production-pump-01'))
        self.reject(lambda p:p.update(command='start'))

    def test_bad_versions_ids_and_sequences(self):
        for key,value in (('schemaVersion',True),('eventId','bad'),('sequence',True),('sequence',-1),('sequence',2**53),('gatewayId','unknown')):
            self.reject(lambda p:p.update({key:value}))

    def test_future_and_naive_timestamps_rejected(self):
        self.reject(lambda p:p.update(sourceTimestamp='2026-01-01T00:00:00'))
        self.reject(lambda p:p.update(sourceTimestamp=(contract.now()+timedelta(minutes=2)).isoformat()))

    def test_numeric_range_unit_quality_and_duplicates(self):
        for key,value in (('value',True),('value',61),('value',-1),('value',float('nan')),('unit','kW'),('quality','fresh'),('tag','unknown')):
            self.reject(lambda p:p['points'][0].update({key:value}))
        self.reject(lambda p:p['points'].append(copy.deepcopy(p['points'][0])))

    def test_malformed_types_size_and_json(self):
        for raw in (b'',b'[]',b'{',b'null',b'{}'*(contract.MAX_MESSAGE//2+1)):
            with self.assertRaises(ValueError):contract.parse(raw)
        self.reject(lambda p:p.update(points=None))
        self.reject(lambda p:p['points'].__setitem__(0,None))


class OutboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.out=Outbox(self.tmp.name,limit=2)
        self.p=contract.event('sim-pump-01',1,{'frequency':43})

    def test_restart_replays_same_event_identifier(self):
        self.out.append(self.p)
        saved=list(Path(self.tmp.name).glob('*.json'))[0].read_bytes()
        restarted=Outbox(self.tmp.name)
        sent=[]
        class Result:
            def wait_for_publish(self,timeout):pass
            def is_published(self):return True
        class Client:
            def publish(self,topic,payload,**kwargs):sent.append((topic,payload,kwargs));return Result()
        restarted.flush(Client())
        self.assertEqual(sent[0][1],saved)
        self.assertEqual(sent[0][2],{'qos':1,'retain':False})
        self.assertEqual(list(Path(self.tmp.name).glob('*.json')),[])

    def test_unacknowledged_event_not_deleted(self):
        self.out.append(self.p)
        class Result:
            def wait_for_publish(self,timeout):pass
            def is_published(self):return False
        class Client:
            def publish(self,*args,**kwargs):return Result()
        with self.assertRaises(RuntimeError):self.out.flush(Client())
        self.assertEqual(len(list(Path(self.tmp.name).glob('*.json'))),1)

    def test_buffer_full_keeps_saved_events(self):
        for i in range(2):self.out.append(contract.event('sim-pump-01',i,{'frequency':43}))
        with self.assertRaises(RuntimeError):self.out.append(self.p)
        self.assertEqual(len(list(Path(self.tmp.name).glob('*.json'))),2)

    def test_same_event_is_idempotent_even_at_capacity(self):
        self.out.limit=1
        self.out.append(self.p)
        self.out.append(self.p)
        self.assertEqual(len(list(Path(self.tmp.name).glob('*.json'))),1)

    def test_reused_id_and_failed_replace_keep_original(self):
        self.out.append(self.p)
        p=copy.deepcopy(self.p);p['points'][0]['value']=44
        with self.assertRaises(ValueError):self.out.append(p)
        self.assertEqual(contract.parse(next(Path(self.tmp.name).glob('*.json')).read_bytes()),self.p)
        p=contract.event('sim-pump-01',2,{'frequency':44})
        with patch('lab.gateway.os.replace',side_effect=OSError('disk error')):
            with self.assertRaises(OSError):self.out.append(p)
        self.assertEqual(len(list(Path(self.tmp.name).glob('*.json'))),1)
        self.assertEqual(list(Path(self.tmp.name).glob('*.tmp')),[])


if __name__=='__main__':unittest.main()
