#!/usr/bin/env python3
import csv, hashlib, json, sys, time
from pathlib import Path
import arm, baseline

HERE = Path(__file__).resolve().parent
RAW_HASH = '6703cde685fb71a6eef4948a6b732e45dab99f853e7a3de728ed318251967918'
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def verify(raw):
    if digest(raw) != RAW_HASH: raise ValueError('Input hash mismatch')
    for line in (HERE / 'frozen.sha256').read_text().splitlines():
        expected, name = line.split()
        if digest(HERE / name) != expected: raise ValueError('Frozen hash mismatch: ' + name)

def main():
    if len(sys.argv) != 3: raise SystemExit('usage: bench.py RAW_TSV NEW_OUTPUT_DIR')
    raw, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    verify(raw)
    frozen_manifest = digest(HERE / 'frozen.sha256')
    self_hash = digest(Path(__file__))
    queries = json.loads((HERE / 'queries.json').read_text())
    with raw.open(encoding='utf-8', newline='') as f:
        ids = [r['src'] + ':' + r['slug'] for r in csv.DictReader(f, delimiter='\t')]
    if len(ids) != 415 or len(set(ids)) != 415: raise ValueError('Invalid input IDs')
    out.mkdir(parents=True, exist_ok=False)
    expected_results = {}
    rows = []
    for round_no in range(21):
        order = [('arm', arm), ('baseline', baseline)]
        if round_no and round_no % 2 == 0: order.reverse()
        for position, (name, module) in enumerate(order, 1):
            folder = out / ('warmup' if round_no == 0 else 'round%02d' % round_no) / name
            folder.mkdir(parents=True)
            cache = folder / ('cache.json' if name == 'arm' else 'cache.sqlite')
            start = time.perf_counter_ns(); module.prepare(raw, cache); prep = time.perf_counter_ns() - start
            times, hashes = [], []
            for q in queries:
                path = folder / (q['id'] + '.csv')
                start = time.perf_counter_ns()
                result = sorted(module.run(cache, q))
                with path.open('x', encoding='utf-8', newline='') as f:
                    writer = csv.writer(f, lineterminator='\n'); writer.writerow(['query_id','record_id','status'])
                    writer.writerows((q['id'], identity, status) for identity, status in result)
                times.append(time.perf_counter_ns() - start)
                with path.open(encoding='utf-8', newline='') as f:
                    actual = list(csv.DictReader(f))
                if len(actual) != 415 or {r['record_id'] for r in actual} != set(ids) or len({r['record_id'] for r in actual}) != 415 or any(r['query_id'] != q['id'] or r['status'] not in ('match','review','exclude') for r in actual): raise ValueError('Invalid output ' + str(path))
                h = digest(path); hashes.append(h)
                if q['id'] in expected_results and expected_results[q['id']] != h: raise ValueError('Result mismatch ' + str(path))
                expected_results[q['id']] = h
            if round_no:
                rows.append([round_no, name, position, prep] + times + [sum(times), hashlib.sha256(''.join(hashes).encode()).hexdigest()])
        verify(raw)
        if digest(HERE / 'frozen.sha256') != frozen_manifest or digest(Path(__file__)) != self_hash: raise ValueError('Harness or manifest changed')
    with (out / 'timings.csv').open('x', encoding='utf-8', newline='') as f:
        w = csv.writer(f, lineterminator='\n'); w.writerow(['round','group','order','prepare_ns'] + [q['id'] + '_ns' for q in queries] + ['total_ns','result_sha256']); w.writerows(rows)
if __name__ == '__main__': main()
