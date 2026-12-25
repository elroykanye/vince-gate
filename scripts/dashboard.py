"""Local, advisory, read-only workspace dashboard."""
from __future__ import annotations

import json
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import resume

STATUSES = {'PROVEN', 'NOT-PROVEN', 'RED', 'GREEN', 'TAMPER-PASSED', 'BLOCKED'}


def model(workspace: Path) -> dict:
    root = workspace.resolve()
    active = root / '.vince' / 'tasks' / 'active'
    result = {'schema_version': 1, 'state': 'ok', 'tasks': [], 'privacy': 'Task labels are anonymous. Requirements, commands, notes and paths are withheld.'}
    try:
        if not active.exists():
            result['state'] = 'empty'
            return result
        if not active.resolve().is_relative_to(root) or not active.is_dir():
            result['state'] = 'error'
            return result
        entries = sorted(active.iterdir(), key=lambda p: p.name)
    except OSError:
        result['state'] = 'error'
        return result
    for entry in entries:
        try:
            if entry.is_symlink() or not entry.is_dir() or not entry.resolve().is_relative_to(active.resolve()):
                continue
            ledger = entry / 'verification-ledger.md'
            if ledger.is_symlink() or not ledger.resolve().is_relative_to(entry.resolve()):
                continue
            if not ledger.exists():
                continue
            a = resume.analyse(entry)
            rows = []
            for row in a['rows']:
                status = row['status'] if row['status'] in STATUSES else 'UNAVAILABLE'
                identifier = row['id'].upper() if re.fullmatch(r'(?:AC|DOD)-[0-9]{1,6}', row['id'], re.I) else 'Criterion'
                rows.append({'id': identifier, 'status': status})
            projected = resume.projection(a)
            revision = None
            for label in ('Candidate revision', 'Candidate SHA', 'Revision', 'Commit'):
                value = resume.header_value(a['text'], label).strip(' `')
                if re.fullmatch(r'[0-9a-fA-F]{40}', value):
                    revision = value.lower()
                    break
            result['tasks'].append({'label': f"Task {len(result['tasks']) + 1}", 'state': projected['status'], 'criteria': rows, 'gap_count': projected['gap_count'], 'recorded_review': projected['recorded_review'], 'review_source': 'Ledger header; not independently verified', 'recorded_revision': revision, 'revision_source': 'Ledger header' if revision else 'Unavailable', 'timestamp': None, 'timestamp_source': 'Unavailable'})
        except (OSError, UnicodeError, ValueError):
            result['tasks'].append({'label': f"Task {len(result['tasks']) + 1}", 'state': 'error', 'criteria': [], 'gap_count': None, 'recorded_review': None, 'review_source': 'Unavailable', 'recorded_revision': None, 'revision_source': 'Unavailable', 'timestamp': None, 'timestamp_source': 'Unavailable'})
    if not result['tasks']:
        result['state'] = 'empty'
    return result


HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Vince dashboard</title><style>
:root{font:16px system-ui;color:#172337;background:#f3f5f9}body{margin:0}header{background:#172337;color:white;padding:1.4rem max(1rem,calc((100% - 1100px)/2))}main{max-width:1100px;margin:auto;padding:1rem}h1{margin:.2rem 0}p{line-height:1.5}.notice{background:#fff7df;border-left:4px solid #9a6c00;padding:.8rem}label{font-weight:600}select,button{font:inherit;padding:.55rem;border:1px solid #8a99aa;border-radius:.4rem;background:white;color:#172337}.layout{display:grid;grid-template-columns:minmax(220px,1fr) 2fr;gap:1rem;margin-top:1rem}.panel{background:white;padding:1rem;border:1px solid #d6deea;border-radius:.6rem;min-width:0}ul{padding:0;list-style:none}li button{width:100%;text-align:left;margin:.2rem 0}button:focus-visible,select:focus-visible{outline:3px solid #2967cf;outline-offset:2px}dt{font-weight:600;margin-top:.8rem}dd{margin:0;overflow-wrap:anywhere}.status{color:#45566b}.criteria li{padding:.5rem;border-bottom:1px solid #dde4ee}@media(max-width:650px){.layout{grid-template-columns:1fr}}
</style></head><body><header><h1>Vince dashboard</h1><div>Local workspace · advisory view</div></header><main><p class="notice">Recorded verdicts are claims from the ledger, not independently verified or proof of a passing review for a revision.</p><p id="privacy"></p><label for="filter">Filter tasks </label><select id="filter"><option value="all">All</option><option value="resumable">Resumable</option><option value="incomplete">Incomplete</option><option value="error">Unreadable</option></select><p id="message" role="status">Loading workspace…</p><div class="layout"><section class="panel"><h2>Tasks</h2><ul id="tasks"></ul></section><section class="panel" aria-live="polite"><h2>Task detail</h2><div id="detail">Select a task to inspect its recorded status.</div></section></div></main><script>
let data=[];const list=document.querySelector('#tasks'),detail=document.querySelector('#detail'),message=document.querySelector('#message');function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}function show(t){detail.replaceChildren();detail.append(node('h3',t.label));const dl=document.createElement('dl');for(const [k,v] of [['Status',t.state],['Recorded review',t.recorded_review||'Unavailable'],['Review provenance',t.review_source],['Recorded revision',t.recorded_revision||'Unavailable'],['Revision provenance',t.revision_source],['Timestamp',t.timestamp||'Unavailable'],['Timestamp source',t.timestamp_source],['Resume gaps',t.gap_count??'Unavailable']]){dl.append(node('dt',k),node('dd',String(v)))}detail.append(dl,node('h3','Criteria'));const ul=node('ul','');ul.className='criteria';if(!t.criteria.length)ul.append(node('li','No criteria available.'));for(const c of t.criteria)ul.append(node('li',c.id+' — '+c.status));detail.append(ul)}function render(){list.replaceChildren();let selected=data.filter(t=>document.querySelector('#filter').value==='all'||t.state===document.querySelector('#filter').value);if(!selected.length)list.append(node('li','No tasks match this filter.'));for(const t of selected){const li=document.createElement('li'),b=node('button',t.label+' · '+t.state);b.onclick=()=>show(t);li.append(b);list.append(li)}}document.querySelector('#filter').onchange=render;fetch('/api/status').then(r=>{if(!r.ok)throw Error();return r.json()}).then(d=>{data=d.tasks;document.querySelector('#privacy').textContent=d.privacy;message.textContent=d.state==='error'?'Workspace records could not be read.':d.state==='empty'?'No task ledgers found in this workspace.':'Select a task to inspect its status.';render()}).catch(()=>{message.textContent='Could not load workspace status.'});
</script></body></html>'''


def serve(workspace: Path, port: int, open_browser: bool = False) -> int:
    if not workspace.is_dir():
        print('Workspace is not an accessible directory.')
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
                body, kind = json.dumps(model(workspace)).encode(), 'application/json; charset=utf-8'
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
