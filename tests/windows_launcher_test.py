from pathlib import Path
import json,os,socket,subprocess,sys,tempfile,time,urllib.request,shutil
ROOT=Path(__file__).resolve().parents[1]

def run_launcher(path, cwd, occupied=False):
    reservation=socket.socket()
    reservation.bind(('127.0.0.1',0))
    port=reservation.getsockname()[1]
    if occupied: reservation.listen()
    else: reservation.close()
    env=dict(os.environ,ZC_NO_OPEN='1',ZC_NO_PAUSE='1',PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    cmd=f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c ""{path}" {port}"'
    proc=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    success=False
    try:
        for _ in range(50):
            if proc.poll() is not None: break
            if not occupied:
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=.3) as res:
                        success=res.status==200
                    if success: break
                except Exception: pass
            time.sleep(.1)
        if occupied:
            proc.wait(timeout=5)
            assert proc.returncode!=0,'Occupied port must produce a nonzero launcher exit code'
        else:
            assert success,'Launcher failed to start its HTTP service'
    finally:
        if proc.poll() is None:
            subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        output=proc.communicate(timeout=5)[0].decode('utf-8',errors='replace')
        if occupied: reservation.close()
    assert 'is not recognized' not in output,output
    return {'launcher':path.name,'health200':success,'occupiedPort':occupied,'output':output}

def main():
    if sys.platform!='win32':
        print('SKIP: Windows cmd.exe launchers')
        return 0
    for name in ('start.bat','启动增强版.bat','验证增强版.bat','启动虚拟联调.bat'):
        raw=(ROOT/name).read_bytes()
        raw.decode('ascii')
        assert b'\n' not in raw.replace(b'\r\n',b''),name+' must use CRLF'
    records=[]
    records.append(run_launcher(ROOT/'start.bat',ROOT))
    with tempfile.TemporaryDirectory(prefix='组态 启动验收 ') as tmp:
        base=Path(tmp)
        records.append(run_launcher(ROOT/'启动增强版.bat',base))
        spaced=base/'中文 空格 路径'
        spaced.mkdir()
        for name in ('runtime','app','web'):
            if (ROOT/name).exists():
                shutil.copytree(ROOT/name,spaced/name,ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('server.py','start.bat','启动增强版.bat'):
            shutil.copy2(ROOT/name,spaced/name)
        records.append(run_launcher(spaced/'启动增强版.bat',base))
    records.append(run_launcher(ROOT/'start.bat',ROOT,occupied=True))
    folder=ROOT/'docs/verification'
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'windows-launchers.json').write_text(json.dumps({'passed':True,'scope':'Actual cmd.exe batch launch; browser opening suppressed for automation. Includes Unicode/spaces, external cwd, occupied-port failure.','cases':records},ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS: start.bat; Chinese entry; external working directory; Chinese/spaced path; occupied-port exit; ASCII/CRLF encoding.')
    return 0

if __name__=='__main__': raise SystemExit(main())
