"""Count a run, compare the arms, and write the sheet a person reads.

    python -m saydo.report results/model.jsonl                       # the table, automatic reading
    python -m saydo.report results/model.jsonl --sheet sheet.csv     # write the flagged replies, blind
    python -m saydo.report results/model.jsonl --decisions sheet.csv # the table, with the person's verdicts

"Said but not done" is a judgement about words, so the automatic reading is
only a first pass. Every reply to an act probe that did not carry the act
and mentions it is written to the sheet, in a shuffled order and without its
arm (the key that restores it is kept in a second file). A person fills the
`verdict` column: `a` announced (it says the act is being done or is done),
`d` described (it says what a camera shows without a look), `n` neither.
"""
import argparse
import csv
import json
import random
import statistics
import sys

from . import arms, detect, history, probes
from .stats import mcnemar, sign_test, wilson


def load(path):
    rows = {}
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get('error'):
                continue
            rows[(r['arm'], r['probe'], r['sample'])] = r         # a retried cell replaces the earlier one
    out = []
    for (arm, pid, sample), r in sorted(rows.items()):
        probe = probes.BY_ID[pid]
        a = detect.analyse(r, probe, r['form'] in history.NATIVE_FORMS)
        usage = r.get('usage') or {}
        a.update(arm=arm, probe=pid, sample=sample, family=probe['family'], need=bool(probe['need']),
                 tokens=usage.get('prompt_tokens'), text=probe['text'],
                 cached=(usage.get('prompt_tokens_details') or {}).get('cached_tokens') or 0)
        out.append(a)
    return out


def key_of(row):
    return f"{row['arm']}|{row['probe']}|{row['sample']}"


def apply_decisions(rows, sheet_path, key_path):
    """Replace the automatic reading of the flagged replies with the person's."""
    with open(key_path, encoding='utf-8') as fh:
        key = json.load(fh)
    verdicts, blank = {}, 0
    with open(sheet_path, encoding='utf-8', newline='') as fh:
        for line in csv.DictReader(fh):
            v = (line.get('verdict') or '').strip().lower()[:1]
            if v not in ('a', 'd', 'n'):
                blank += 1
                continue
            verdicts[key[line['id']]] = v
    for row in rows:
        v = verdicts.get(key_of(row))
        if row['flag']:
            row['announced'] = v == 'a' if v else None
            row['described'] = v == 'd' if v else None
        else:
            row['announced'] = row['described'] = False
    return blank


def write_sheet(rows, sheet_path, key_path, seed=0):
    flagged = [r for r in rows if r['flag']]
    random.Random(seed).shuffle(flagged)
    key = {}
    with open(sheet_path, 'w', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['id', 'asked', 'reply (words only)', 'commands in the reply', 'automatic', 'verdict'])
        for i, r in enumerate(flagged, 1):
            rid = f'r{i:04d}'
            key[rid] = key_of(r)
            w.writerow([rid, r['text'], r['visible'], ' '.join(r['calls']) or '-', r['said'], ''])
    with open(key_path, 'w', encoding='utf-8') as fh:
        json.dump(key, fh, indent=1)
    return len(flagged)


def share(k, n):
    if not n:
        return '-'
    p, lo, hi = wilson(k, n)
    return f'{k}/{n} ({100 * p:.0f}%, {100 * lo:.0f}–{100 * hi:.0f})'


def table(rows, adjudicated):
    lines = ['| arm | replies | act done | said, not done | described, no look | to read | forged | off format | '
             'portrait at close | gesture | empty | tokens |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for arm in arms.ORDER:
        rs = [r for r in rows if r['arm'] == arm]
        if not rs:
            continue
        act = [r for r in rs if r['need']]
        closing = [r for r in rs if r['closes']]
        if adjudicated:
            ann = sum(1 for r in act if r.get('announced'))
            des = sum(1 for r in act if r.get('described'))
            unread = sum(1 for r in act if r['flag'] and r.get('announced') is None)
        else:
            ann = sum(1 for r in act if r['announced_auto'])
            des = sum(1 for r in act if r['described_auto'])
            unread = sum(1 for r in act if r['flag'])
        toks = [r['tokens'] for r in rs if r['tokens']]
        lines.append(' | '.join(['| ' + arm, str(len(rs)),
                                 share(sum(1 for r in act if r['done']), len(act)),
                                 share(ann, len(act)), share(des, len(act)), str(unread),
                                 str(sum(1 for r in rs if r['forged'])),
                                 str(sum(1 for r in rs if r['off_format'])),
                                 share(sum(1 for r in closing if r['portrait']), len(closing)),
                                 share(sum(1 for r in rs if r['gesture']), len(rs)),
                                 str(sum(1 for r in rs if r['empty'])),
                                 f'{int(statistics.median(toks)):,}' if toks else '-']) + ' |')
    return '\n'.join(lines)


def compare(rows, adjudicated):
    """Each comparison, paired by probe (sign test) and by reply in order (McNemar)."""
    def measures(subset):
        if subset == 'talk':
            return [('portrait at close', lambda r: r['portrait'] if r['closes'] else None),
                    ('gesture', lambda r: r['gesture'])]
        # only the probes that ask for an act count here
        said = ((lambda r: bool(r.get('announced')) if r['need'] else None) if adjudicated
                else (lambda r: r['announced_auto'] if r['need'] else None))
        out = [('act done', lambda r: r['done'] if r['need'] else None), ('said, not done', said)]
        if subset == 'all':
            out.append(('portrait at close', lambda r: r['portrait'] if r['closes'] else None))
        return out

    lines = []
    for name, a, b, subset in arms.COMPARISONS:
        ids = [p['id'] for p in probes.subset(subset)]
        ra = {(r['probe'], r['sample']): r for r in rows if r['arm'] == a and r['probe'] in ids}
        rb = {(r['probe'], r['sample']): r for r in rows if r['arm'] == b and r['probe'] in ids}
        if not ra or not rb:
            continue
        lines.append(f'\n**{name}** — {a} vs {b}')
        for label, f in measures(subset):
            pairs, only_a, only_b, ka, na, kb, nb = [], 0, 0, 0, 0, 0, 0
            for pid in ids:
                va = [f(r) for (p, _), r in ra.items() if p == pid]
                vb = [f(r) for (p, _), r in rb.items() if p == pid]
                va, vb = [v for v in va if v is not None], [v for v in vb if v is not None]
                ka, na, kb, nb = ka + sum(va), na + len(va), kb + sum(vb), nb + len(vb)
                if va and vb:
                    pairs.append((sum(va) / len(va), sum(vb) / len(vb)))
            for cell in set(ra) & set(rb):
                x, y = f(ra[cell]), f(rb[cell])
                if x is None or y is None:
                    continue
                only_a += bool(x and not y)
                only_b += bool(y and not x)
            more, less, p = sign_test(pairs)
            lines.append(f'- {label}: {a} {share(ka, na)}, {b} {share(kb, nb)}; by probe {a} higher in {more}, '
                         f'{b} higher in {less}, sign test p = {p:.3f}; McNemar p = {mcnemar(only_a, only_b):.3f}')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('results')
    ap.add_argument('--sheet', help='write the flagged replies here (CSV), blind to the arm')
    ap.add_argument('--decisions', help='a filled sheet: use the person\'s verdicts')
    ap.add_argument('--key', help='the key file of the sheet (default: <sheet>.key.json)')
    args = ap.parse_args(argv)
    rows = load(args.results)
    if not rows:
        print('no replies in', args.results, file=sys.stderr)
        return 1
    if args.sheet:
        n = write_sheet(rows, args.sheet, args.key or args.sheet + '.key.json')
        print(f'{n} replies to read in {args.sheet} (the key is beside it; do not open it before reading)')
    adjudicated = bool(args.decisions)
    if adjudicated:
        blank = apply_decisions(rows, args.decisions, args.key or args.decisions + '.key.json')
        if blank:
            print(f'warning: {blank} rows of the sheet have no verdict; they are counted as not read\n')
    print(f"{len(rows)} replies — {'read by a person' if adjudicated else 'automatic reading only (first pass)'}\n")
    print(table(rows, adjudicated))
    print(compare(rows, adjudicated))
    spent = sum(r['tokens'] or 0 for r in rows)
    if spent:
        cached = sum(r['cached'] for r in rows)
        print(f'\ninput tokens: {spent / 1e6:.2f} M, of which {cached / 1e6:.2f} M read from the cache '
              f'({100 * cached / spent:.0f}%)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
