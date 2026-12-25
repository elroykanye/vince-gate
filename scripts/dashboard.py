"""Local, advisory, read-only workspace dashboard."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import stat
from datetime import datetime, timezone
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import resume

STATUSES = {'PROVEN', 'NOT-PROVEN', 'RED', 'GREEN', 'TAMPER-PASSED', 'BLOCKED'}


MAX_LEDGER_BYTES = 1024 * 1024


def identity_key() -> bytes:
    """Persist a user-private key outside all workspace records."""
    state = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local' / 'state')) / 'vince-dashboard'
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    key_path = state / 'identity.key'
    flags = os.O_RDONLY | os.O_NOFOLLOW
    try:
        fd = os.open(key_path, flags)
    except FileNotFoundError:
        try:
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            fd = os.open(key_path, flags)
        else:
            try:
                key = os.urandom(32)
                if os.write(fd, key) != len(key):
                    raise OSError('incomplete identity key')
                return key
            finally:
                os.close(fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise OSError('identity key is not a private regular file')
        key = os.read(fd, 33)
        if len(key) != 32:
            raise OSError('invalid identity key')
        return key
    finally:
        os.close(fd)


def task_id(key: bytes, root: Path, name: str) -> str:
    message = os.fsencode(str(root)) + b'\0' + os.fsencode(name)
    return hmac.new(key, message, hashlib.sha256).hexdigest()[:24]


def model(workspace: Path, key: bytes) -> dict:
    root = workspace.resolve()
    result = {'schema_version': 1, 'state': 'ok', 'tasks': [], 'privacy': 'Task labels are anonymous. Requirements, commands, notes and paths are withheld.'}
    dirs = []
    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        dirs.append(fd)
        for component in ('.vince', 'tasks', 'active'):
            fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            dirs.append(fd)
        names = sorted(os.listdir(fd))
        active_fd = fd
    except FileNotFoundError:
        for item in dirs: os.close(item)
        result['state'] = 'empty'
        return result
    except OSError:
        for item in dirs: os.close(item)
        result['state'] = 'error'
        return result
    for item in dirs[:-1]:
        os.close(item)
    try:
        for name in names:
            ident = task_id(key, root, name)
            base = {'id': ident, 'label': 'Task ' + ident, 'state': 'error', 'criteria': [], 'gap_count': None, 'recorded_review': None, 'review_source': 'Unavailable', 'recorded_revision': None, 'revision_source': 'Unavailable', 'timestamp': None, 'timestamp_source': 'Unavailable'}
            task_fd = ledger_fd = None
            try:
                task_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=active_fd)
                try:
                    ledger_fd = os.open('verification-ledger.md', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=task_fd)
                except FileNotFoundError:
                    continue
                info = os.fstat(ledger_fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_LEDGER_BYTES:
                    raise ValueError('invalid ledger')
                with os.fdopen(ledger_fd, 'rb') as stream:
                    ledger_fd = None
                    content = stream.read(MAX_LEDGER_BYTES + 1)
                if len(content) > MAX_LEDGER_BYTES:
                    raise ValueError('oversized ledger')
                a = resume.analyse_text(root, content.decode('utf-8'))
                projected = resume.projection(a)
                rows = []
                for row in a['rows']:
                    status = row['status'] if row['status'] in STATUSES else 'UNAVAILABLE'
                    identifier = row['id'].upper() if re.fullmatch(r'(?:AC|DOD)-[0-9]{1,6}', row['id'], re.I) else 'Criterion'
                    rows.append({'id': identifier, 'status': status})
                revision = None
                for label in ('Candidate revision', 'Candidate SHA', 'Revision', 'Commit'):
                    value = resume.header_value(a['text'], label).strip(' `')
                    if re.fullmatch(r'[0-9a-fA-F]{40}', value):
                        revision = value.lower()
                        break
                stamp = resume.header_value(a['text'], 'Event timestamp').strip(' `')
                timestamp = None
                if re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})', stamp):
                    try:
                        timestamp = datetime.fromisoformat(stamp.replace('Z', '+00:00')).isoformat()
                    except ValueError:
                        pass
                source = 'Recorded event timestamp in ledger' if timestamp else 'Filesystem ledger last modified (fallback; not an event time)'
                if not timestamp:
                    timestamp = datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()
                base.update(state=projected['status'], criteria=rows, gap_count=projected['gap_count'], recorded_review=projected['recorded_review'], review_source='Ledger header; not independently verified' if projected['recorded_review'] else 'Unavailable', recorded_revision=revision, revision_source='Ledger header' if revision else 'Unavailable', timestamp=timestamp, timestamp_source=source)
            except NotADirectoryError:
                continue
            except (OSError, UnicodeError, ValueError, OverflowError):
                pass
            finally:
                if ledger_fd is not None:
                    os.close(ledger_fd)
                if task_fd is not None:
                    os.close(task_fd)
            result['tasks'].append(base)
    finally:
        os.close(active_fd)
    if not result['tasks']:
        result['state'] = 'empty'
    return result


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Vince dashboard</title><style>
:root{font:16px system-ui;color:#172337;background:#f3f5f9}body{margin:0}header{background:#172337;color:white;padding:1.4rem max(1rem,calc((100% - 1100px)/2))}main{max-width:1100px;margin:auto;padding:1rem}h1{margin:.2rem 0}p{line-height:1.5}.notice{background:#fff7df;border-left:4px solid #9a6c00;padding:.8rem}label{font-weight:600}select,button{font:inherit;padding:.55rem;border:1px solid #8a99aa;border-radius:.4rem;background:white;color:#172337}.layout{display:grid;grid-template-columns:minmax(220px,1fr) 2fr;gap:1rem;margin-top:1rem}.panel{background:white;padding:1rem;border:1px solid #d6deea;border-radius:.6rem;min-width:0}ul{padding:0;list-style:none}li button{width:100%;text-align:left;margin:.2rem 0}button:focus-visible,select:focus-visible{outline:3px solid #2967cf;outline-offset:2px}dt{font-weight:600;margin-top:.8rem}dd{margin:0;overflow-wrap:anywhere}.status{color:#45566b}.criteria li{padding:.5rem;border-bottom:1px solid #dde4ee}@media(max-width:650px){.layout{grid-template-columns:1fr}}
</style></head><body><header><h1>Vince dashboard</h1><div>Local workspace · advisory view</div></header><main><p class="notice">Recorded verdicts are claims from the ledger, not independently verified or proof of a passing review for a revision.</p><p id="privacy"></p><label for="filter">Filter tasks </label><select id="filter"><option value="all">All</option><option value="resumable">Resumable</option><option value="incomplete">Incomplete</option><option value="error">Unreadable</option></select><p id="message" role="status">Loading workspace…</p><div class="layout"><section class="panel"><h2>Tasks</h2><ul id="tasks"></ul></section><section class="panel" aria-live="polite"><h2>Task detail</h2><div id="detail">Select a task to inspect its recorded status.</div></section></div></main><script>
let data=[];const list=document.querySelector('#tasks'),detail=document.querySelector('#detail'),message=document.querySelector('#message');function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}function show(t){detail.replaceChildren();detail.append(node('h3',t.label));const dl=document.createElement('dl');for(const [k,v] of [['Status',t.state],['Recorded review',t.recorded_review||'Unavailable'],['Review provenance',t.review_source],['Recorded revision',t.recorded_revision||'Unavailable'],['Revision provenance',t.revision_source],['Timestamp',t.timestamp||'Unavailable'],['Timestamp source',t.timestamp_source],['Resume gaps',t.gap_count??'Unavailable']]){dl.append(node('dt',k),node('dd',String(v)))}detail.append(dl,node('h3','Criteria'));const ul=node('ul','');ul.className='criteria';if(!t.criteria.length)ul.append(node('li','No criteria available.'));for(const c of t.criteria)ul.append(node('li',c.id+' — '+c.status));detail.append(ul)}function render(){list.replaceChildren();let selected=data.filter(t=>document.querySelector('#filter').value==='all'||t.state===document.querySelector('#filter').value);if(!selected.length)list.append(node('li','No tasks match this filter.'));for(const t of selected){const li=document.createElement('li'),b=node('button',t.label+' · '+t.state);b.onclick=()=>show(t);li.append(b);list.append(li)}}document.querySelector('#filter').onchange=render;fetch('/api/status').then(r=>{if(!r.ok)throw Error();return r.json()}).then(d=>{data=d.tasks;document.querySelector('#privacy').textContent=d.privacy;message.textContent=d.state==='error'?'Workspace records could not be read.':d.state==='empty'?'No task ledgers found in this workspace.':'Select a task to inspect its status.';render()}).catch(()=>{message.textContent='Could not load workspace status.'});
</script></body></html>'''


def serve(workspace: Path, port: int, open_browser: bool = False) -> int:
    if not all(hasattr(os, name) for name in ('O_NOFOLLOW', 'O_DIRECTORY', 'getuid')) or os.open not in os.supports_dir_fd:
        print('Dashboard requires Linux/POSIX directory and no-follow support.')
        return 2
    if not workspace.is_dir():
        print('Workspace is not an accessible directory.')
        return 2
    try:
        key = identity_key()
    except OSError:
        print('Cannot access a private dashboard identity key.')
        return 2
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # Reject DNS rebinding and paths outside the two fixed routes.
            if self.headers.get('Host') not in {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}:
                self.send_error(403); return
            path = urlsplit(self.path).path
            if path == '/':
                body, kind = HTML.encode(), 'text/html; charset=utf-8'
            elif path == '/api/status':
                body, kind = json.dumps(model(workspace, key)).encode(), 'application/json; charset=utf-8'
            else:
                self.send_error(404); return
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers(); self.wfile.write(body)
        def log_message(self, *args):
            pass
    try:
        server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    except OSError as exc:
        print(f'Cannot start dashboard: {exc}')
        return 2
    url = f'http://127.0.0.1:{server.server_port}/'
    print(f'Vince dashboard: {url} (Ctrl+C to stop)', flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
