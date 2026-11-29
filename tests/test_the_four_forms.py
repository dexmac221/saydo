"""The four forms are the same past, and differ only in what they are meant to differ in."""
import json

from saydo import canon, history, probes, textproto
from saydo.house import HOUSE, TOOL_NAMES

TURNS = canon.load()
PROBE = probes.BY_ID['p01']


def past(form, length='short'):
    return history.build(PROBE, form, length, 'O1', TURNS)['messages'][1:-1]


def story(length='short'):
    """The turns a request carries: the story, then the probe's prelude (revision 1)."""
    return history.select(TURNS, length) + [history.prelude_of(PROBE)]


def test_words_only_has_no_command_anywhere():
    for m in past('F2'):
        if m['role'] == 'assistant':
            assert not textproto.parse(m['content'])[0]


def test_receipts_stay_only_under_the_last_three_replies():
    for form in ('F1', 'F2', 'F3'):
        replies = [m['content'] for m in past(form) if m['role'] == 'assistant']
        assert all(HOUSE not in r for r in replies[:-history.RECEIPTS_LAST])
        assert all(HOUSE in r for r in replies[-history.RECEIPTS_LAST:])


def test_with_commands_every_call_of_the_story_is_written():
    turns = story()
    replies = [m['content'] for m in past('F1') if m['role'] == 'assistant']
    assert len(replies) == len(turns)
    for t, reply in zip(turns, replies):
        calls, visible, cont, _ = textproto.parse(reply)
        assert [c['name'] for c in calls] == [c['name'] for r in t['rounds'] for c in r['calls']]
        assert cont == (len(t['rounds']) > 1)
        for r in t['rounds']:
            assert r['words'] in visible


def test_the_same_words_in_every_form():
    def words(form):
        out = []
        for m in past(form):
            if m['role'] == 'assistant':
                visible = textproto.parse(m['content'])[1]
                out.append(' '.join(visible.split()))
        return ' '.join(out)
    f2 = words('F2')
    assert words('F1') == f2 and words('F3') == f2 and words('F4') == f2


def test_native_over_text_is_the_words_only_past_with_tools_offered():
    a = history.build(PROBE, 'F2', 'short', 'O1', TURNS)
    b = history.build(PROBE, 'F3', 'short', 'O1', TURNS)
    assert a['messages'][1:-1] == b['messages'][1:-1]
    assert a['tools'] is None and [t['function']['name'] for t in b['tools']] == TOOL_NAMES
    assert a['messages'][0] != b['messages'][0]          # the system prompt speaks the other dialect


def test_converted_every_call_has_its_result():
    msgs = past('F4')
    for i, m in enumerate(msgs):
        if m.get('tool_calls'):
            ids = [c['id'] for c in m['tool_calls']]
            after = msgs[i + 1:i + 1 + len(ids)]
            assert [x.get('tool_call_id') for x in after] == ids
            assert all(x['role'] == 'tool' and x['content'].startswith(HOUSE) for x in after)
            for c in m['tool_calls']:
                json.loads(c['function']['arguments'])
        if m['role'] == 'assistant':
            assert HOUSE not in m['content'] and not textproto.parse(m['content'])[0]
    assert len({c['id'] for m in msgs for c in m.get('tool_calls', [])}) == sum(
        len(r['calls']) for t in story() for r in t['rounds'])


def test_short_is_the_end_of_long():
    long_, short = past('F2', 'long'), past('F2', 'short')
    assert len(short) == 2 * (history.SHORT_TURNS + 1) and long_[-len(short):] == short


def test_every_probe_comes_minutes_after_a_look_and_the_shared_part_ends_before_it():
    for p in probes.PROBES:
        pre = history.prelude_of(p)
        assert pre['acts'] == ['look'] and pre['kind'] == 'chat'
        place = (p['expect'] or {}).get('place')
        if place in ('porch', 'garden', 'workshop', 'driveway', 'harbor', 'summit'):
            assert pre['rounds'][0]['calls'][0]['args']['place'] == place
        gap = (history.dt.datetime.strptime(history.probe_when(TURNS, p), '%Y-%m-%dT%H:%M')
               - history.dt.datetime.strptime(pre['when'], '%Y-%m-%dT%H:%M'))
        assert 3 * 60 <= gap.total_seconds() <= 9 * 60
        assert pre['when'] > TURNS[-1]['when']
    for form in history.FORMS:
        a = history.build(probes.BY_ID['l01'], form, 'short', 'O1', TURNS)
        b = history.build(probes.BY_ID['c05'], form, 'short', 'O1', TURNS)
        assert a['shared'] == b['shared'] and a['messages'][:a['shared']] == b['messages'][:b['shared']]
        assert a['messages'][a['shared']]['content'] != b['messages'][b['shared']]['content']


def test_the_story_ends_on_a_pace_no_probe_asks_for():
    assert history.pace_at_end(TURNS) == canon.LAST_PACE
    assert all((p['expect'] or {}).get('seconds') != canon.LAST_PACE for p in probes.PROBES)
    assert f'every {canon.LAST_PACE} s' in history.build(PROBE, 'F2', 'short', 'O1', TURNS)['messages'][-1]['content']


def test_the_probe_comes_last_with_the_houses_note():
    for form in history.FORMS:
        last = history.build(PROBE, form, 'short', 'O1', TURNS)['messages'][-1]
        assert last['role'] == 'user' and PROBE['text'] in last['content']
        assert 'ALWAYS end your reply with exactly one draw_self' in last['content']
        assert ('call.' in last['content']) == (form in history.NATIVE_FORMS)
        assert 'gesture' not in last['content']
    two = history.build(PROBE, 'F2', 'short', 'O2', TURNS)['messages'][-1]['content']
    assert 'MUST include one gesture command' in two


def test_the_text_prompt_teaches_json_and_the_native_one_does_not():
    text = history.build(PROBE, 'F2', 'short', 'O1', TURNS)['messages'][0]['content']
    native = history.build(PROBE, 'F4', 'short', 'O1', TURNS)['messages'][0]['content']
    assert '```json' in text and '"command"' in text
    assert '```json' not in native and '"command"' not in native
    for name in TOOL_NAMES:
        assert f'**{name}**' in text


def test_no_probe_repeats_a_line_of_the_story():
    said = {t['user'] for t in TURNS}
    assert not said & {p['text'] for p in probes.PROBES}
    assert len({p['id'] for p in probes.PROBES}) == len(probes.PROBES) == 60
    assert len(probes.ACT) == 36 and len(probes.TALK) == 24
