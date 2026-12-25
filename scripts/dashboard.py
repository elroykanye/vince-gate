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
from urllib.parse import parse_qs, urlsplit

import resume

STATUSES = {'PROVEN', 'NOT-PROVEN', 'RED', 'GREEN', 'TAMPER-PASSED', 'BLOCKED'}


MAX_LEDGER_BYTES = 1024 * 1024

# Only this fixed, public synthetic ledger is eligible for readable fixture text.
# Never reflect arbitrary input from a workspace into the response.
FICTIONAL_LEDGER = (b'Repo(s): fictional/demo\nProfile: fictional\n'
                    b'| AC-1 | Confirm the example check | synthetic | PROVEN |\n'
                    b'| DOD-1 | Record the example outcome | synthetic | BLOCKED |\n'
                    b'## Resume\nExample only\nBaseline\n')
FICTIONAL_DETAIL = {'title': 'Example release checklist', 'criteria': {
    'AC-1': 'Confirm the example check', 'DOD-1': 'Record the example outcome'}}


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


def model(workspace: Path, key: bytes, fixture_detail: bool = False) -> dict:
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
                if fixture_detail and content == FICTIONAL_LEDGER:
                    base['fixture_detail'] = FICTIONAL_DETAIL
                    result['privacy'] = 'Only predefined fictional fixture text is displayed; real task text remains hidden.'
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


ASSET_ROOT = Path(__file__).resolve().parent.parent / "assets" / "dashboard" / "browser"


def serve(workspace: Path | list[Path], port: int, open_browser: bool = False,
          workspace_labels: list[str] | None = None, fixture_detail_workspace: Path | None = None) -> int:
    if not all(hasattr(os, name) for name in ('O_NOFOLLOW', 'O_DIRECTORY', 'getuid')) or os.open not in os.supports_dir_fd:
        print('Dashboard requires Linux/POSIX directory and no-follow support.')
        return 2
    workspaces = [workspace] if isinstance(workspace, Path) else workspace
    if not workspaces or any(not item.is_dir() for item in workspaces):
        print('Workspace is not an accessible directory.')
        return 2
    workspaces = [item.resolve() for item in workspaces]
    if len(set(workspaces)) != len(workspaces):
        print('Workspace paths must be distinct.')
        return 2
    fixture_root = fixture_detail_workspace.expanduser().resolve() if fixture_detail_workspace is not None else None
    if fixture_root is not None and fixture_root not in workspaces:
        print('Fixture detail workspace must be explicitly allowlisted.')
        return 2
    if workspace_labels is not None and (len(workspace_labels) != len(workspaces) or
            len(set(workspace_labels)) != len(workspace_labels) or
            any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}', label) for label in workspace_labels)):
        print('Provide one distinct short workspace label per workspace; paths are not allowed.')
        return 2
    try:
        key = identity_key()
    except OSError:
        print('Cannot access a private dashboard identity key.')
        return 2
    labels = workspace_labels or [f'Workspace {index}' for index in range(1, len(workspaces) + 1)]
    choices = [{'id': task_id(key, root, ''), 'label': label}
               for root, label in zip(workspaces, labels)]
    allowed = {choice['id']: root for choice, root in zip(choices, workspaces)}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # Reject DNS rebinding and paths outside the two fixed routes.
            if self.headers.get('Host') not in {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}:
                self.send_error(403); return
            parsed = urlsplit(self.path)
            path = parsed.path
            if path == '/api/workspaces':
                body, kind = json.dumps({'workspaces': choices}).encode(), 'application/json; charset=utf-8'
            elif path == '/api/status':
                params = parse_qs(parsed.query, keep_blank_values=True)
                if set(params) - {'workspace'} or len(params.get('workspace', [])) > 1:
                    self.send_error(400); return
                selected = params.get('workspace', [choices[0]['id']])[0]
                if selected not in allowed:
                    self.send_error(404); return
                body, kind = json.dumps(model(allowed[selected], key, fixture_detail=allowed[selected] == fixture_root)).encode(), 'application/json; charset=utf-8'
            elif path == '/' or re.fullmatch(r'/[A-Za-z0-9_.-]+\.(?:js|css)', path):
                name = 'index.html' if path == '/' else path[1:]
                asset = ASSET_ROOT / name
                try:
                    if asset.is_symlink() or not asset.is_file():
                        raise FileNotFoundError()
                    body = asset.read_bytes()
                except OSError:
                    self.send_error(404); return
                kind = ('text/html; charset=utf-8' if name.endswith('.html') else
                        'text/css; charset=utf-8' if name.endswith('.css') else
                        'application/javascript; charset=utf-8')
            else:
                self.send_error(404); return
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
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
