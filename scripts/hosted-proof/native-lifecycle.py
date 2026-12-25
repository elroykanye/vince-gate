#!/usr/bin/env python3
"""Hosted fictional native marketplace lifecycle; fail on same-version stale cache."""
import hashlib, importlib.util, json, os, re, select, shutil, subprocess, sys, tempfile, urllib.error, urllib.request, zipfile
from pathlib import Path

old_zip, new_zip, codex, candidate, output = map(Path, sys.argv[1:])
expected_old='f4bf3be4acfc121e7c2ea83a42d774e20dbc5cbf5f9b1b5b4caeda01b165bc6f'
expected_new='4355c26fc5ca4935eaa4d6e5db37bdb03cae5ec56b708c04a0840a83350dc192'
receipt={'status':'in_progress','candidate':'add89186119cc46cd978712b65899f85f5288adb','codex_expected':'0.160.1','stages':{},'fictional_only':True}
def save(): output.write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def run(args,env,ok=True):
    p=subprocess.run([str(x) for x in args],env=env,capture_output=True,text=True,timeout=60)
    if ok and p.returncode: raise RuntimeError(f'{Path(args[0]).name} operation failed ({p.returncode}): {p.stderr[-800:]} {p.stdout[-800:]}')
    return p

def unpack(z,d):
    d.mkdir()
    with zipfile.ZipFile(z) as archive:
        for info in archive.infolist():
            target=(d/info.filename).resolve()
            if d.resolve() not in target.parents or (info.external_attr >> 16) & 0o170000 == 0o120000: raise ValueError('unsafe ZIP input')
        archive.extractall(d)

output.parent.mkdir(parents=True,exist_ok=True);save()
try:
    if digest(old_zip)!=expected_old or digest(new_zip)!=expected_new: raise ValueError('package digest mismatch')
    with tempfile.TemporaryDirectory(prefix='vince-native-fictional-') as tmp:
        root=Path(tmp); old=root/'old'; new=root/'new'; unpack(old_zip,old);unpack(new_zip,new)
        env={'PATH':os.environ['PATH'],'HOME':str(root/'home'),'CODEX_HOME':str(root/'codex-home'),'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'file','XDG_STATE_HOME':str(root/'state'),'PYTHONUNBUFFERED':'1'}
        for p in (Path(env['HOME']),Path(env['CODEX_HOME'])):p.mkdir()
        version=run([codex,'--version'],env).stdout.strip();receipt['codex_version']=version;save()
        if not re.search(r'\b0\.160\.1\b',version): raise ValueError('unexpected Codex CLI version')
        project=root/'project';project.mkdir();ledger=project/'.vince/tasks/active/example/verification-ledger.md';ledger.parent.mkdir(parents=True)
        ledger.write_text('Title: PRIVATE-FICTION-EXAMPLE\nRepo(s): fictional/demo\nProfile: fictional\n## Contract\n| AC-1 | HIDDEN-FICTION-CRITERION | test | BLOCKED |\n## Resume\nExample\nBaseline\n')
        marker=project/'owner-data.txt';marker.write_text('fictional marker preserved\n');before={p:digest(p) for p in (ledger,marker)}
        profile=root/'profile.md';profile.write_text('fictional profile\n');manifest=root/'manifest.json';manifest.write_text('{}\n')
        env['VINCE_ALLOWED_ROOTS']=str(project)
        def g(*args): return run(['git',*args],env).stdout.strip()
        g('init','-q',str(project)); repo=root/'source';repo.mkdir();g('init','-q','-b','main',str(repo));g('-C',str(repo),'config','user.name','Fictional fixture');g('-C',str(repo),'config','user.email','fixture@example.invalid')
        def replace(src):
            for p in repo.iterdir():
                if p.name=='.git':continue
                if p.is_dir():shutil.rmtree(p)
                else:p.unlink()
            for p in src.iterdir():
                if p.is_dir():shutil.copytree(p,repo/p.name)
                else:shutil.copy2(p,repo/p.name)
            g('-C',str(repo),'add','-A');g('-C',str(repo),'commit','-qm','fictional package snapshot')
            return g('-C',str(repo),'rev-parse','HEAD')
        old_commit=replace(old);g('-C',str(repo),'tag','known-good')
        remote=root/'remote.git';g('clone','-q','--bare',str(repo),str(remote)); fake='https://vince-fixture.invalid/remote.git'
        env.update({'GIT_CONFIG_COUNT':'1','GIT_CONFIG_KEY_0':'url.'+remote.as_uri()+'.insteadOf','GIT_CONFIG_VALUE_0':fake})
        def cli(*args):return run([codex,'plugin',*args],env)
        spec=importlib.util.spec_from_file_location('plugin_smoke',candidate/'scripts/plugin_smoke.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        skills=sorted(p.parent.name for p in (new/'skills').glob('vince-*/SKILL.md'))
        def verify(stage,expected,dashboard):
            matches=list(Path(env['CODEX_HOME']).rglob('0.15.1/scripts/vince.py'))
            if len(matches)!=1:raise RuntimeError(f'{stage}: expected one version cache, found {len(matches)}')
            installed=matches[0].parent.parent
            names=[p.relative_to(expected).as_posix() for p in expected.rglob('*') if p.is_file()]
            for name in names:
                if not (installed/name).is_file() or (installed/name).read_bytes()!=(expected/name).read_bytes():raise RuntimeError(f'{stage}: installed {name} differs from expected package; possible same-version cache collision')
            if stage=='rollback':
                old_names={p.relative_to(old).as_posix() for p in old.rglob('*') if p.is_file()}
                extra=[p.relative_to(new).as_posix() for p in new.rglob('*') if p.is_file() and p.relative_to(new).as_posix() not in old_names and (installed/p.relative_to(new)).exists()]
                if extra:raise RuntimeError(f'rollback: candidate-only package file remains: {extra[0]}')
            module.native_probe(str(codex),env,project,'0.15.1',skills)
            health=run([sys.executable,installed/'scripts/vince.py','health','--profile',profile,'--manifest',manifest,'--task-root',project/'.vince/tasks'],env,False)
            try: found=json.loads(health.stdout)['tasks']
            except (ValueError,KeyError):raise RuntimeError(f'{stage}: installed task lookup unavailable')
            if not any(task.get('task')=='example' for task in found):raise RuntimeError(f'{stage}: fictional task missing from installed lookup')
            help_result=run([sys.executable,installed/'scripts/vince.py','dashboard','--help'],env,False)
            if (help_result.returncode==0)!=dashboard:raise RuntimeError(f'{stage}: dashboard availability mismatch')
            if dashboard:
                proc=subprocess.Popen([sys.executable,str(installed/'scripts/vince.py'),'dashboard','--workspace',str(project),'--port','0'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                try:
                    if not select.select([proc.stdout],[],[],15)[0]:raise RuntimeError('dashboard startup timed out')
                    line=proc.stdout.readline();match=re.search(r'http://127\.0\.0\.1:(\d+)/',line)
                    if not match:raise RuntimeError('dashboard loopback startup failed')
                    origin='http://127.0.0.1:'+match.group(1)
                    port=int(match.group(1));listeners=[]
                    for table in ('/proc/net/tcp','/proc/net/tcp6'):
                        for row in Path(table).read_text().splitlines()[1:]:
                            cols=row.split()
                            if cols[3]=='0A' and cols[1].endswith(f':{port:04X}'):listeners.append((table,cols[1]))
                    if listeners!=[('/proc/net/tcp',f'0100007F:{port:04X}')]:raise RuntimeError('dashboard listener not exclusively IPv4 loopback')
                    with urllib.request.urlopen(origin+'/api/workspaces',timeout=5) as r:choices=json.load(r)['workspaces']
                    if len(choices)!=1:raise RuntimeError('workspace selection mismatch')
                    with urllib.request.urlopen(origin+'/api/status?workspace='+choices[0]['id'],timeout=5) as r:body=r.read().decode()
                    if 'PRIVATE-FICTION' in body or 'HIDDEN-FICTION' in body or 'display_detail' in body or 'fixture_detail' in body:raise RuntimeError('redaction failure')
                    if len(json.loads(body)['tasks'])!=1:raise RuntimeError('task lookup failed')
                    for path,headers,status in [('/api/status?workspace=unknown',{},404),('/api/status?workspace='+choices[0]['id'],{'Host':'example.invalid'},403)]:
                        try:
                            urllib.request.urlopen(urllib.request.Request(origin+path,headers=headers),timeout=5)
                        except urllib.error.HTTPError as exc:
                            if exc.code==status:continue
                            raise
                        raise RuntimeError(f'unexpected success for scoped request expecting {status}')
                finally:
                    proc.terminate();proc.wait(timeout=5)
            if any(digest(p)!=h for p,h in before.items()):raise RuntimeError('fictional project data changed')
            receipt['stages'][stage]={'status':'passed','checked_package_files':'matched','host_discovery':'passed','dashboard':'redacted scoped lookup passed' if dashboard else 'absent','ledger_and_marker':'preserved'};save()
        cli('marketplace','add',fake,'--ref','main','--json');cli('add','vince-gate@vince-gate','--json');verify('prior',old,False)
        new_commit=replace(new);g('-C',str(repo),'push','-q',str(remote),f'{new_commit}:refs/heads/main')
        upgrade_error=None
        try:
            cli('marketplace','upgrade','vince-gate','--json');cli('add','vince-gate@vince-gate','--json');verify('candidate',new,True)
        except Exception as exc:
            upgrade_error=str(exc);receipt['stages']['candidate']={'status':'failed','error':upgrade_error};save()
        try:
            cli('marketplace','remove','vince-gate');cli('marketplace','add',fake,'--ref','known-good','--json');cli('add','vince-gate@vince-gate','--json');verify('rollback',old,False)
        except Exception as exc:
            receipt['stages']['rollback']={'status':'failed','error':str(exc)};save()
        if upgrade_error or receipt['stages']['rollback']['status']!='passed':raise RuntimeError('native lifecycle did not complete all stages')
        receipt.update({'status':'passed','prior_zip_sha256':expected_old,'candidate_zip_sha256':expected_new,'package_versions':['0.15.1','0.15.1','0.15.1'],'marketplace':'isolated local git rewrite','prior_commit_fixture':old_commit,'candidate_commit_fixture':new_commit})
except Exception as exc:
    receipt['status']='failed';receipt['error']=str(exc);save();print(json.dumps(receipt,indent=2));sys.exit(1)
save();print(json.dumps(receipt,indent=2))
