"""Offline SQLite baseline. Standard library only; source claims are not verification."""
import csv
import re
import sqlite3
from pathlib import Path

_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_PERCENT = re.compile(r"([0-9]+(?:\.[0-9]+)?)%")
_DOLLAR = re.compile(r"\$(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?")


def _text(value):
    return value.strip().lower() if value and value.strip() else None


def _number(value):
    value = value.strip()
    return float(value) if _NUMBER.fullmatch(value) else None


def _boolean(value):
    if isinstance(value, bool):
        return int(value)
    normalized = str(value).strip().lower()
    if normalized in ('true', '1'):
        return 1
    if normalized in ('false', '0'):
        return 0
    return None


def _normalize(row):
    src = row['src']
    kind = _text(row.get('commission_type', ''))
    terms = (row.get('terms') or '').strip().lower()
    percent = None
    rate_kind = None
    recurring = None
    if src == 'K':
        recurring = _boolean(row.get('recurring', ''))
        if 'on some products' in terms:
            recurring = None
        if kind == 'fixed':
            rate_kind = 'fixed'
        elif kind == 'percent' and not terms.startswith('up to') and 'on some products' not in terms:
            percent = _number(row.get('percent', ''))
            if percent is not None:
                rate_kind = 'percent'
    elif src == 'O':
        recurring = {'recurring': 1, 'one-time': 0}.get(kind)
        rate = row.get('rate', '').strip()
        match = _PERCENT.fullmatch(rate)
        if match:
            percent, rate_kind = float(match.group(1)), 'percent'
        elif _DOLLAR.fullmatch(rate):
            rate_kind = 'fixed'
    else:
        raise ValueError('Unknown source: ' + src)
    payout = None
    if src == 'O' and _text(row.get('payout_currency', '')) == 'usd':
        payout = _number(row.get('payout_min', ''))
    return (
        src + ':' + row['slug'],
        _text(row.get('category', '')),
        'klibon' if src == 'K' else _text(row.get('network', '')),
        None if src == 'K' else _text(row.get('approval', '')),
        _number(row.get('cookie_days', '')),
        payout, recurring, percent, rate_kind,
    )


def prepare(raw_path: Path, cache_path: Path):
    """Materialize raw values and normalized fields in one reopenable database."""
    with raw_path.open(encoding='utf-8', newline='') as handle:
        reader = csv.DictReader(handle, delimiter='\t')
        fields = reader.fieldnames
        if not fields or not {'src', 'slug', 'source_url'}.issubset(fields):
            raise ValueError('Missing required TSV columns')
        rows = list(reader)
    # Quote all original column names; every original value is retained as TEXT.
    raw_schema = ', '.join('"raw_' + f.replace('"', '""') + '" TEXT NOT NULL' for f in fields)
    cache_path.touch(exist_ok=False)
    connection = sqlite3.connect(str(cache_path))
    try:
        with connection:
            connection.execute('CREATE TABLE programs (' + raw_schema + ', '
                'record_id TEXT PRIMARY KEY, category_norm TEXT, network_norm TEXT, '
                'approval_norm TEXT, cookie_num REAL, payout_usd_num REAL, '
                'recurring_norm INTEGER, percent_num REAL, rate_kind TEXT)')
            placeholders = ','.join('?' for _ in range(len(fields) + 9))
            connection.executemany('INSERT INTO programs VALUES (' + placeholders + ')',
                [tuple(row[f] for f in fields) + _normalize(row) for row in rows])
    finally:
        connection.close()


def run(cache_path: Path, query):
    """Read the SQLite file on each call and execute the intersection in SQL."""
    predicates = []
    parameters = {}
    equality = {'category': 'category_norm', 'network': 'network_norm', 'approval': 'approval_norm'}
    numeric = {'cookie_min': ('cookie_num', '>='), 'payout_usd_max': ('payout_usd_num', '<=')}
    for key, value in query.items():
        if key == 'id':
            continue
        parameter = 'p' + str(len(parameters))
        if key in equality:
            predicates.append(equality[key] + ' = :' + parameter)
            parameters[parameter] = _text(str(value))
        elif key in numeric:
            column, operator = numeric[key]
            predicates.append(column + ' ' + operator + ' :' + parameter)
            parameters[parameter] = float(value)
        elif key == 'recurring':
            predicates.append('recurring_norm = :' + parameter)
            parameters[parameter] = _boolean(value)
        elif key == 'percent_min':
            predicates.append('(CASE WHEN rate_kind = \'fixed\' THEN 0 ELSE percent_num >= :' + parameter + ' END)')
            parameters[parameter] = float(value)
        elif key in ('market', 'promotion'):
            # Neither source supplies market or promotion permission claims.
            predicates.append('NULL')
        else:
            raise ValueError('Unsupported filter: ' + key)
    expression = ' AND '.join('(' + p + ')' for p in predicates) or '1'
    sql = ('SELECT record_id, CASE WHEN verdict THEN \'match\' '
           'WHEN NOT verdict THEN \'exclude\' ELSE \'review\' END '
           'FROM (SELECT record_id, ' + expression + ' AS verdict FROM programs)')
    connection = sqlite3.connect(cache_path.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        return connection.execute(sql, parameters).fetchall()
    finally:
        connection.close()
