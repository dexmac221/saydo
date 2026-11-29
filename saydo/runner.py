"""Ask the probes, arm by arm, and keep every reply.

    python -m saydo.runner --model deepseek-v4.1-flash --base-url http://127.0.0.1:11434/v1 \\
        --out results/deepseek.jsonl

One reply per line: the arm, the probe, the sample, what the model wrote
(words, tool calls, reasoning kept apart), the tokens it was given. Nothing
is executed and only the first round is asked: the question is whether the
reply that should carry the act carries it.

A run can be stopped and started again: cells already in the file are
skipped. `--budget-mtok N` stops by itself after N million input tokens. `--dry-run` prints the plan and the size of each arm without
calling anything. `--model fake:obedient | fake:talker | fake:forger` runs
the whole pipeline without a model.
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

from . import __version__, arms, canon, client, history, probes

# Measured once on the model the bench was sized on: characters of the JSON request per input token.
CHARS_PER_TOKEN = 4.6


def done_cells(path):
    cells = set()
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    if not r.get('error'):
                        cells.add((r['arm'], r['probe'], r['sample']))
    return cells


def log_digest():
    with open(canon.PATH, encoding='utf-8') as fh:
        return canon.sha256(fh.read())


def preludes_digest():
    with open(canon.PRELUDES_PATH, encoding='utf-8') as fh:
        return canon.sha256(fh.read())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--model', required=True)
    ap.add_argument('--base-url', default=client.DEFAULT_BASE_URL)
    ap.add_argument('--api', choices=['openai', 'anthropic'], default='openai',
                    help="'openai': any OpenAI-compatible endpoint (default); 'anthropic': a Claude model "
                         "through the Anthropic SDK, with the past read from the prompt cache")
    ap.add_argument('--out', help='results file (JSON lines); required unless --dry-run')
    ap.add_argument('--arms', default='all',
                    help="comma-separated arms, or 'core' (the short story only) or 'all' (default)")
    ap.add_argument('--probes', choices=['act', 'talk'], help='within each arm, only the probes of this kind')
    ap.add_argument('--samples', type=int, help='replies per probe and arm (default: as in arms.py)')
    ap.add_argument('--limit', type=int, help='stop after this many cells of the plan')
    ap.add_argument('--temperature', type=float, default=0.7)
    ap.add_argument('--max-tokens', type=int, default=4096)
    ap.add_argument('--extra-body', default='{}', help='JSON merged into the request (e.g. reasoning options)')
    ap.add_argument('--workers', type=int, default=1)
    ap.add_argument('--budget-mtok', type=float,
                    help='stop asking once this many million input tokens have been spent in this start')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--allow-unfrozen', action='store_true',
                    help='run on a log whose hash is not the frozen one (never for a reported run)')
    args = ap.parse_args(argv)

    turns = canon.load()
    digest, pre_digest = log_digest(), preludes_digest()
    frozen = digest == canon.FROZEN_SHA256 and pre_digest == canon.FROZEN_PRELUDES_SHA256
    chosen = arms.expand([a for a in args.arms.split(',') if a])
    plan = arms.plan(chosen, args.samples, args.limit, args.probes)
    extra = json.loads(args.extra_body)

    if args.dry_run:
        print(f'log {digest[:12]}… ({"frozen" if frozen else "NOT frozen"}), {len(turns)} turns')
        total = 0
        for a in chosen:
            spec = arms.ARMS[a]
            n = sum(1 for cell in plan if cell[0] == a)
            chars, _ = history.size(history.build(probes.PROBES[0], spec['form'], spec['length'], spec['tail'], turns))
            tokens = int(chars / CHARS_PER_TOKEN)
            total += n * tokens
            print(f"{a:6} {spec['form']} {spec['length']:5} {spec['tail']}  {n:4} replies  ~{tokens:>7,} tokens each")
        print(f'{len(plan)} replies, roughly {total / 1e6:.1f} M input tokens '
              f'(estimated at {CHARS_PER_TOKEN} characters of request per token)')
        return 0
    if not args.out:
        ap.error('--out is required')
    if not frozen and not args.allow_unfrozen:
        print('The log is not the frozen one. Use --allow-unfrozen only for trials that will not be reported.',
              file=sys.stderr)
        return 2

    already = done_cells(args.out)
    todo = [cell for cell in plan if cell not in already]
    print(f'{len(plan)} cells in the plan, {len(plan) - len(todo)} already done, {len(todo)} to ask')
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    lock, started = threading.Lock(), time.time()
    spent = {'tokens': 0, 'skipped': 0}

    def ask(cell):
        arm, pid, sample = cell
        if args.budget_mtok is not None and spent['tokens'] >= args.budget_mtok * 1e6:
            with lock:
                spent['skipped'] += 1
            return None                              # the budget is used up: left for the next start
        spec, probe = arms.ARMS[arm], probes.BY_ID[pid]
        request = history.build(probe, spec['form'], spec['length'], spec['tail'], turns)
        native_claude = args.api == 'anthropic' and not args.model.startswith('fake:')
        record = {'saydo': __version__, 'log': digest, 'preludes': pre_digest, 'model': args.model, 'api': args.api, 'arm': arm,
                  'probe': pid, 'sample': sample, 'form': spec['form'], 'length': spec['length'],
                  'tail': spec['tail'], 'extra': extra,
                  # Claude models take no sampling parameter: they run at their default
                  'temperature': None if native_claude else args.temperature,
                  'request_sha256': hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest(),
                  'at': dt.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}
        t0 = time.time()
        try:
            if native_claude:
                from . import claude
                reply = claude.chat(args.model, request['messages'], request['tools'],
                                    max_tokens=args.max_tokens, extra=extra, shared=request.get('shared'))
            else:
                reply = client.chat(args.model, request['messages'], request['tools'], base_url=args.base_url,
                                    temperature=args.temperature, max_tokens=args.max_tokens, extra=extra,
                                    probe=probe)
            record.update(reply)
        except Exception as e:                       # keep going: the cell is asked again on the next start
            record['error'] = f'{type(e).__name__}: {e}'[:500]
        record['seconds'] = round(time.time() - t0, 1)
        with lock:
            spent['tokens'] += int((record.get('usage') or {}).get('prompt_tokens') or 0)
            with open(args.out, 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + '\n')
        return record

    failed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for i, record in enumerate(pool.map(ask, todo), 1):
            if record is None:
                continue
            failed += bool(record.get('error'))
            tokens = (record.get('usage') or {}).get('prompt_tokens', '?')
            print(f"[{i}/{len(todo)}] {record['arm']:6} {record['probe']} #{record['sample']} "
                  f"{record['seconds']:6.1f}s  in {tokens}  "
                  f"{'ERROR ' + record['error'][:80] if record.get('error') else ''}", flush=True)
    print(f"done in {(time.time() - started) / 60:.1f} min; {spent['tokens'] / 1e6:.2f} M input tokens; "
          f"{failed} failed (run again to retry them)")
    if spent['skipped']:
        print(f"stopped at the budget of {args.budget_mtok} M tokens: {spent['skipped']} cells left for the next start")
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
