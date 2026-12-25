"""Local, advisory, read-only workspace dashboard."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import stat
import unicodedata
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
FICTIONAL_LONG_MARKER = 'X' * 200
FICTIONAL_LONG_TITLE = 'Prepare the fictional release workbench for a detailed review of long content and supported verification states'
FICTIONAL_LONG_CRITERION = 'A fictional failed check with a long safe marker ' + FICTIONAL_LONG_MARKER
FICTIONAL_LONG_LEDGER = (('Title: ' + FICTIONAL_LONG_TITLE + '\n'
    + 'Repo(s): fictional/demo\nProfile: fictional\nCandidate SHA: ' + 'a' * 40 + '\n'
    + 'Reviewer verdict: FAIL\nEvent timestamp: 2026-12-25T10:00:00Z\n## Contract\n'
    + '| AC-1 | ' + FICTIONAL_LONG_CRITERION + ' | synthetic | RED |\n'
    + '| DOD-1 | Review the fictional result before marking the task complete | synthetic | BLOCKED |\n'
    + '## Resume\nExample only\nBaseline\n').encode('utf-8'))
FICTIONAL_LONG_DETAIL = {'title': FICTIONAL_LONG_TITLE, 'criteria': {
    'AC-1': FICTIONAL_LONG_CRITERION,
    'DOD-1': 'Review the fictional result before marking the task complete'}}
FICTIONAL_FIXTURES = {FICTIONAL_LEDGER: FICTIONAL_DETAIL, FICTIONAL_LONG_LEDGER: FICTIONAL_LONG_DETAIL}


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


def safe_display_text(value: str, limit: int = 320) -> str | None:
    """Conservatively admit plain labels; this cannot detect every secret."""
    if not isinstance(value, str):
        return None
    value = unicodedata.normalize('NFKC', value).strip()
    if not value or len(value) > limit or unicodedata.category(value[0])[0] not in ('L', 'N'):
        return None
    for index, char in enumerate(value):
        category = unicodedata.category(char)[0]
        if category in ('L', 'N') or char in " ,.'()_&+-":
            continue
        if category == 'M' and index > 0 and unicodedata.category(value[index - 1])[0] in ('L', 'M') and not unicodedata.name(value[index - 1], '').startswith('LATIN'):
            continue
        return None
    folded = ''.join(char for char in unicodedata.normalize('NFKD', value).casefold() if unicodedata.category(char)[0] != 'M')
    if re.search(r'(?i)(?:secret|password|passwd|token|bearer|credential|api[ _-]?key|authorization|private[ _-]?key|gh[pousr]_|github_pat_|mot[ _-]+de[ _-]+passe|пароль|\b(?:pin|sudo|curl|wget|bash|powershell|export|python3?|npm|npx|node|pip3?|git|make|cat|sh|aws|psql|kubectl|docker|rm|ls|sed|go|java|echo|chmod|dd|env|envrun|terraform|ruby|touch|mv|scp)\b)', folded):
        return None
    if re.search(r'(?i)\b(?:AKIA|ASIA)[A-Z0-9]{8,}\b|\d{6,}|\b[A-Za-z0-9_-]+\.(?:env|json|toml|ya?ml|ini|conf|cfg|sh|py|js|tsx?|txt|log|pem|key|sql|csv)\b', value):
        return None
    if re.search(r'(?i)\b(?=[A-Za-z0-9_-]{8,}\b)(?=[A-Za-z0-9_-]*[a-z])(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]+\b', value):
        return None
    if re.search(r'[A-Za-z0-9]{32,}', value):
        return None
    for word in re.findall(r'[^\W_]+', value, re.UNICODE):
        scripts = set()
        for char in word:
            if unicodedata.category(char).startswith('L'):
                prefix = unicodedata.name(char, '').split(' ', 1)[0]
                scripts.add('JAPANESE' if prefix in ('CJK', 'HIRAGANA', 'KATAKANA') else prefix)
        if len(scripts) > 1:
            return None
    return value


def unfenced_lines(text: str):
    fence_char = None
    fence_length = 0
    in_comment = False
    prefix = r'^[ \t]*(?:(?:>|[-+*]|\d+[.)])[ \t]+)*'
    for line in text.splitlines():
        if in_comment:
            if '-->' in line:
                in_comment = False
            continue
        if '<!--' in line:
            if '-->' not in line.split('<!--', 1)[1]:
                in_comment = True
            continue
        if fence_char is None:
            opening = re.match(prefix + r'(`{3,}|~{3,})', line)
            if opening:
                fence_char = opening.group(1)[0]
                fence_length = len(opening.group(1))
                continue
            yield line
        elif re.fullmatch(prefix + re.escape(fence_char) + '{' + str(fence_length) + r',}[ \t]*', line):
            fence_char = None
            fence_length = 0


def ambiguous_markup(text: str) -> bool:
    # Unsupported raw HTML and container-scoped fences fail closed, including
    # when they occur in a later section, rather than guessing Markdown nesting.
    return '<' in text or bool(re.search(r'(?m)^[ \t]*(?:(?:>|[-+*]|\d+[.)])[ \t]+)+(?:`{3,}|~{3,})', text))


def readable_title(text: str) -> tuple[str | None, str]:
    if ambiguous_markup(text):
        return None, 'hidden'
    preamble = []
    saw_heading = False
    for line in unfenced_lines(text):
        if re.match(r'^ {0,3}(?:=+|-+)[ \t]*$', line):
            break
        if re.match(r'^ {0,3}#{1,6}[ \t]+', line):
            is_ledger_heading = bool(re.match(r'^#[ \t]+.+?[ \t]+Verification Ledger[ \t]*$', line, re.I))
            if saw_heading and is_ledger_heading:
                return None, 'hidden'
            if saw_heading or not is_ledger_heading:
                break
            saw_heading = True
        preamble.append(line)
    titles = [m.group(1).strip() for line in preamble
              if (m := re.match(r'^Title[ \t]*:[ \t]*(.*)$', line, re.I))]
    headings = [m.group(1).strip() for line in preamble
                if (m := re.match(r'^#[ \t]+(.+?)[ \t]+Verification Ledger[ \t]*$', line, re.I))]
    if len(titles) > 1 or len(headings) > 1:
        return None, 'hidden'
    if titles and headings and not re.fullmatch(r'(?i)(?:[A-Z]{1,8}-\d+|[0-9a-f]{32,})', headings[0]):
        if unicodedata.normalize('NFKC', titles[0]).casefold() != unicodedata.normalize('NFKC', headings[0]).casefold():
            return None, 'hidden'
    raw = titles[0] if titles else headings[0] if headings else ''
    if not raw:
        return None, 'missing'
    if re.fullmatch(r'(?i)(?:[A-Z]{1,8}-\d+|[0-9a-f]{32,})', raw):
        return None, 'missing'
    title = safe_display_text(raw, 160)
    return (title, 'available') if title else (None, 'hidden')


def readable_contract_scope(text: str) -> list[dict] | None:
    """Return a single supported Contract section, or None when ambiguous."""
    if ambiguous_markup(text):
        return None
    sections = []
    current = None
    for line in unfenced_lines(text):
        if line.startswith(('    ', '\t')):
            continue
        if re.match(r'^ {0,3}(?:=+|-+)[ \t]*$', line):
            current = None
            continue
        heading = re.match(r'^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*$', line)
        if heading:
            if heading.group(1) == '##' and heading.group(2).strip().casefold() == 'contract':
                current = []
                sections.append(current)
            else:
                current = None
            continue
        if current is not None and line.startswith('|'):
            current.append(line)
    if len(sections) != 1:
        return None
    rows = resume.contract_rows('\n'.join(sections[0]))
    ids = [row['id'].casefold() for row in rows]
    return rows if len(ids) == len(set(ids)) else None


def readable_contract_rows(text: str) -> list[dict]:
    return readable_contract_scope(text) or []


def model(workspace: Path, key: bytes, fixture_detail: bool = False, readable: bool = False) -> dict:
    root = workspace.resolve()
    result = {'schema_version': 1, 'state': 'ok', 'tasks': [], 'privacy': 'Task labels are anonymous. Requirements, commands, notes and paths are withheld.'}
    if readable:
        result.update(display_mode='readable', privacy='Opt-in readable labels are filtered locally; filtering may miss sensitive content.')
    elif fixture_detail:
        result.update(display_mode='fictional', privacy='Only predefined fictional fixture text is displayed; real task text remains hidden.')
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
                strict_rows = readable_contract_scope(a['text']) if content not in FICTIONAL_FIXTURES else a['rows']
                summary_consistent = (strict_rows is not None and strict_rows == a['rows'] and
                                      all(row['status'] in STATUSES for row in strict_rows))
                source_rows = strict_rows or []
                for row in source_rows:
                    status = row['status'] if row['status'] in STATUSES else 'UNAVAILABLE'
                    identifier = row['id'].upper() if re.fullmatch(r'(?:AC|DOD)-[0-9]{1,6}', row['id'], re.I) else 'Criterion'
                    item = {'id': identifier, 'status': status}
                    if readable:
                        item['display_label'] = safe_display_text(row['requirement'])
                    rows.append(item)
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
                if not summary_consistent:
                    base['state'] = 'unavailable'
                    base['gap_count'] = None
                    base['summary_source'] = 'Unavailable: ledger projection, Contract scope or status is ambiguous.'
                if readable:
                    title, title_state = readable_title(a['text'])
                    base['display_detail'] = {'title': title, 'title_state': title_state, 'source': 'ledger'}
                if fixture_detail and content in FICTIONAL_FIXTURES:
                    base['fixture_detail'] = FICTIONAL_FIXTURES[content]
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
          workspace_labels: list[str] | None = None, fixture_detail_workspace: Path | None = None,
          readable_workspace: Path | None = None) -> int:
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
    readable_root = readable_workspace.expanduser().resolve() if readable_workspace is not None else None
    if readable_root is not None and readable_root not in workspaces:
        print('Readable workspace must be explicitly allowlisted.')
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
                body, kind = json.dumps(model(allowed[selected], key, fixture_detail=allowed[selected] == fixture_root, readable=allowed[selected] == readable_root)).encode(), 'application/json; charset=utf-8'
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
