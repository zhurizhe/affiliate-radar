"""Offline source-field screening; cache retains all projected original values."""
import csv
import json
import math
import re
from pathlib import Path

_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_PERCENT = re.compile(r"([0-9]+(?:\.[0-9]+)?)%")
_USD = re.compile(r"\$(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?")


def _text(value):
    return value.strip().casefold()


def _number(value):
    value = value.strip()
    if not _NUMBER.fullmatch(value):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _normalize(raw):
    src = raw['src']
    terms = _text(raw.get('terms', ''))
    kind = _text(raw.get('commission_type', ''))
    partial = 'on some products' in terms
    if src == 'K':
        recurring = {'true': True, 'false': False}.get(_text(raw.get('recurring', '')))
        if partial:
            recurring = None
        percent = _number(raw.get('percent', ''))
        percent_kind = 'fixed' if kind == 'fixed' else 'percent' if percent is not None else 'unknown'
        if percent_kind != 'fixed' and (terms.startswith('up to') or partial):
            percent_kind, percent = 'unknown', None
        network = 'klibon'
        approval = None
        payout = None
    else:
        recurring = {'recurring': True, 'one-time': False}.get(kind)
        rate = raw.get('rate', '').strip()
        match = _PERCENT.fullmatch(rate)
        percent = float(match.group(1)) if match else None
        percent_kind = 'percent' if match else 'fixed' if _USD.fullmatch(rate) else 'unknown'
        network = _text(raw.get('network', '')) or None
        approval = _text(raw.get('approval', '')) or None
        payout = (_number(raw.get('payout_min', ''))
                  if _text(raw.get('payout_currency', '')) == 'usd' else None)
    return {'category': _text(raw.get('category', '')) or None,
            'network': network, 'approval': approval,
            'cookie': _number(raw.get('cookie_days', '')),
            'recurring': recurring, 'percent': percent,
            'percent_kind': percent_kind, 'payout_usd': payout}


def prepare(raw_path: Path, cache_path: Path):
    """Materialize one self-contained JSON cache; do not deduplicate silently."""
    records = []
    seen = set()
    with raw_path.open(encoding='utf-8', newline='') as handle:
        for raw in csv.DictReader(handle, delimiter='\t'):
            if raw['src'] not in ('K', 'O') or not raw['slug']:
                raise ValueError('Invalid source or slug')
            identity = raw['src'] + ':' + raw['slug']
            if identity in seen:
                raise ValueError('Duplicate record: ' + identity)
            seen.add(identity)
            records.append({'id': identity, 'raw': raw, 'normalized': _normalize(raw)})
    with cache_path.open('x', encoding='utf-8') as handle:
        json.dump({'version': 1, 'records': records}, handle, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def run(cache_path: Path, query):
    """Read cache once per call. Unknown required fields remain reviewable."""
    with cache_path.open(encoding='utf-8') as handle:
        cache = json.load(handle)
    if cache['version'] != 1:
        raise ValueError('Unsupported cache version')
    criteria = {key: _text(value) if key in ('category', 'approval', 'network') else value
                for key, value in query.items() if key != 'id'}
    output = []
    for record in cache['records']:
        norm = record['normalized']
        unknown = False
        excluded = False
        for key, target in criteria.items():
            if key in ('category', 'approval', 'network', 'recurring'):
                value = norm[key]
                result = None if value is None else value == target
            elif key == 'cookie_min':
                value = norm['cookie']
                result = None if value is None else value >= target
            elif key == 'payout_usd_max':
                value = norm['payout_usd']
                result = None if value is None else value <= target
            elif key == 'percent_min':
                kind = norm['percent_kind']
                result = (False if kind == 'fixed' else
                          norm['percent'] >= target if kind == 'percent' else None)
            elif key in ('market', 'promotion'):
                # Neither source establishes market or promotion permission.
                result = None
            else:
                raise ValueError('Unsupported filter: ' + key)
            if result is False:
                excluded = True
                break
            if result is None:
                unknown = True
        output.append((record['id'], 'exclude' if excluded else 'review' if unknown else 'match'))
    return output
