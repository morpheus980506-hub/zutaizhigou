"""Regression cases found while combining the independently developed branches."""
import copy
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import ai, engine, evaluation, experiments, model_profiles


class IntegrationRegressions(unittest.TestCase):
    def setUp(self):
        self.inp = json.loads((Path(__file__).resolve().parents[1]/'data/samples/pump_station.json').read_text(encoding='utf-8'))
        self.cfg = dict(configured=True, base='http://localhost:9999/v1', name='frozen mock', model='mock-a', key='secret-test-key', temperature=0.2, top_p=0.8)
        self.project = engine.generate(self.inp, mode='offline')

    def draft(self):
        return dict(name='test', industry='test', requirement='monitor pump',
                    devices=copy.deepcopy(self.project['devices']), points=copy.deepcopy(self.project['points']),
                    connections=[], alarms=[], pages=[dict(id='overview', name='overview', kpis=[self.project['points'][0]['id']])])

    def test_empty_draft_cannot_pass(self):
        draft=self.draft()
        for key in ('devices','points','pages'):draft[key]=[]
        self.assertFalse(evaluation.assess_pure_model(draft, self.inp)['ok'])

    def test_self_consistent_invented_or_omitted_devices_cannot_pass(self):
        draft=self.draft()
        draft.update(devices=[{'id':'GHOST'}],points=[{'deviceId':'GHOST','tag':'P'}],pages=[{'id':'overview','name':'overview','kpis':['GHOST.P']}])
        self.assertFalse(evaluation.assess_pure_model(draft, self.inp)['ok'])
        self.assertTrue(evaluation.assess_pure_model(self.draft(), self.inp)['ok'])

    def test_bad_identifier_type_is_failed_assessment(self):
        draft=self.draft();draft['devices'][0]['id']=['invalid']
        self.assertFalse(evaluation.assess_pure_model(draft,self.inp)['ok'])

    def test_compare_freezes_configuration_and_archive_uses_actual_snapshot(self):
        used=[]
        def plan(payload,cfg=None,telemetry=None):
            used.append(copy.deepcopy(cfg));telemetry.update(success=True,requestAttempts=1)
            return {'summary':'mock enhancement'}
        def pure(payload,cfg=None,telemetry=None):
            used.append(copy.deepcopy(cfg));telemetry.update(success=True,requestAttempts=1)
            return self.draft()
        with patch.object(ai,'get_config',return_value=self.cfg) as get_config, patch.object(ai,'request_plan',side_effect=plan), patch.object(ai,'request_pure_generation',side_effect=pure):
            result=evaluation.compare_three(self.inp)
        self.assertEqual(get_config.call_count,1)
        self.assertEqual(used,[self.cfg,self.cfg])
        self.assertTrue(result['pureModel']['firstGenerationSuccess'])
        self.assertEqual(result['generationParameters']['temperature'],0.2)
        with tempfile.TemporaryDirectory() as temp:
            record=experiments.create(self.project,result,{'model':'different-after-run'},'test',Path(temp)/'records.json')
        self.assertEqual(record['interface']['model'],'mock-a')
        self.assertEqual(record['conditionSnapshot']['generationParameters']['topP'],0.8)
        self.assertNotIn('secret-test-key',json.dumps(record))

    def test_sampling_parameters_validated_and_sent(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(model_profiles,'FILE',Path(temp)/'models.json'):
            body=dict(name='custom mock',base='http://localhost:9999/v1',model='mock',temperature=0.2,top_p=0.8)
            pid=model_profiles.save(body)
            cfg=model_profiles.config(pid)
            self.assertEqual(cfg['temperature'],0.2)
            for bad in (True,float('nan'),-1,3):
                with self.assertRaises(ValueError):model_profiles.save(dict(body,id=pid,temperature=bad))
        sent=[]
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return b'{"choices":[{"message":{"content":"ok"}}]}'
        class Opener:
            def open(self,request,**kwargs):sent.append(json.loads(request.data));return Response()
        telemetry={}
        with patch.object(ai.urllib.request,'build_opener',return_value=Opener()):ai._completion(self.cfg,[],telemetry)
        self.assertEqual((sent[0]['temperature'],sent[0]['top_p']),(0.2,0.8))
        self.assertEqual(telemetry['parameters']['temperature'],0.2)

    def test_experiment_csv_treats_formula_text_as_data_and_booleans_are_strict(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'records.json'
            project=copy.deepcopy(self.project);project['title']='=1+1'
            record=experiments.create(project,{}, {},'test',path)
            for body in ({'confirm':'false'},{'acknowledged':1},{'manual':{'blindTest':1}}):
                with self.assertRaises(ValueError):experiments.update(record['id'],body,path)
            rows=list(csv.DictReader(io.StringIO(experiments.export_csv(path).decode('utf-8-sig'))))
            self.assertEqual(rows[0]['工程名称'],"'=1+1")


if __name__=='__main__':unittest.main(verbosity=2)
