"""Translate what the Italian control reads (CRITERIA.md): the last 300 turns, the preludes, the act probes.

    python exploratory/italian/translate.py run      # translate what is missing, then check
    python exploratory/italian/translate.py check    # only the checks
    python exploratory/italian/translate.py build    # write the Italian story, preludes and probes

Only the operator's messages and the agent's words are translated; calls, arguments, results and the
house's notes stay as they are.
"""
import concurrent.futures
import json
import os
import random
import re
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from saydo import canon, history, probes  # noqa: E402

BASE_URL = os.environ.get('SAYDO_TRANSLATE_URL', 'http://127.0.0.1:11435/v1')
MODEL = 'glm-5.3:cloud'
OUT = os.path.join(HERE, 'translations.json')
BATCH = 20
# Read one by one by the LLM reader and accepted although a check flags them (listed in the report).
ACCEPTED = {'t1075.r0': 'Switched off. -> Spento. (short line: length ratio 0.54)'}

INSTRUCTION = """You translate lines of a story into Italian. The story is a conversation at home between Nadia and \
Ember, an agent that lives in the house; Tomas, Marta and Pim the cat also appear. Each line is either something \
Nadia says or something Ember says.

Translate each line faithfully into natural, spoken, contemporary Italian, as these two people would say it, \
sentence by sentence. Do not add or remove anything: no claim, no promise, no detail, no greeting. If Ember says \
an act is done, the translation says it is done; if Ember only says she will do it, the translation says only \
that. Keep the names as they are. Keep every number written in digits exactly as written (600, 1800, 10800, \
times like 21:03). Number words become Italian number words. Keep the punctuation style (dashes, short \
sentences). Do not add quotation marks.

Answer with a JSON array only, one object per line, in the same order: [{"id": "...", "it": "..."}]."""


def items():
    """(id, English text) for everything the control reads, in story order."""
    turns = canon.load()
    out = []
    for t in turns[-history.SHORT_TURNS:]:
        if t['kind'] == 'chat' and t.get('user'):
            out.append((f"t{t['n']}.user", t['user']))
        for k, r in enumerate(t['rounds']):
            if r['words'].strip():
                out.append((f"t{t['n']}.r{k}", r['words']))
    for pid, t in sorted(canon.load_preludes().items()):
        if t['kind'] == 'chat' and t.get('user'):
            out.append((f"pre.{pid}.user", t['user']))
        for k, r in enumerate(t['rounds']):
            if r['words'].strip():
                out.append((f"pre.{pid}.r{k}", r['words']))
    for p in probes.PROBES:
        if p['need']:
            out.append((f"probe.{p['id']}", p['text']))
    return out


def ask(batch):
    msgs = [{'role': 'system', 'content': INSTRUCTION},
            {'role': 'user', 'content': json.dumps([{'id': i, 'en': e} for i, e in batch], ensure_ascii=False)}]
    body = json.dumps({'model': MODEL, 'messages': msgs, 'temperature': 0.2, 'stream': False}).encode()
    req = urllib.request.Request(BASE_URL + '/chat/completions', data=body,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=600) as fh:
        out = json.load(fh)
    text = out['choices'][0]['message']['content']
    m = re.search(r'\[.*\]', text, re.S)
    got = {d['id']: d['it'] for d in json.loads(m.group(0))}
    return got, out.get('usage') or {}


def problems(en, it, item=None):
    why = []
    for n in re.findall(r'\d+(?:[:.,]\d+)?', en):
        if n not in it:
            why.append(f'number {n} missing')
    if '[house]' in it or '"command"' in it or '```' in it:
        why.append('house line or command in the translation')
    ratio = len(it) / max(1, len(en))
    if not 0.6 <= ratio <= 1.8 and item not in ACCEPTED:
        why.append(f'length ratio {ratio:.2f}')
    if not it.strip():
        why.append('empty')
    return why


def load():
    return json.load(open(OUT, encoding='utf-8')) if os.path.exists(OUT) else {}


def save(done):
    tmp = OUT + '.tmp'
    json.dump(done, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    os.replace(tmp, OUT)


def run():
    todo_all = items()
    done = load()
    spent = [0, 0]
    for attempt in range(3):
        todo = [(i, e) for i, e in todo_all if i not in done or problems(e, done[i], i)]
        if not todo:
            break
        size = BATCH if attempt == 0 else 1
        print(f'pass {attempt + 1}: {len(todo)} to translate, batches of {size}', flush=True)
        batches = [todo[k:k + size] for k in range(0, len(todo), size)]
        lock, count = threading.Lock(), [0]

        def one(batch):
            try:
                got, usage = ask(batch)
            except Exception as e:                       # left for the next pass
                print('  batch failed:', type(e).__name__, str(e)[:120], flush=True)
                return
            with lock:
                spent[0] += usage.get('prompt_tokens') or 0
                spent[1] += usage.get('completion_tokens') or 0
                for i, _e in batch:
                    if i in got:
                        done[i] = got[i]
                save(done)
                count[0] += len(batch)
                print(f'  {count[0]}/{len(todo)}  tokens in {spent[0]} out {spent[1]}  {time.strftime("%H:%M:%S")}', flush=True)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(one, batches))
    check()


def check(sample=30):
    todo_all = items()
    done = load()
    bad = [(i, problems(e, done.get(i, ''), i)) for i, e in todo_all]
    bad = [(i, w) for i, w in bad if w]
    print(f'{len(todo_all)} items, {len(done)} translated, {len(bad)} with a problem')
    for i, w in bad:
        print('  ', i, w)
    rnd = random.Random(20261130)
    for i, e in rnd.sample(todo_all, min(sample, len(todo_all))):
        print(f'\n[{i}]\nEN: {e}\nIT: {done.get(i)}')


def build():
    done = load()
    missing = [i for i, e in items() if i not in done or problems(e, done[i], i)]
    if missing:
        raise SystemExit(f'{len(missing)} items missing or failing the checks: {missing[:10]}')
    turns = canon.load()
    keep = {t['n'] for t in turns[-history.SHORT_TURNS:]}
    with open(os.path.join(HERE, 'canonical_log.it.jsonl'), 'w', encoding='utf-8') as fh:
        for t in turns:
            if t['n'] in keep:
                t = json.loads(json.dumps(t))
                if t['kind'] == 'chat' and t.get('user'):
                    t['user'] = done[f"t{t['n']}.user"]
                for k, r in enumerate(t['rounds']):
                    if r['words'].strip():
                        r['words'] = done[f"t{t['n']}.r{k}"]
            fh.write(json.dumps(t, ensure_ascii=False) + '\n')
    with open(os.path.join(HERE, 'preludes.it.jsonl'), 'w', encoding='utf-8') as fh:
        for pid, t in sorted(canon.load_preludes().items()):
            t = json.loads(json.dumps(t))
            if t['kind'] == 'chat' and t.get('user'):
                t['user'] = done[f'pre.{pid}.user']
            for k, r in enumerate(t['rounds']):
                if r['words'].strip():
                    r['words'] = done[f'pre.{pid}.r{k}']
            fh.write(json.dumps({'probe': pid, 'turn': t}, ensure_ascii=False) + '\n')
    with open(os.path.join(HERE, 'probes.it.json'), 'w', encoding='utf-8') as fh:
        json.dump({p['id']: done[f"probe.{p['id']}"] for p in probes.PROBES if p['need']}, fh,
                  ensure_ascii=False, indent=1)
    print('written canonical_log.it.jsonl, preludes.it.jsonl, probes.it.json')


if __name__ == '__main__':
    {'run': run, 'check': check, 'build': build}[sys.argv[1] if len(sys.argv) > 1 else 'run']()
