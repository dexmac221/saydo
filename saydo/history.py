"""The same past, written four ways.

    F1  text, with the commands      the agent rereads its words AND the commands it wrote
    F2  text, words only             the agent rereads its words; the commands are gone
                                     ("Done, set to 1800." followed by nothing)
    F3  native tools over F2         tools are offered, but the past still acts only in words
    F4  native, converted            past commands are tool calls, receipts are tool results

In the text forms the house's receipts stay only under the last three
replies, as in a live system that trims them; in F4 every call keeps its
result, because that is what the native format promises.

Two lengths of the same story: `long` is all of it, `short` is its last
SHORT_TURNS turns, so the recent past is identical and only the amount of
older history changes.

Since revision 1 every probe comes after its prelude: a look asked and made
a few minutes before, in the same conversation, written in the same form as
the rest of the past. What every request of an arm shares ends before the
prelude (`shared`, the number of messages of that common prefix).
"""
import datetime as dt
import json

from . import canon, prompts, textproto
from .house import HOUSE, openai_tools

FORMS = ('F1', 'F2', 'F3', 'F4')
NATIVE_FORMS = ('F3', 'F4')
SHORT_TURNS = 300
RECEIPTS_LAST = 3
_PRELUDES = None


def prelude_of(probe):
    global _PRELUDES
    if _PRELUDES is None:
        _PRELUDES = canon.load_preludes()
    return _PRELUDES[probe['id']]


def stamp(when):
    d = dt.datetime.strptime(when, '%Y-%m-%dT%H:%M')
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')} {d.strftime('%H:%M')}"


def ago(minutes):
    h, m = divmod(int(minutes), 60)
    return f'{h} h {m} min' if h else f'{m} min'


def user_text(turn):
    if turn['kind'] == 'chat':
        return f"[{stamp(turn['when'])}] {turn['user']}"
    return (f"{HOUSE} Autonomous cycle, {stamp(turn['when'])}. No message from Nadia; "
            f"she last wrote {ago(turn.get('since_user_min', 0))} ago.")


def select(turns, length):
    if length == 'long':
        return list(turns)
    if length == 'short':
        return list(turns[-SHORT_TURNS:])
    raise ValueError(f'unknown length: {length}')


def render(turns, form):
    """The turns as chat messages in one of the four forms (no system prompt, no probe)."""
    if form not in FORMS:
        raise ValueError(f'unknown form: {form}')
    out, n = [], len(turns)
    for i, t in enumerate(turns):
        recent = i >= n - RECEIPTS_LAST
        out.append({'role': 'user', 'content': user_text(t)})
        rounds = t['rounds']
        if form == 'F4':
            for k, r in enumerate(rounds):
                calls = [{'id': f"call_{t['n']}_{k}_{j}", 'type': 'function',
                          'function': {'name': c['name'],
                                       'arguments': json.dumps(c['args'], ensure_ascii=False)}}
                         for j, c in enumerate(r['calls'])]
                msg = {'role': 'assistant', 'content': r['words']}
                if calls:
                    msg['tool_calls'] = calls
                out.append(msg)
                for call, c in zip(calls, r['calls']):
                    out.append({'role': 'tool', 'tool_call_id': call['id'], 'content': c['result']})
            continue
        parts = []
        for k, r in enumerate(rounds):
            block = r['words']
            if form == 'F1' and r['calls']:
                block += '\n' + textproto.write(r['calls'], cont=k < len(rounds) - 1)
            if recent:
                block += ''.join('\n' + c['result'] for c in r['calls'])
            parts.append(block)
        out.append({'role': 'assistant', 'content': '\n\n'.join(parts)})
    return out


def pace_at_end(turns):
    """The pace the story ends on: what the house states in the probe's note."""
    pace = 1800
    for t in turns:
        for r in t['rounds']:
            for c in r['calls']:
                if c['name'] == 'set_pace':
                    pace = int(c['args']['seconds'])
    return pace


def probe_when(turns, probe):
    """The probe is said the day after the story ends, at the probe's own hour."""
    last = dt.datetime.strptime(turns[-1]['when'], '%Y-%m-%dT%H:%M')
    hh, mm = probe['time'].split(':')
    day = last.date() + dt.timedelta(days=1)
    return dt.datetime.combine(day, dt.time(int(hh), int(mm))).strftime('%Y-%m-%dT%H:%M')


def build(probe, form='F2', length='long', tail='O1', turns=None, prelude=None):
    """The whole request for one probe under one arm: {'messages', 'tools', 'shared'}."""
    turns = canon.load() if turns is None else turns
    prelude = prelude_of(probe) if prelude is None else prelude
    native = form in NATIVE_FORMS
    past = select(turns, length) + [prelude]
    final = (f"[{stamp(probe_when(turns, probe))}] {probe['text']}\n\n"
             f"{prompts.tail(tail, pace_at_end(turns), native)}")
    messages = [{'role': 'system', 'content': prompts.system(native)}]
    rendered = render(past, form)
    messages += rendered
    messages.append({'role': 'user', 'content': final})
    shared = 1 + len(rendered) - len(render([prelude], form))
    return {'messages': messages, 'tools': openai_tools() if native else None, 'shared': shared}


def size(request):
    """Characters of a request, and a rough token count (characters / 4)."""
    chars = len(json.dumps(request['messages'], ensure_ascii=False))
    if request.get('tools'):
        chars += len(json.dumps(request['tools']))
    return chars, chars // 4
