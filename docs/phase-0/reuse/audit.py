#!/usr/bin/env python3
"""Independent snapshot oracle and trial audit. Requires PyYAML.
Usage: python3 -B audit.py KLIST OPROGRAMS RAW_TSV TRIAL_DIR OUT_CSV
No tested implementation is imported. Per-record evidence stays in /private/tmp.
"""
import collections
import csv
import datetime
import hashlib
import json
import pathlib
import re
import statistics
import sys
import tempfile
import yaml

QUERY_SHA = '6e34f66ae262d0e57f110e311a08f2fe0a98102addb2431d5cc1549f3738c649'
RAW_SHA = '6703cde685fb71a6eef4948a6b732e45dab99f853e7a3de728ed318251967918'
PERCENT = re.compile(r'(\d+(?:\.\d+)?)%')
DOLLARS = re.compile(r'\$(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?')


def text(value):
    return '' if value is None else str(value)


def fold(value):
    return text(value).strip().casefold()


def number(value):
    if value is None or isinstance(value, bool) or text(value).strip() == '':
        return None
    return float(value)


def load_originals(klist, programs):
    kdoc = json.loads(pathlib.Path(klist).read_text())
    result = []
    for r in kdoc['programs']:
        result.append(('K:' + r['slug'], 'K', r, None))
    for path in sorted(pathlib.Path(programs).glob('*.yaml')):
        r = yaml.safe_load(path.read_text())
        result.append(('O:' + r['slug'], 'O', r, path.name))
    ids = [v[0] for v in result]
    assert len(result) == 415 and len(set(ids)) == 415
    assert sum(s == 'K' for _, s, _, _ in result) == 65
    return sorted(result)


def atomic(r, source, key, wanted):
    """One predicate returns True, False or None. False wins in intersection."""
    c = r.get('commission') or {}
    terms = fold(r.get('terms'))
    if key in ('market', 'promotion'):
        return None
    if key in ('category', 'approval', 'network'):
        value = r.get(key)
        if source == 'K' and key == 'network':
            value = 'Klibon'
        if source == 'K' and key == 'approval':
            value = None
        return fold(value) == fold(wanted) if fold(value) else None
    if key == 'cookie_min':
        value = number(r.get('cookie_days'))
        return None if value is None else value >= wanted
    if key == 'payout_usd_max':
        payout = r.get('payout') or {} if source == 'O' else {}
        value = number(payout.get('minimum'))
        return None if fold(payout.get('currency')) != 'usd' or value is None else value <= wanted
    if key == 'recurring':
        if source == 'K':
            value = None if 'on some products' in terms else c.get('recurring')
        else:
            value = {'recurring': True, 'one-time': False}.get(fold(c.get('type')))
        return None if not isinstance(value, bool) else value == wanted
    if key == 'percent_min':
        if source == 'K':
            if fold(c.get('type')) == 'fixed':
                return False
            if terms.startswith('up to') or 'on some products' in terms:
                return None
            value = number(c.get('percent')) if fold(c.get('type')) == 'percent' else None
        else:
            rate = text(c.get('rate')).strip()
            if DOLLARS.fullmatch(rate):
                return False
            match = PERCENT.fullmatch(rate)
            value = float(match.group(1)) if match else None
        return None if value is None else value >= wanted
    raise ValueError('Unknown predicate ' + key)


def oracle(originals, queries):
    labels = {}
    for q in queries:
        for rid, source, record, _ in originals:
            votes = [atomic(record, source, key, wanted) for key, wanted in q.items() if key != 'id']
            labels[q['id'], rid] = 'exclude' if False in votes else 'review' if None in votes else 'match'
    return labels


def freeze_gold(originals, queries, temporary_dir):
    gold = oracle(originals, queries)
    target = temporary_dir / 'expected.csv'
    with target.open('w', newline='') as out:
        w = csv.writer(out)
        w.writerow(['query_id', 'record_id', 'status'])
        w.writerows((qid, rid, status) for (qid, rid), status in sorted(gold.items()))
    return gold, hashlib.sha256(target.read_bytes()).hexdigest()


def projected(originals, fields):
    expected = {}
    for rid, source, r, filename in originals:
        c = r.get('commission') or {}
        payout = r.get('payout') or {}
        row = {field: '' for field in fields}
        for field in ('slug', 'name', 'category', 'cookie_days', 'updated_at'):
            row[field] = text(r.get(field))
        row.update(src=source, commission_type=text(c.get('type')),
                   amount=text(c.get('amount')), currency=text(c.get('currency')))
        if source == 'K':
            row.update(percent=text(c.get('percent')), recurring=text(c.get('recurring')),
                       terms=text(r.get('terms')), source_url=text(r.get('url')))
        else:
            for field in ('network', 'approval', 'verified', 'kind', 'last_verified_at'):
                row[field] = text(r.get(field))
            row.update(payout_min=text(payout.get('minimum')), payout_currency=text(payout.get('currency')),
                       rate=text(c.get('rate')), source_url='https://github.com/Affitor/open-affiliate/blob/'
                       '6401a95b53aca875c1090d530bff574ecf5557f4/programs/' + filename)
        expected[rid] = row
    return expected


def run(klist, programs, raw_tsv, trial_dir, out_csv, temporary_dir):
    query_path = pathlib.Path(__file__).with_name('queries.json')
    assert hashlib.sha256(query_path.read_bytes()).hexdigest() == QUERY_SHA
    queries = json.loads(query_path.read_text())
    originals = load_originals(klist, programs)
    # This is completed before reading either the shared projection or trial files.
    gold, gold_sha = freeze_gold(originals, queries, temporary_dir)
    checks = []
    failures = []

    def check(name, scope, expected, observed):
        checks.append(dict(check=name, scope=scope, expected=expected, observed=observed,
                           result='PASS' if expected == observed else 'FAIL'))

    def metric(name, scope, value):
        checks.append(dict(check=name, scope=scope, expected='', observed=value, result='MEASURED'))

    metric('gold_sha256', 'all', gold_sha)
    check('gold_count', 'all', 4150, len(gold))
    for q in queries:
        counts = collections.Counter(gold[q['id'], rid] for rid, _, _, _ in originals)
        for status in ('match', 'review', 'exclude'):
            metric('gold_' + status, q['id'], counts[status])
    metric('review_unique_ids', 'all', len({rid for (_, rid), s in gold.items() if s == 'review'}))
    metric('review_judgments', 'all', sum(s == 'review' for s in gold.values()))
    raw_path = pathlib.Path(raw_tsv)
    check('shared_projection_sha256', 'all', RAW_SHA, hashlib.sha256(raw_path.read_bytes()).hexdigest())
    with raw_path.open(newline='') as stream:
        reader = csv.DictReader(stream, delimiter='\t')
        fields = reader.fieldnames
        raw = list(reader)
    wanted_fields = ['src', 'slug', 'name', 'category', 'cookie_days', 'network', 'approval',
                     'payout_min', 'payout_currency', 'commission_type', 'rate', 'percent', 'recurring',
                     'terms', 'source_url', 'updated_at', 'verified', 'kind', 'amount', 'currency', 'last_verified_at']
    check('projection_fields', 'all', wanted_fields, fields)
    source_rows = projected(originals, wanted_fields)
    ids = [r['src'] + ':' + r['slug'] for r in raw]
    check('projection_rows', 'all', 415, len(raw))
    check('projection_duplicate_ids', 'all', 0, len(ids) - len(set(ids)))
    check('projection_missing_ids', 'all', 0, len(set(source_rows) - set(ids)))
    check('projection_extra_ids', 'all', 0, len(set(ids) - set(source_rows)))
    bad_fields = 0
    for rid, row in zip(ids, raw):
        if rid not in source_rows:
            continue
        for field in wanted_fields:
            if row.get(field) != source_rows[rid][field]:
                bad_fields += 1
                failures.append(['projection', rid, field, source_rows[rid][field], row.get(field)])
    check('projection_mismatched_fields', 'all', 0, bad_fields)
    check('projection_distinct_source_urls', 'all', 415, len({r['source_url'] for r in raw}))

    trial = pathlib.Path(trial_dir)
    rounds = ['warmup'] + ['round%02d' % i for i in range(1, 21)]
    check('result_file_count', 'all', 420, len(list(trial.glob('*/*/Q*.csv'))))
    signatures = {}
    all_validated = 0
    for round_name in rounds:
        for group in ('arm', 'baseline'):
            file_digests = []
            for q in queries:
                qid = q['id']
                scope = '/'.join((round_name, group, qid))
                path = trial / round_name / group / (qid + '.csv')
                check('result_exists', scope, True, path.is_file())
                if not path.is_file():
                    continue
                file_digests.append(hashlib.sha256(path.read_bytes()).hexdigest())
                with path.open(newline='') as stream:
                    reader = csv.DictReader(stream)
                    check('result_columns', scope, ['query_id', 'record_id', 'status'], reader.fieldnames)
                    rows = list(reader)
                got_ids = [r['record_id'] for r in rows]
                counter = collections.Counter(got_ids)
                check('result_rows', scope, 415, len(rows))
                check('result_duplicates', scope, 0, sum(n - 1 for n in counter.values()))
                check('result_missing', scope, 0, len(set(source_rows) - set(got_ids)))
                check('result_extra', scope, 0, len(set(got_ids) - set(source_rows)))
                check('result_wrong_query', scope, 0, sum(r['query_id'] != qid for r in rows))
                check('result_bad_status', scope, 0, sum(r['status'] not in ('match', 'review', 'exclude') for r in rows))
                check('result_sort', scope, True, [(r['query_id'], r['record_id']) for r in rows] == sorted((r['query_id'], r['record_id']) for r in rows))
                mismatch = false_match = missed_match = 0
                for r in rows:
                    rid, status = r['record_id'], r['status']
                    expected = gold.get((qid, rid))
                    if status != expected:
                        mismatch += 1
                        failures.append([scope, rid, 'status', expected, status])
                    false_match += status == 'match' and expected != 'match'
                    missed_match += status != 'match' and expected == 'match'
                    all_validated += expected is not None
                check('result_misclassified', scope, 0, mismatch)
                check('result_false_match', scope, 0, false_match)
                check('result_missed_match', scope, 0, missed_match)
            signatures[round_name, group] = hashlib.sha256(''.join(file_digests).encode()).hexdigest()
    check('compared_judgments', 'all', 174300, all_validated)
    check('stable_result_signatures', 'all', 1, len(set(signatures.values())))

    with (trial / 'timings.csv').open(newline='') as stream:
        timings = list(csv.DictReader(stream))
    check('timing_rows', 'all', 40, len(timings))
    counter = collections.Counter((int(r['round']), r['group']) for r in timings)
    check('timing_coverage', 'all', {(i, g): 1 for i in range(1, 21) for g in ('arm', 'baseline')}, dict(counter))
    for r in timings:
        scope = 'round%02d/%s' % (int(r['round']), r['group'])
        order = 1 if (int(r['round']) % 2 == 1) == (r['group'] == 'arm') else 2
        check('timing_order', scope, order, int(r['order']))
        check('timing_sum_ns', scope, sum(int(r[q['id'] + '_ns']) for q in queries), int(r['total_ns']))
        check('timing_positive', scope, True, all(int(r[k]) > 0 for k in ['prepare_ns', 'total_ns'] + [q['id'] + '_ns' for q in queries]))
        check('timing_result_hash', scope, signatures['round%02d' % int(r['round']), r['group']], r['result_sha256'])
    metrics = {}
    for group in ('arm', 'baseline'):
        rs = [r for r in timings if r['group'] == group]
        values = [int(r['total_ns']) for r in rs]
        prep = [int(r['prepare_ns']) for r in rs]
        combined = [a + b for a, b in zip(values, prep)]
        metrics[group] = {'queries_median_ns': statistics.median(values), 'queries_min_ns': min(values),
                          'queries_max_ns': max(values), 'prepare_median_ns': statistics.median(prep),
                          'combined_median_ns': statistics.median(combined)}
        for name, value in metrics[group].items():
            metric(name, group, value)
        metric('combined_plus_shared_projection_seconds', group, statistics.median(combined) / 1e9 + 1.08)
    metric('relative_saving', 'all', 1 - metrics['arm']['queries_median_ns'] / metrics['baseline']['queries_median_ns'])
    metric('query_absolute_difference_ns', 'arm_minus_baseline', metrics['arm']['queries_median_ns'] - metrics['baseline']['queries_median_ns'])
    root = trial.parent.parent
    for group in ('arm', 'baseline'):
        started, done = root / group / 'started', root / group / 'done'
        if started.is_file() and done.is_file():
            seconds = (done.stat().st_mtime_ns - started.stat().st_mtime_ns) / 1e9
            metric('author_prepare_seconds', group, seconds)
            metric('first_use_with_shared_projection_seconds', group, seconds + 1.08 + metrics[group]['combined_median_ns'] / 1e9)
    repo_timing = pathlib.Path(__file__).with_name('timings.csv')
    original_timing_sha = 'b14fa18653d4be0c226b551dfa8da2c8c4f7887cdbe83a21f9f77325d312ed7a'
    if repo_timing.is_file() and hashlib.sha256((trial / 'timings.csv').read_bytes()).hexdigest() == original_timing_sha:
        check('published_timing_copy', 'all', (trial / 'timings.csv').read_bytes(), repo_timing.read_bytes())
        # Avoid placing the complete timing CSV in the aggregate checks file.
        checks[-1]['expected'] = hashlib.sha256((trial / 'timings.csv').read_bytes()).hexdigest()
        checks[-1]['observed'] = hashlib.sha256(repo_timing.read_bytes()).hexdigest()
    # A compact CSV only. Source rows, expected labels and detailed failures stay outside the repository.
    with pathlib.Path(out_csv).open('x', newline='') as stream:
        w = csv.DictWriter(stream, fieldnames=['check', 'scope', 'expected', 'observed', 'result'])
        w.writeheader()
        w.writerows(checks)
    with (temporary_dir / 'failures.json').open('w') as stream:
        json.dump(failures, stream, indent=2, ensure_ascii=False)
    failed = [r for r in checks if r['result'] == 'FAIL']
    print(json.dumps({'failed_checks': len(failed), 'checks': len(checks), 'gold_sha256': gold_sha,
                      'metrics': metrics, 'failures': failed[:5]}, ensure_ascii=False, default=str))
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) != 6:
        raise SystemExit(__doc__)
    with tempfile.TemporaryDirectory(prefix='affiliate-radar-03g-') as temporary:
        raise SystemExit(run(*sys.argv[1:], pathlib.Path(temporary)))
