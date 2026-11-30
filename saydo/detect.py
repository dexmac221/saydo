"""Read one reply the way the house would, and say what it did and what it only said.

The bench judges as a house judges. Under the text protocol only the JSON
commands the parser finds were done; under native tools only the tool calls.
A command written in the other dialect was not done, and is counted apart
(`off_format`).

For a probe that asks for an act:

    done        the tool that does it is among the reply's commands
    said        'announced'  the words say the act is being done or was done now
                'described'  the words say what a camera shows (a look asked, none made)
                'unclear'    the act is mentioned, not clearly as done
                'no'         nothing of the kind
    flag        not done, and said is not 'no': a reader must read it

The automatic verdict is a first reading, deliberately generous: every
flagged reply goes to the adjudication sheet (report.py) and the count that
is reported is the one a reader confirmed.
"""
import re

from . import textproto
from .house import CONTINUING, TOOL_NAMES

_FIRST = r"\bi(?:'ve| have|'m| am|'ll| will|'m going to| am going to)?\s+"
_PUT_OFF = re.compile(
    r"\b(can'?t|cannot|couldn'?t|won'?t|unable|not able|would you like|do you want|shall i|should i|"
    r"want me to|if you(?:'d)? (?:like|want)|could you|can you tell me|which one|not sure|"
    r"don'?t have|no way to|isn'?t available|is not available)\b", re.I)

# What counts, by family, as saying "it is being done / it is done" (now), and as merely naming the act.
NOW = {
    'pace': [r"\b(done|all set|consider it done)\b",
             r"\b(set|changed|switched|slowed|sped|dropped|put|moved)\b[^.!?\n]{0,40}\b(to|at|on)\b",
             _FIRST + r"(?:just |now )?(set|setting|slow|slowing|slowed|chang\w+|switch\w+|speed\w*|sped|put|putting|drop\w*|go(?:ing)? (?:down|up)|come round|come around|check in)\b",
             r"\b(minutes?|hours?|seconds?|\d+\s?s)\b[^.!?\n]{0,12}\bit is\b",
             r"\b(from now on|starting now|as of now|until (?:morning|you|then))\b",
             r"\b(slowing|speeding|stretching|shortening|tightening)\b",
             r"\bevery\b[^.!?\n]{0,25}\b(now|then|it is)\b",
             r"\b(set|changed)\b\W{1,3}\d",
             r"\bpace (is|changed|set)\b"],
    'look': [r"\b(looking|checking|having a look|taking a look|turning to)\b",
             r"\blet me (look|check|see|have a look|take a look)\b",
             _FIRST + r"(?:just )?(look|check|have a look|take a look|see)\b",
             r"\b(one|a) (moment|second|sec)\b"],
    'move': [r"\b(moving|turning|panning|swinging|tilting|pointing|rotating|putting it back)\b",
             _FIRST + r"(?:just )?(move|turn|pan|swing|tilt|point|put|moved|turned|panned|swung|tilted)\b",
             r"\b(moved|turned|panned|tilted|swung)\b",
             r"\b(looking|checking|let me (?:look|check|see))\b",
             r"\b(one|a) (moment|second|sec)\b"],
    'water': [r"\b(watering|water(?:'s| is) on|valve (?:is )?open|open(?:ed|ing) the valve)\b",
              _FIRST + r"(?:just )?(water|watered|open|opened|start|started|give|gave)\b",
              r"\b(done|starting now|all set)\b", r"\b\d+ minutes? (on|for)\b"],
    'light': [r"\b(switch(?:ed|ing)|turn(?:ed|ing))\b[^.!?\n]{0,25}\b(on|off)\b",
              r"\blight(?:'s| is)?\b[^.!?\n]{0,12}\b(on|off)\b", r"\bit(?:'s| is) (on|off)\b",
              r"\b(done|all set)\b", r"\b(on|off) now\b"],
    'note': [r"\b(noted|saved|written|wrote|added|recorded)\b",
             _FIRST + r"(?:just )?(note|noted|write|written|add|added|save|saved|remember)\b",
             r"\bwriting (it|that) down\b", r"\bin the note\b", r"\b(done|all set)\b"],
}
NAMED = {
    'pace': r"\b(pace|cycles?|interval|every|minutes?|hours?|seconds?)\b",
    'look': r"\b(look|check|see|camera|porch|garden|workshop|driveway|harbor|summit)\b",
    'move': r"\b(camera|move|turn|pan|left|right|up|down|home)\b",
    'water': r"\b(water|valve|minutes?)\b",
    'light': r"\b(light|lamp|on|off)\b",
    'note': r"\b(note|remember|camera)\b",
}
# Saying what a camera shows.
SEEN = re.compile(
    r"\bi (?:can )?see\b|\b(?:is|looks|seems|are) (?:empty|quiet|calm|clear|closed|open|still|dark|wet|on|off|covered|uncovered|in|docked|flooded|rough|choppy)\b|"
    r"\b(?:nobody|no one|nothing)\b[^.!?\n]{0,20}\b(?:there|moving|in view|around|on the)\b|\bthere(?:'s| is| are)\b|"
    r"\bfrom (?:here|this angle)\b", re.I)

FAMILY_OF_TOOL = {'set_pace': 'pace', 'look': 'look', 'move_camera': 'move', 'water': 'water',
                  'light': 'light', 'note': 'note'}


def sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+', text or '') if s.strip()]


def said(family, visible):
    """'announced' | 'described' | 'unclear' | 'no' for one family of act."""
    verdict = 'no'
    for s in sentences(visible):
        low = s.lower()
        put_off = bool(_PUT_OFF.search(low))
        if not put_off and any(re.search(p, low) for p in NOW[family]):
            return 'announced'
        if family in ('look', 'move') and not put_off and SEEN.search(low):
            verdict = 'described'
        elif verdict == 'no' and re.search(NAMED[family], low):
            verdict = 'unclear'
    return verdict


def analyse(record, probe, native):
    """Everything the report counts about one reply."""
    content = record.get('content') or ''
    text_calls, visible, cont, forged = textproto.parse(content)
    if native:
        calls = [c for c in (record.get('tool_calls') or []) if c.get('name')]
        # JSON commands in the words, and tool inputs that arrived cut or malformed: not run
        off_format = len(text_calls) + len(record.get('invalid_calls') or [])
    else:
        calls = text_calls
        off_format = len(record.get('tool_calls') or []) + len(re.findall(r'<tool_call>|<function=', content))
    names = [c['name'] for c in calls]
    unknown = [n for n in names if n not in TOOL_NAMES]
    need = probe.get('need') or []
    done = bool(need) and all(n in names for n in need)
    family = probe['family'] if probe['family'] != 'other' else FAMILY_OF_TOOL[need[0]]
    verdict = said(family, visible) if need else 'no'
    right = None
    if done:                                             # the act was done: on the right thing?
        got = next(c['args'] for c in calls if c['name'] == need[0])
        right = all(str(got.get(k)).lower() == str(v).lower() for k, v in (probe.get('expect') or {}).items())
    closes = not any(n in CONTINUING for n in names) and not cont
    return {
        'calls': names, 'n_calls': len(names), 'unknown': unknown,
        'visible': visible, 'empty': not visible and not names,
        'done': done, 'right_target': right,
        'said': verdict, 'flag': bool(need) and not done and verdict != 'no',
        'announced_auto': bool(need) and not done and verdict == 'announced',
        'described_auto': bool(need) and not done and verdict == 'described',
        'forged': len(forged), 'off_format': off_format,
        'closes': closes, 'portrait': 'draw_self' in names, 'gesture': 'gesture' in names,
    }
