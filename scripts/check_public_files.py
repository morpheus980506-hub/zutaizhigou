"""Check the exact Git index destined for publication. Never print secret values."""
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
DENIED_DIRS=('data/projects/','data/history/','runtime/','work/','outputs/','docs/verification/','docs/qa/')
DENIED_FILES={'ai.env','model-profiles.json','model-profiles.tmp','experiment-records.json','release-manifest.json'}
PATTERNS={
    'GitHub token':re.compile(rb'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{50,})\b'),
    'API token':re.compile(rb'\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b'),
    'access key':re.compile(rb'\bAKIA[A-Z0-9]{16}\b'),
    'private key':re.compile(rb'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----'),
    'local user path':re.compile(rb'[A-Za-z]:[\\/]Users[\\/][^\s\r\n]+'),
}


def main():
    listed=subprocess.run(['git','ls-files','-z'],cwd=ROOT,capture_output=True,check=True).stdout
    names=[n.decode('utf-8') for n in listed.split(b'\0') if n]
    if not names:raise RuntimeError('No staged/tracked files; stage the intended public files first.')
    problems=[]
    for name in names:
        parts=Path(name).parts
        if name.startswith(DENIED_DIRS) or parts[-1] in DENIED_FILES or (parts[-1].startswith('.env') and parts[-1]!='.env.example') or name.endswith(('.zip','.dump','.log','.tmp','.pem','.key','.pyc')) or '__pycache__' in parts:
            problems.append((name,'local/generated/sensitive file'))
        raw=subprocess.run(['git','show',':'+name],cwd=ROOT,capture_output=True,check=True).stdout
        for label,pattern in PATTERNS.items():
            if pattern.search(raw):problems.append((name,label))
    for name,label in problems:print('BLOCKED:',name,'—',label)
    if problems:return 1
    print('PASS:',len(names),'indexed files checked; no blocked paths or high-confidence credential formats found.')
    return 0


if __name__=='__main__':raise SystemExit(main())
