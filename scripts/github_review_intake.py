"""Classify caller-supplied GitHub-shaped review claims, never authenticate them."""
from __future__ import annotations

from datetime import datetime
import re

FIELDS = {'repository_id', 'repository', 'pull_number', 'candidate', 'author_id',
          'implementer_ids', 'reviewer_id', 'authorized_reviewer_ids'}


def positive_id(value):
    return type(value) is int and value > 0


def classify(snapshot, context):
    def rejected(reason):
        return {'status': 'rejected', 'reason': reason}
    def unavailable(reason='unavailable'):
        return {'status': 'unverified', 'reason': reason}
    if not isinstance(snapshot, dict) or type(snapshot.get('schema_version')) is not int or snapshot.get('schema_version') != 1:
        return unavailable()
    if snapshot.get('source') != 'caller_supplied' or snapshot.get('complete') is not True:
        return unavailable()
    if not isinstance(context, dict) or set(context) != FIELDS:
        return unavailable()
    repo_id, number = context['repository_id'], context['pull_number']
    author, reviewer = context['author_id'], context['reviewer_id']
    repo, candidate = context['repository'], context['candidate']
    implementers, authorized = context['implementer_ids'], context['authorized_reviewer_ids']
    if (not all(positive_id(v) for v in (repo_id, number, author, reviewer))
        or not isinstance(repo, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo)
        or not isinstance(candidate, str) or not re.fullmatch(r'[0-9a-f]{40}', candidate)
        or not isinstance(implementers, list) or not implementers or not all(map(positive_id, implementers))
        or len(set(implementers)) != len(implementers) or author not in implementers
        or not isinstance(authorized, list) or not all(map(positive_id, authorized))
        or len(set(authorized)) != len(authorized)):
        return unavailable()
    if reviewer not in authorized:
        return rejected('unauthorized')
    if reviewer in implementers:
        return rejected('self_review')
    repository, pull, reviews = snapshot.get('repository'), snapshot.get('pull'), snapshot.get('reviews')
    if not isinstance(repository, dict) or not isinstance(pull, dict) or not isinstance(reviews, list):
        return unavailable()
    base = pull.get('base'); base_repo = base.get('repo') if isinstance(base, dict) else None
    if (not positive_id(repository.get('id')) or not positive_id(pull.get('number'))
        or not isinstance(base_repo, dict) or not positive_id(base_repo.get('id'))):
        return unavailable()
    if (repository.get('id') != repo_id or not isinstance(repository.get('full_name'), str)
        or repository['full_name'].casefold() != repo.casefold() or pull.get('number') != number
        or base_repo.get('id') != repo_id):
        return rejected('scope_mismatch')
    user, head = pull.get('user'), pull.get('head')
    if not isinstance(user, dict) or not positive_id(user.get('id')) or not isinstance(head, dict):
        return unavailable()
    if user['id'] != author:
        return rejected('author_mismatch')
    if not isinstance(head.get('sha'), str) or not re.fullmatch(r'[0-9a-f]{40}', head['sha']):
        return unavailable()
    if head['sha'] != candidate:
        return rejected('stale_candidate')
    expected_url = f'https://api.github.com/repos/{repo}/pulls/{number}'.casefold()
    seen, selected = set(), []
    for row in reviews:
        if not isinstance(row, dict) or not positive_id(row.get('id')) or row['id'] in seen:
            return unavailable()
        seen.add(row['id'])
        url, actor = row.get('pull_request_url'), row.get('user')
        if not isinstance(url, str) or url.casefold() != expected_url:
            return rejected('scope_mismatch')
        if not isinstance(actor, dict) or not positive_id(actor.get('id')):
            return unavailable()
        try:
            raw = row.get('submitted_at')
            stamp = datetime.strptime(raw, '%Y-%m-%dT%H:%M:%SZ')
            if stamp.strftime('%Y-%m-%dT%H:%M:%SZ') != raw:
                return unavailable()
        except (TypeError, ValueError):
            return unavailable()
        if actor['id'] == reviewer:
            selected.append((stamp, row))
    if not selected:
        return unavailable('missing_review')
    selected.sort(key=lambda pair: pair[0], reverse=True)
    if len(selected) > 1 and selected[0][0] == selected[1][0]:
        return unavailable()
    review = selected[0][1]
    state = review.get('state')
    if state == 'DISMISSED':
        return rejected('dismissed')
    if state != 'APPROVED':
        return rejected('not_approved') if isinstance(state, str) else unavailable()
    commit = review.get('commit_id')
    if not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit):
        return unavailable()
    if commit != candidate:
        return rejected('stale_review')
    return {'status': 'unverified_provenance', 'reason': 'consistent_claims'}
