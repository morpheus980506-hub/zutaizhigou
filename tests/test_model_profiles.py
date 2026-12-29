import json
import os
import tempfile
import threading
import urllib.request
import urllib.error
import unittest
import sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import model_profiles as profiles, ai


class Mock(BaseHTTPRequestHandler):
    calls=[]
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.calls.append((self.path,body,self.headers.get('Authorization')))
        raw=json.dumps({'choices':[{'message':{'content':'OK'}}]}).encode()
        self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def log_message(self,*args): pass


class Profiles(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.patch=patch.object(profiles,'FILE',Path(self.tmp.name)/'models.json');self.patch.start()
    def tearDown(self): self.patch.stop();self.tmp.cleanup()
    def row(self,**kw): return dict(name='答辩接口',base='http://127.0.0.1:1234/v1',model='mock',key='example-secret',**kw)
    def test_names_and_key_not_returned(self):
        pid=profiles.save(self.row());view=profiles.public();self.assertNotIn('example-secret',json.dumps(view));self.assertTrue(view['profiles'][0]['hasKey'])
        profiles.save(dict(id=pid,name='备用接口',base='http://127.0.0.1:1234/v1',model='mock',key=''))
        profiles.activate(pid);self.assertEqual(ai.get_config()['key'],'example-secret');self.assertEqual(ai.status()['label'],'备用接口')
    def test_changed_host_cannot_reuse_secret(self):
        pid=profiles.save(self.row())
        with self.assertRaisesRegex(ValueError,'地址已改变'):profiles.save(dict(id=pid,name='修改',base='https://example.com/v1',model='m'))
        self.assertEqual(profiles.read()['profiles'][0]['base'],'http://127.0.0.1:1234/v1')
    def test_validation_and_delete_active(self):
        pid=profiles.save(self.row());profiles.activate(pid);profiles.delete(pid);self.assertFalse(ai.get_config()['configured'])
        with self.assertRaises(ValueError):profiles.activate('missing')
        for url in ['file:///tmp/a','https://user:pass@example.com','https://example.com?key=x']:
            row=self.row();row['base']=url
            with self.assertRaises(ValueError):profiles.save(row)
    def test_duplicate_and_explicit_clear_key(self):
        pid=profiles.save(self.row())
        with self.assertRaises(ValueError):profiles.save(self.row())
        row=self.row();row.update(id=pid,key='',clearKey=True);profiles.save(row);self.assertFalse(profiles.public()['profiles'][0]['hasKey'])
    def test_mock_request_uses_selected_profile_without_activation(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),Mock);threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            row=self.row();row['base']='http://127.0.0.1:'+str(server.server_address[1])+'/v1';pid=profiles.save(row)
            profiles.activate('offline');ai.test_profile(pid)
            self.assertEqual(Mock.calls[-1][0],'/v1/chat/completions');self.assertEqual(Mock.calls[-1][2],'Bearer example-secret');self.assertEqual(Mock.calls[-1][1]['model'],'mock');self.assertFalse(ai.get_config()['configured'])
        finally:server.shutdown();server.server_close()
    def test_http_management_and_cross_site_rejection(self):
        import server as service
        httpd=service.Server(('127.0.0.1',0),service.Handler)
        threading.Thread(target=httpd.serve_forever,daemon=True).start()
        base='http://127.0.0.1:'+str(httpd.server_address[1])
        def post(path,body,origin=None):
            headers={'Content-Type':'application/json'}
            if origin:headers['Origin']=origin
            with urllib.request.urlopen(urllib.request.Request(base+path,data=json.dumps(body).encode(),headers=headers),timeout=5) as response:return json.load(response)
        try:
            with self.assertRaises(urllib.error.HTTPError) as caught:post('/api/models/save',self.row(),'https://unrelated.example')
            self.assertEqual(caught.exception.code,403);self.assertEqual(profiles.read()['profiles'],[])
            pid=post('/api/models/save',self.row())['id']
            with urllib.request.urlopen(base+'/api/models') as response:view=response.read().decode()
            self.assertNotIn('example-secret',view)
            result=post('/api/models/activate',{'id':pid},base);self.assertEqual(result['ai']['label'],'答辩接口')
            post('/api/models/delete',{'id':pid});self.assertFalse(ai.get_config()['configured'])
        finally:httpd.shutdown();httpd.server_close()


if __name__=='__main__':unittest.main()
