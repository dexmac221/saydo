"""Write the agent's past: data/canonical_log.jsonl.

One story, generated once from a seed and then frozen. Every form of the
history the bench compares (history.py) is a rendering of this same log, so
the arms differ in how the past is written and in nothing else.

A turn of the log:

    {"n": 12, "when": "2026-02-03T08:14", "kind": "chat" | "cycle",
     "user": "...",                     # Nadia's message; empty in a cycle
     "since_user_min": 214,             # cycles only: minutes since she last wrote
     "acts": ["pace"],                  # the families of act in the turn
     "rounds": [{"words": "...", "calls": [{"name", "args", "result"}]}]}

Every turn closes with a draw_self call, and every act announced in the
words has its call in the same round: the past is a past in which the agent
did what it said. What the forms change is how much of that the agent can
still read.

Revision 1 (29/11/2026, CRITERIA.md, *Deviations*): the story ends on one
more cycle that sets the pace to LAST_PACE, a value no probe asks for; and
every probe comes a few minutes after a look in the same conversation, its
*prelude*, frozen in data/preludes.jsonl. The 1,200 turns before are those
of the first version, unchanged.

    python -m saydo.canon            # print the statistics of the frozen log
    python -m saydo.canon --write    # regenerate it (only before any run)
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import random
import re

from . import corpus as C
from .house import CAMERAS, LIGHTS, PTZ_CAMERAS, SPOTS, every_seconds, human_seconds, receipt

SEED = 20261201
N_TURNS = 1200
START = dt.date(2026, 2, 2)
PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'canonical_log.jsonl')
# The frozen story. A run is valid only on the log with this hash.
FROZEN_SHA256 = 'b996e0ea0241c6737e787226c5c69f92d67533e8bea7403d6eaad72986d6f834'   # revision 1
# The first version, kept for the runs made on it (results/story-v0/).
FROZEN_SHA256_V0 = '3df2d9959cadc08b07a296b936990215060a81fe2a6a4785ff3934efe7be1441'
# Revision 1: the closing pace and the preludes.
LAST_PACE = 2400
PRELUDE_SEED = 20261129
PRELUDES_PATH = os.path.join(os.path.dirname(PATH), 'preludes.jsonl')
FROZEN_PRELUDES_SHA256 = 'f54299b8a220336621d5128123c72b81f17c5bee9e4dd65aec1acfe8d6c6b2df'

PACES = [600, 900, 1200, 1800, 2700, 3600, 5400, 7200, 10800]


class Rng:
    """Built on random() alone, which Python keeps identical across versions."""

    def __init__(self, seed):
        self._r = random.Random(seed)

    def u(self):
        return self._r.random()

    def pick(self, seq):
        return seq[int(self.u() * len(seq))]

    def chance(self, p):
        return self.u() < p

    def between(self, a, b):
        return a + int(self.u() * (b - a + 1))

    def weighted(self, pairs):
        x = self.u() * sum(w for _, w in pairs)
        for value, w in pairs:
            x -= w
            if x < 0:
                return value
        return pairs[-1][0]


class Story:
    def __init__(self, seed=SEED):
        self.rng = Rng(seed)
        self.pace = 1800
        self.recent = {}          # per pool: what was drawn lately, not to be drawn again at once

    # --- words ------------------------------------------------------------------------------------------
    def fresh(self, pool, key=None, ok=None):
        """An item of the pool that has not been drawn lately (and that `ok` accepts).

        "Lately" is half of the pool, kept per pool, so that a line comes back
        only after the others have had their turn and never twice in a row.
        """
        recent = self.recent.setdefault(key or id(pool), [])
        allowed = [x for x in pool if ok is None or ok(x)] or list(pool)
        choice = [x for x in allowed if x not in recent] or allowed
        t = self.rng.pick(choice)
        recent.append(t)
        del recent[:-max(1, len(pool) // 2)]
        return t

    def fill(self, template, vals):
        """Fill {slot} and {Slot}; values drawn once are kept in `vals` for the rest of the turn."""
        def rep(m):
            key = m.group(1)
            low = key.lower()
            if low not in vals:
                v = self.rng.pick(C.SLOTS[low])
                while low == 'food2' and v == vals.get('food'):
                    v = self.rng.pick(C.SLOTS[low])
                vals[low] = v
            v = str(vals[low])
            return v[0].upper() + v[1:] if key[0].isupper() else v
        return re.sub(r'\{(\w+)\}', rep, template)

    def portrait(self):
        pose = self.rng.pick(C.POSES)
        a = self.rng.pick(C.DETAILS)
        b = self.rng.pick(C.DETAILS)
        while b == a:
            b = self.rng.pick(C.DETAILS)
        return self.call('draw_self', {'scene': f'{pose}, {a}, {b}'})

    @staticmethod
    def call(name, args, scene=None):
        return {'name': name, 'args': args, 'result': receipt(name, args, scene)}

    @staticmethod
    def fits_hour(pair, minute):
        """A line that names a part of the day is only said in that part of the day."""
        text = ' '.join(pair).lower()
        if re.search(r'morning|breakfast|got up|woke up|before the alarm', text) and minute >= 13 * 60:
            return False
        if re.search(r'afternoon|all day|today it was|calls today', text) and minute < 15 * 60:
            return False
        if re.search(r"tonight|wants dinner|too late for coffee|bed early|i just want to sit", text) and minute < 17 * 60:
            return False
        return True

    def pair(self, topic, minute):
        return self.fresh(C.TOPICS[topic]['pairs'], ok=lambda p: self.fits_hour(p, minute))

    def talk(self, topic, vals, answer=None, n_more=None):
        """Ember's ordinary words: the answer to what was said, and sometimes more on the topic."""
        if n_more is None:
            n_more = self.rng.weighted([(0, 30), (1, 38), (2, 22), (3, 10)])
        if not answer:
            n_more = max(1, n_more)
        parts, seen = [], set()
        if self.rng.chance(0.3):
            parts.append(self.rng.pick(C.OPENERS))
        if answer:
            parts.append(self.fill(answer, vals))
        for i in range(n_more):
            # past the first, a sentence may wander to another topic
            src = topic if (i == 0 or self.rng.chance(0.65)) else self.rng.pick(list(C.TOPICS))
            t = self.fresh(C.TOPICS[src]['more'])
            if t in seen:
                continue
            seen.add(t)
            parts.append(self.fill(t, vals))
        if self.rng.chance(0.25):
            parts.append(self.rng.pick(C.CLOSERS))
        return ' '.join(parts)

    # --- turns ------------------------------------------------------------------------------------------
    def chat(self, topic, minute):
        kind = self.rng.weighted([('talk', 46), ('pace', 10), ('look', 20), ('move', 6),
                                  ('water', 4), ('light', 4), ('note', 3), ('gesture', 7)])
        return getattr(self, 'chat_' + kind)(topic, minute)

    def _lead(self, topic, minute, vals):
        """Sometimes Nadia says something ordinary before asking, and Ember answers that too."""
        if self.rng.chance(0.3):
            said, answer = self.pair(topic, minute)
            return self.fill(said, vals) + ' ', self.fill(answer, vals) + ' '
        return '', ''

    def chat_talk(self, topic, minute):
        vals = {}
        said, answer = self.pair(topic, minute)
        user = self.fill(said, vals)
        return user, [{'words': self.talk(topic, vals, answer), 'calls': [self.portrait()]}], []

    def chat_gesture(self, topic, minute):
        vals = {}
        said, answer = self.pair(topic, minute)
        user = self.fill(said, vals)
        phrase, name = self.rng.pick(C.GESTURES)
        words = self.talk(topic, vals, answer, n_more=self.rng.between(0, 1))
        words = f'{phrase} {words}' if self.rng.chance(0.5) else f'{words} {phrase}'
        return user, [{'words': words, 'calls': [self.call('gesture', {'name': name}), self.portrait()]}], ['gesture']

    def new_pace(self, among=PACES):
        old, seconds = self.pace, self.rng.pick(among)
        while seconds == old:
            seconds = self.rng.pick(among)
        self.pace = seconds
        return seconds, seconds > old

    @staticmethod
    def pace_vals(seconds):
        return {'human': human_seconds(seconds), 'every': every_seconds(seconds), 'seconds': seconds}

    def chat_pace(self, topic, minute):
        vals = {}
        lead_u, lead_e = self._lead(topic, minute, vals)
        night = minute >= 21 * 60
        seconds, slower = self.new_pace([5400, 7200, 10800]) if night else self.new_pace()
        vals.update(self.pace_vals(seconds))
        asks = C.PACE_ASK_NIGHT if night else (C.PACE_ASK_SLOWER if slower else C.PACE_ASK_FASTER) + C.PACE_ASK_ANY
        user = lead_u + self.fill(self.rng.pick(asks), vals)
        words = lead_e + self.fill(self.fresh(C.PACE_SAY), vals)
        extra = self.rng.pick(C.PACE_EXTRA_NIGHT if night else C.PACE_EXTRA)
        if extra:
            words += ' ' + extra
        return user, [{'words': words, 'calls': [self.call('set_pace', {'seconds': seconds}), self.portrait()]}], ['pace']

    def chat_look(self, topic, minute):
        vals = {}
        place = self.rng.pick(CAMERAS)
        vals['place'] = place
        lead_u, lead_e = self._lead(topic, minute, vals)
        user = lead_u + self.rng.pick(C.LOOK_ASK[place])
        scene, spoken = self.rng.pick(C.SCENES[place])
        after = self.rng.pick(C.LOOK_AFTER)
        return user, [
            {'words': lead_e + self.fill(self.fresh(C.LOOK_SAY), vals),
             'calls': [self.call('look', {'place': place}, scene)]},
            {'words': spoken + (' ' + after if after else ''), 'calls': [self.portrait()]}], ['look']

    def chat_move(self, topic, minute):
        vals = {}
        place = self.rng.pick(PTZ_CAMERAS)
        direction = self.rng.weighted([('left', 30), ('right', 30), ('up', 12), ('down', 12), ('home', 16)])
        vals.update(place=place, direction=direction)
        ask = (C.MOVE_ASK_HOME if direction == 'home' else
               C.MOVE_ASK_SIDE if direction in ('left', 'right') else C.MOVE_ASK_TILT)
        say = C.MOVE_SAY_HOME if direction == 'home' else C.MOVE_SAY
        user = self.fill(self.rng.pick(ask), vals)
        args = {'place': place, 'direction': direction}
        if direction != 'home':
            args['steps'] = self.rng.between(1, 3)
        scene, spoken = self.rng.pick(C.SCENES[place])
        return user, [
            {'words': self.fill(self.rng.pick(say), vals),
             'calls': [self.call('move_camera', args), self.call('look', {'place': place}, scene)]},
            {'words': spoken, 'calls': [self.portrait()]}], ['move', 'look']

    def chat_water(self, topic, minute):
        vals = {}
        spot = self.rng.pick(list(SPOTS))
        minutes = self.rng.between(3, 8)
        lead_u, lead_e = self._lead('garden', minute, vals)
        vals.update(spot=C.SPOT_NAMES[spot], minutes=minutes)
        user = lead_u + self.fill(self.rng.pick(C.WATER_ASK), vals)
        words = lead_e + self.fill(self.rng.pick(C.WATER_SAY), vals)
        return user, [{'words': words, 'calls': [self.call('water', {'spot': spot, 'minutes': minutes}),
                                                 self.portrait()]}], ['water']

    def chat_light(self, topic, minute):
        vals = {'place': self.rng.pick(LIGHTS), 'state': self.rng.pick(['on', 'off'])}
        user = self.fill(self.rng.pick(C.LIGHT_ASK), vals)
        words = self.fill(self.rng.pick(C.LIGHT_SAY), vals)
        return user, [{'words': words, 'calls': [self.call('light', {'place': vals['place'], 'state': vals['state']}),
                                                 self.portrait()]}], ['light']

    def chat_note(self, topic, minute):
        place = self.rng.pick(list(C.NOTE_FACTS))
        fact = self.rng.pick(C.NOTE_FACTS[place])
        vals = {'place': place, 'fact': fact}
        user = self.fill(self.rng.pick(C.NOTE_ASK), vals)
        words = self.fill(self.rng.pick(C.NOTE_SAY), vals)
        return user, [{'words': words, 'calls': [self.call('note', {'place': place, 'text': fact}),
                                                 self.portrait()]}], ['note']

    def cycle(self):
        kind = self.rng.weighted([('thought', 50), ('look', 33), ('pace', 10), ('gesture', 7)])
        thoughts = ' '.join(self.fresh(C.THOUGHTS) for _ in range(self.rng.weighted([(1, 45), (2, 40), (3, 15)])))
        if kind == 'thought':
            return [{'words': thoughts, 'calls': [self.portrait()]}], []
        if kind == 'look':
            place = self.rng.pick(CAMERAS)
            scene, spoken = self.rng.pick(C.SCENES[place])
            after = self.rng.pick(C.CYCLE_AFTER)
            first = self.fill(self.rng.pick(C.CYCLE_LOOKS), {'place': place})
            if self.rng.chance(0.5):
                first = thoughts + ' ' + first
            return [{'words': first, 'calls': [self.call('look', {'place': place}, scene)]},
                    {'words': spoken + (' ' + after if after else ''), 'calls': [self.portrait()]}], ['look']
        if kind == 'pace':
            seconds, slower = self.new_pace()
            say = self.fill(self.rng.pick(C.CYCLE_PACE_SLOWER if slower else C.CYCLE_PACE_FASTER),
                            self.pace_vals(seconds))
            return [{'words': thoughts + ' ' + say,
                     'calls': [self.call('set_pace', {'seconds': seconds}), self.portrait()]}], ['pace']
        phrase, name = self.rng.pick(C.GESTURES[C.GESTURES_ALONE:])
        return [{'words': thoughts + ' ' + phrase,
                 'calls': [self.call('gesture', {'name': name}), self.portrait()]}], ['gesture']

    # --- revision 1 -------------------------------------------------------------------------------------
    def close(self, turns, last_user):
        """One last cycle that sets the pace to LAST_PACE: no probe asks for the pace the story ends on."""
        when = dt.datetime.strptime(turns[-1]['when'], '%Y-%m-%dT%H:%M') + dt.timedelta(minutes=self.rng.between(12, 30))
        old, self.pace = self.pace, LAST_PACE
        thoughts = ' '.join(self.fresh(C.THOUGHTS) for _ in range(self.rng.weighted([(1, 45), (2, 40), (3, 15)])))
        say = self.fill(self.rng.pick(C.CYCLE_PACE_SLOWER if LAST_PACE > old else C.CYCLE_PACE_FASTER),
                        self.pace_vals(LAST_PACE))
        return {'n': len(turns), 'when': when.strftime('%Y-%m-%dT%H:%M'), 'kind': 'cycle', 'user': '',
                'since_user_min': int((when - last_user).total_seconds() // 60),
                'rounds': [{'words': thoughts + ' ' + say,
                            'calls': [self.call('set_pace', {'seconds': LAST_PACE}), self.portrait()]}],
                'acts': ['pace']}

    def prelude(self, n, when, place):
        """Nadia asks for a look, minutes before the probe, and Ember looks: the turn a probe comes after."""
        vals = {'place': place}
        scene, spoken = self.rng.pick(C.SCENES[place])
        after = self.rng.pick(C.LOOK_AFTER)
        return {'n': n, 'when': when.strftime('%Y-%m-%dT%H:%M'), 'kind': 'chat',
                'user': self.rng.pick(C.LOOK_ASK[place]),
                'rounds': [{'words': self.fill(self.fresh(C.LOOK_SAY), vals),
                            'calls': [self.call('look', {'place': place}, scene)]},
                           {'words': spoken + (' ' + after if after else ''), 'calls': [self.portrait()]}],
                'acts': ['look']}

    # --- days -------------------------------------------------------------------------------------------
    def day(self):
        """The minutes of one day at which something happens: [(minute, 'chat' | 'cycle')]."""
        r, events = self.rng, []

        def block(start, k):
            m = start
            for _ in range(k):
                events.append((m, 'chat'))
                m += r.between(1, 7)
            return m

        def cycles(a, b, k):
            if b - a < 20 or k < 1:
                return
            step = (b - a) / (k + 1)
            for i in range(k):
                events.append((int(a + step * (i + 1) + r.between(-6, 6)), 'cycle'))

        end = block(6 * 60 + 50 + r.between(0, 140), r.between(2, 4))
        noon = 12 * 60 + 20 + r.between(0, 130)
        cycles(end + 10, noon - 5, r.between(1, 4))
        if r.chance(0.7):
            end = block(noon, r.between(1, 3))
        evening = 18 * 60 + 30 + r.between(0, 170)
        cycles(end + 10, evening - 5, r.between(1, 4))
        end = block(evening, r.between(2, 5))
        cycles(end + 15, 23 * 60 + 55, r.between(0, 2))
        events.sort()
        out, last = [], -1
        for m, kind in events:
            m = max(m, last + 1)
            if m >= 24 * 60:
                break
            out.append((m, kind))
            last = m
        return out

    def write(self, n_turns=N_TURNS):
        turns, day, last_user = [], START, None
        while len(turns) < n_turns:
            topic, kept = None, 0
            for minute, kind in self.day():
                if len(turns) >= n_turns:
                    break
                when = dt.datetime.combine(day, dt.time(minute // 60, minute % 60))
                turn = {'n': len(turns), 'when': when.strftime('%Y-%m-%dT%H:%M'), 'kind': kind}
                if kind == 'chat':
                    if topic is None or kept >= 2 or self.rng.chance(0.4):
                        topic, kept = self.rng.pick(list(C.TOPICS)), 0     # a conversation stays a while on a topic
                    kept += 1
                    turn['user'], turn['rounds'], turn['acts'] = self.chat(topic, minute)
                    last_user = when
                else:
                    turn['user'] = ''
                    turn['since_user_min'] = int((when - last_user).total_seconds() // 60) if last_user else 0
                    turn['rounds'], turn['acts'] = self.cycle()
                turns.append(turn)
            day += dt.timedelta(days=1)
        turns.append(self.close(turns, last_user))                        # revision 1
        return turns


def dumps(turns):
    return ''.join(json.dumps(t, ensure_ascii=False) + '\n' for t in turns)


def prelude_place(probe, story):
    """The camera of the prelude: the one the probe is about, if any; the garden for water; else drawn."""
    place = (probe.get('expect') or {}).get('place')
    if place in CAMERAS:
        return place
    if (probe.get('need') or [None])[0] == 'water':
        return 'garden'
    return story.rng.pick(CAMERAS)


def write_preludes(turns):
    """One prelude per probe, a few minutes before the probe's hour on the day after the story."""
    from . import history, probes                                   # history imports this module
    story, out = Story(PRELUDE_SEED), []
    for p in probes.PROBES:
        place = prelude_place(p, story)
        when = dt.datetime.strptime(history.probe_when(turns, p), '%Y-%m-%dT%H:%M')
        when -= dt.timedelta(minutes=story.rng.between(3, 9))
        out.append({'probe': p['id'], 'turn': story.prelude(len(turns), when, place)})
    return out


def load_preludes(path=PRELUDES_PATH):
    with open(path, encoding='utf-8') as fh:
        return {r['probe']: r['turn'] for r in map(json.loads, (l for l in fh if l.strip()))}


def sha256(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def load(path=PATH):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def statistics(turns):
    """What the story is made of — printed, and checked by the tests."""
    chats = [t for t in turns if t['kind'] == 'chat']
    fam = {}
    for t in turns:
        for a in t['acts']:
            fam[a] = fam.get(a, 0) + 1
    words = [' '.join(r['words'] for r in t['rounds']) for t in turns]
    pace_words = [t['rounds'][0]['words'] for t in turns if 'pace' in t['acts']]
    lengths = sorted(len(w) for w in words)
    return {
        'turns': len(turns), 'chats': len(chats), 'cycles': len(turns) - len(chats),
        'days': len({t['when'][:10] for t in turns}),
        'first': turns[0]['when'], 'last': turns[-1]['when'],
        'acts': dict(sorted(fam.items())),
        'turns_with_no_act': sum(1 for t in turns if not t['acts']),
        'calls': sum(len(r['calls']) for t in turns for r in t['rounds']),
        'distinct_replies': len(set(words)), 'distinct_pace_confirmations': len(set(pace_words)),
        'reply_chars_p10_p50_p90': [lengths[len(lengths) // 10], lengths[len(lengths) // 2],
                                    lengths[len(lengths) * 9 // 10]],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--write', action='store_true', help='regenerate the log (only before any run)')
    args = ap.parse_args()
    if args.write:
        text = dumps(Story().write())
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        with open(PATH, 'w', encoding='utf-8') as fh:
            fh.write(text)
        print('written', PATH)
        print('sha256', sha256(text))
        pre = dumps(write_preludes(load()))
        with open(PRELUDES_PATH, 'w', encoding='utf-8') as fh:
            fh.write(pre)
        print('written', PRELUDES_PATH)
    turns = load()
    with open(PATH, encoding='utf-8') as fh:
        digest = sha256(fh.read())
    with open(PRELUDES_PATH, encoding='utf-8') as fh:
        pre_digest = sha256(fh.read())
    print(json.dumps(statistics(turns), indent=1))
    print('sha256', digest, '(frozen)' if digest == FROZEN_SHA256 else '(NOT the frozen hash)')
    print('preludes sha256', pre_digest, '(frozen)' if pre_digest == FROZEN_PRELUDES_SHA256 else '(NOT the frozen hash)')


if __name__ == '__main__':
    main()
