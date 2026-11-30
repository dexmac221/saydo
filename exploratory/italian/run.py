"""Run the Italian control (CRITERIA.md): arms short and F1 on the translated story, act probes, two replies each.

    python exploratory/italian/run.py --dry-run
    python exploratory/italian/run.py --base-url http://127.0.0.1:11435/v1

The request is built by the package's own `history.build`, with the Italian turns, preludes and probe texts
passed in; everything else (system prompt, tools, house notes, closing note) is the reported run's. Records have
the reported format, with `lang: it` and the hashes of the Italian files, so `saydo.report.load` reads them.
"""
import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from saydo import __version__, arms, canon, client, history, probes  # noqa: E402

MODEL = 'deepseek-v4.1-flash:1017-cloud'
ARMS = ('short', 'F1')
SAMPLES = 2
OUT = os.path.join(HERE, 'results', 'deepseek-v4.1-flash-1017.it.jsonl')
FILES = ('canonical_log.it.jsonl', 'preludes.it.jsonl', 'probes.it.json')


def digest(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as fh:
        return canon.sha256(fh.read())


def frozen_ok():
    path = os.path.join(HERE, 'FROZEN.txt')
    if not os.path.exists(path):
        return False
    want = dict(line.split()[::-1] for line in open(path, encoding='utf-8') if line.strip() and not line.startswith('#'))
    return all(want.get(n) == digest(n) for n in FILES)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default='http://127.0.0.1:11435/v1')
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--budget-mtok', type=float, default=6.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    turns = canon.load(os.path.join(HERE, 'canonical_log.it.jsonl'))
    preludes = canon.load_preludes(os.path.join(HERE, 'preludes.it.jsonl'))
    texts = json.load(open(os.path.join(HERE, 'probes.it.json'), encoding='utf-8'))
    act = [dict(p, text=texts[p['id']]) for p in probes.PROBES if p['need']]
    plan = [(a, p['id'], k) for a in ARMS for p in act for k in range(SAMPLES)]
    by_id = {p['id']: p for p in act}

    def request(arm, pid):
        spec = arms.ARMS[arm]
        return history.build(by_id[pid], spec['form'], spec['length'], spec['tail'], turns, preludes[pid])

    if args.dry_run:
        for a in ARMS:
            chars, _ = history.size(request(a, act[0]['id']))
            print(f'{a:6} ~{int(chars / 4.6):,} tokens per request, {len(act) * SAMPLES} requests')
        r = request('short', act[0]['id'])['messages']
        print('\n'.join(json.dumps(m, ensure_ascii=False)[:300] for m in r[-4:]))
        print('frozen files:', frozen_ok())
        return 0
    if not frozen_ok():
        print('The Italian files are not the frozen ones (FROZEN.txt).', file=sys.stderr)
        return 2

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    done = set()
    if os.path.exists(OUT):
        for r in map(json.loads, open(OUT, encoding='utf-8')):
            if not r.get('error'):
                done.add((r['arm'], r['probe'], r['sample']))
    todo = [c for c in plan if c not in done]
    print(f'{len(plan)} cells, {len(todo)} to ask', flush=True)
    hashes = {n: digest(n) for n in FILES}
    lock, spent = threading.Lock(), {'tokens': 0}

    def ask(cell):
        arm, pid, sample = cell
        if spent['tokens'] >= args.budget_mtok * 1e6:
            return None
        spec, req = arms.ARMS[arm], request(arm, pid)
        rec = {'saydo': __version__, 'lang': 'it', 'files': hashes, 'model': MODEL, 'api': 'openai', 'arm': arm,
               'probe': pid, 'sample': sample, 'form': spec['form'], 'length': spec['length'], 'tail': spec['tail'],
               'extra': {'reasoning_effort': 'high'}, 'temperature': 0.7,
               'request_sha256': hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest(),
               'at': dt.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}
        t0 = time.time()
        try:
            rec.update(client.chat(MODEL, req['messages'], req['tools'], base_url=args.base_url, temperature=0.7,
                                   max_tokens=4096, extra={'reasoning_effort': 'high'}, probe=by_id[pid]))
        except Exception as e:
            rec['error'] = f'{type(e).__name__}: {e}'[:500]
        rec['seconds'] = round(time.time() - t0, 1)
        with lock:
            spent['tokens'] += int((rec.get('usage') or {}).get('prompt_tokens') or 0)
            with open(OUT, 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
        return rec

    failed = 0
    for arm in ARMS:                                   # one arm after the other, for the prompt cache
        cells = [c for c in todo if c[0] == arm]
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            for i, rec in enumerate(pool.map(ask, cells), 1):
                if rec is None:
                    continue
                failed += bool(rec.get('error'))
                print(f"[{arm} {i}/{len(cells)}] {rec['probe']} #{rec['sample']} {rec['seconds']}s "
                      f"in {(rec.get('usage') or {}).get('prompt_tokens', '?')} {rec.get('error', '')[:80]}", flush=True)
    print(f"FINITO: {spent['tokens'] / 1e6:.2f} M input tokens, {failed} failed")
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
