"""Opt-in outage drills scoped only to the named, isolated virtual-lab stack."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
BASE=['docker','compose','--project-directory',str(ROOT/'lab'),'-f',str(ROOT/'lab/compose.yml')]


def cmd(*args,capture=False):
    result=subprocess.run(BASE+list(args),capture_output=capture,check=True)
    return result.stdout.decode('utf-8').strip() if capture else None


def data():
    with urllib.request.urlopen('http://127.0.0.1:8870/api/telemetry',timeout=6) as r:
        return json.load(r)


def wait(predicate,description,timeout=40):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            if predicate():
                print('PASS: '+description,flush=True)
                return
        except (OSError,ValueError,subprocess.CalledProcessError):
            pass
        threading.Event().wait(.4)
    raise RuntimeError('Drill failed: '+description)


def main(argv=None):
    parser=argparse.ArgumentParser(description='会暂停并恢复本项目虚拟容器；不操作工作台或实际设备')
    parser.add_argument('--confirm-virtual-lab',action='store_true',required=True)
    parser.parse_args(argv)
    initial=data()
    assert initial['source']=='virtual-device' and initial['readOnly'] is True
    try:
        cmd('stop','broker')
        def queued():
            return json.loads(cmd('exec','-T','gateway','python','-c',"from pathlib import Path;import json;print(json.dumps([p.stem for p in Path('/outbox').glob('*.json')]))",capture=True))
        wait(lambda:len(queued())>=4,'broker outage creates gateway backlog',20)
        ids=queued()
        cmd('up','-d','--wait','--wait-timeout','90','broker')
        sql="import json,sys;from lab.storage import connect;ids=json.loads(sys.argv[1]);\nwith connect() as c: print(c.execute('SELECT count(*) FROM zc_lab.events WHERE event_id::text=ANY(%s)',(ids,)).fetchone()[0])"
        wait(lambda:int(cmd('exec','-T','ingestor','python','-c',sql,json.dumps(ids),capture=True))==len(ids),'every captured backlog event reaches PostgreSQL')
        wait(lambda:not queued(),'gateway backlog drains after reconnect')
        before=data()['events']
        cmd('stop','db')
        def unavailable():
            try:data()
            except urllib.error.HTTPError as exc:return exc.code==503
            return False
        wait(unavailable,'database outage returns an explicit unavailable state',15)
        threading.Event().wait(4)
        cmd('up','-d','--wait','--wait-timeout','90','db')
        wait(lambda:data()['events']>=before+4,'persistent MQTT session resumes database ingestion')
        cmd('stop','gateway')
        wait(lambda:bool(data()['latest']) and all(p['quality']=='stale' for p in data()['latest']),'stopped gateway readings become stale',40)
        cmd('up','-d','--wait','--wait-timeout','90','gateway')
        wait(lambda:len(data()['latest'])==6 and all(p['quality']=='good' for p in data()['latest']),'fresh readings resume after gateway restart')
        print('Virtual-lab graceful outage drills passed; abrupt power loss is outside this test.',flush=True)
    finally:
        cmd('up','-d','--wait','--wait-timeout','120')
    return 0


if __name__=='__main__':raise SystemExit(main())
