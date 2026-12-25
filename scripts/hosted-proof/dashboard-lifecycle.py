#!/usr/bin/env python3
"""Hosted-only fictional clean ZIP replacement/rollback, not native Codex upgrade."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

prior_zip, candidate_zip = map(Path, sys.argv[1:3])

def unpack(archive, destination):
    destination.mkdir()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            target=(destination/info.filename).resolve()
            if destination.resolve() not in target.parents or (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('unsafe package member')
        z.extractall(destination)

def dashboard_available(root):
    run=subprocess.run([sys.executable,str(root/'scripts/vince.py'),'dashboard','--help'],capture_output=True,text=True,timeout=15)
    return run.returncode == 0

with tempfile.TemporaryDirectory(prefix='vince-fictional-lifecycle-') as raw:
    root=Path(raw);workspace=root/'fictional-workspace';workspace.mkdir()
    marker=workspace/'owner-data.txt';marker.write_text('fictional owner data preserved\n')
    before=hashlib.sha256(marker.read_bytes()).hexdigest()
    install=root/'installed';new=root/'candidate-stage';saved=root/'prior-saved';used=root/'candidate-used'
    unpack(prior_zip,install);unpack(candidate_zip,new)
    prior_version=(install/'VERSION').read_text().strip();candidate_version=(new/'VERSION').read_text().strip()
    if dashboard_available(install): raise RuntimeError('prior package unexpectedly has dashboard')
    (install/'old-only-fixture').write_text('stale installation file')
    install.rename(saved);new.rename(install)
    if not dashboard_available(install): raise RuntimeError('candidate dashboard command unavailable')
    if (install/'old-only-fixture').exists(): raise RuntimeError('stale installation content survived replacement')
    if hashlib.sha256(marker.read_bytes()).hexdigest()!=before: raise RuntimeError('workspace changed during replacement')
    install.rename(used);saved.rename(install)
    if dashboard_available(install): raise RuntimeError('prior dashboard unexpectedly available after rollback')
    if hashlib.sha256(marker.read_bytes()).hexdigest()!=before: raise RuntimeError('workspace changed during rollback')
    print(json.dumps({'status':'passed','method':'isolated clean ZIP directory replacement and rollback',
                      'prior_version':prior_version,'candidate_version':candidate_version,
                      'same_version_cache_risk':prior_version==candidate_version,
                      'prior_dashboard':'absent','candidate_dashboard':'present','rollback_dashboard':'absent',
                      'fictional_workspace':'preserved','native_codex_install_upgrade_rollback':'not_run'},sort_keys=True))
