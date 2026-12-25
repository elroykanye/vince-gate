"""Bounded read-only gh collection; output is never authenticated evidence.

The executor seam is intentionally injectable for synthetic tests. A successful
command, a /user response, pagination or a caller's context does not establish
trusted provider provenance or independent reviewer authorization.
"""
from __future__ import annotations

import json
import os
import re
import selectors
import signal
import subprocess
import time

from .github_review_intake import classify, positive_id
from .portable_cli import _unique_pairs

MAX_BYTES = 1024 * 1024
MAX_PAGES = 10
TIMEOUT_SECONDS = 20


def _read_only_command(argv):
    prefix = ['gh', 'api', '--hostname', 'github.com', '--method', 'GET']
    if not isinstance(argv, list) or argv[:6] != prefix:
        return False
    if len(argv) == 7 and argv[6] == 'user':
        return True
    if len(argv) == 7:
        path, suffix = argv[6], r'(?:/pulls/[1-9][0-9]*)?'
    elif len(argv) == 9 and argv[6:8] == ['--paginate', '--slurp']:
        path, suffix = argv[8], r'/pulls/[1-9][0-9]*/reviews\?per_page=100'
    else:
        return False
    if not isinstance(path, str):
        return False
    match = re.fullmatch(r'repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)' + suffix, path)
    return bool(match and all(part not in ('.', '..') for part in match.groups()))


def run_gh(argv):
    """Run fixed GET argv with bounded output and time on POSIX hosts."""
    if os.name != 'posix' or not _read_only_command(argv):
        raise ValueError('unavailable')
    env = dict(os.environ, GH_PROMPT_DISABLED='1', GH_PAGER='cat')
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, env=env, start_new_session=True)
    selector = selectors.DefaultSelector()
    data = bytearray()
    deadline = time.monotonic() + TIMEOUT_SECONDS
    completed = False
    try:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise ValueError('unavailable')
            chunk = os.read(process.stdout.fileno(), min(65536, MAX_BYTES + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError('unavailable')
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError('unavailable')
        try:
            process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise ValueError('unavailable') from None
        if process.returncode != 0:
            raise ValueError('unavailable')
        completed = True
        return bytes(data)
    finally:
        # A child may retain stdout after gh exits; terminate our isolated group.
        if not completed:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if process.poll() is None:
            process.wait()
        selector.close()
        process.stdout.close()


def _parse(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError('unavailable')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('invalid JSON')))


def _pages(value):
    if (not isinstance(value, list) or not value or len(value) > MAX_PAGES
        or any(not isinstance(page, list) or len(page) > 100 for page in value)
        or any(len(page) != 100 for page in value[:-1]) or len(value[-1]) == 100):
        raise ValueError('unavailable')
    rows = []
    for page in value:
        for row in page:
            if not isinstance(row, dict):
                raise ValueError('unavailable')
            user = row.get('user')
            rows.append({'id': row.get('id'), 'user': {'id': user.get('id')} if isinstance(user, dict) else None,
                         'state': row.get('state'), 'commit_id': row.get('commit_id'),
                         'submitted_at': row.get('submitted_at'), 'pull_request_url': row.get('pull_request_url')})
    return rows


def _pull(value):
    if not isinstance(value, dict):
        raise ValueError('unavailable')
    base, head, user = value.get('base'), value.get('head'), value.get('user')
    repo = base.get('repo') if isinstance(base, dict) else None
    return {'number': value.get('number'), 'base': {'repo': {'id': repo.get('id')} if isinstance(repo, dict) else None},
            'head': {'sha': head.get('sha')} if isinstance(head, dict) else None,
            'user': {'id': user.get('id')} if isinstance(user, dict) else None}


def inspect_with_executor(context, executor):
    """Collect only fixed GitHub.com GET routes and return an advisory result.

    `executor` is injectable and may fabricate anything. Context, including actor
    IDs and authorization, is supplied by the caller. No return value authenticates
    provider identity, complete pagination, trusted freshness, or independence.
    """
    unavailable = {'status': 'unverified', 'reason': 'unavailable'}
    if not isinstance(context, dict):
        return unavailable
    repo, number = context.get('repository'), context.get('pull_number')
    if (not isinstance(repo, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo)
        or any(part in ('.', '..') for part in repo.split('/')) or not positive_id(number)):
        return unavailable
    prefix = ['gh', 'api', '--hostname', 'github.com', '--method', 'GET']
    path = f'repos/{repo}/pulls/{number}'
    def fetch(argv):
        try:
            return _parse(executor(argv))
        except Exception:
            # The executor is a trust boundary; never expose its error details.
            raise ValueError('unavailable') from None
    try:
        user = fetch(prefix + ['user'])
        if not isinstance(user, dict) or not positive_id(user.get('id')):
            return unavailable
        repository = fetch(prefix + [f'repos/{repo}'])
        before = _pull(fetch(prefix + [path]))
        reviews_args = prefix + ['--paginate', '--slurp', path + '/reviews?per_page=100']
        first = _pages(fetch(reviews_args))
        second = _pages(fetch(reviews_args))
        after = _pull(fetch(prefix + [path]))
        if before != after or first != second:
            return {'status': 'unverified', 'reason': 'snapshot_changed'}
        snapshot = {'schema_version': 1, 'source': 'caller_supplied', 'complete': True,
                    'repository': repository, 'pull': after, 'reviews': second}
        return classify(snapshot, context)
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError, IndexError, KeyError):
        return unavailable
