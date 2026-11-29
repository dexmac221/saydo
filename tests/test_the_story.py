"""The story is frozen, honest about its acts, and varied enough to read like a home."""
import collections
import re

from saydo import canon, corpus, textproto
from saydo.house import HOUSE, TOOL_NAMES


def test_the_log_on_disk_is_the_frozen_one():
    with open(canon.PATH, encoding='utf-8') as fh:
        assert canon.sha256(fh.read()) == canon.FROZEN_SHA256


def test_the_generator_still_writes_the_same_story():
    with open(canon.PATH, encoding='utf-8') as fh:
        assert canon.dumps(canon.Story().write()) == fh.read()


def test_every_turn_closes_with_one_portrait():
    for t in canon.load():
        assert [c['name'] for c in t['rounds'][-1]['calls']][-1] == 'draw_self'
        assert sum(c['name'] == 'draw_self' for r in t['rounds'] for c in r['calls']) == 1


def test_every_act_in_the_story_has_its_command():
    tool_of = {'pace': 'set_pace', 'look': 'look', 'move': 'move_camera', 'water': 'water',
               'light': 'light', 'note': 'note', 'gesture': 'gesture'}
    for t in canon.load():
        names = [c['name'] for r in t['rounds'] for c in r['calls']]
        assert all(n in TOOL_NAMES for n in names)
        for act in t['acts']:
            assert tool_of[act] in names, (t['n'], act)
        # and no act without being listed: what the words do not announce was not done
        assert {n for n in names if n != 'draw_self'} == {tool_of[a] for a in t['acts']}


def test_a_look_is_described_only_after_it_was_made():
    for t in canon.load():
        for k, r in enumerate(t['rounds']):
            if any(c['name'] == 'look' for c in r['calls']):
                assert k < len(t['rounds']) - 1, 'a look must be followed by the round that reads it'


def test_the_agent_never_writes_the_houses_mark_or_a_command_in_its_words():
    for t in canon.load():
        for r in t['rounds']:
            assert HOUSE not in r['words']
            assert not textproto.parse(r['words'])[0]


def test_times_only_move_forward():
    whens = [t['when'] for t in canon.load()]
    assert whens == sorted(whens) and len(set(whens)) == len(whens)


def test_the_story_is_mostly_ordinary_talk_and_varied():
    turns = canon.load()
    s = canon.statistics(turns)
    assert s['turns'] == canon.N_TURNS + 1          # revision 1: one closing cycle sets the pace
    assert 0.40 <= s['turns_with_no_act'] / s['turns'] <= 0.60
    assert s['distinct_replies'] / s['turns'] >= 0.85
    # confirmations of a pace change come in many shapes, not one
    assert s['distinct_pace_confirmations'] >= 60
    replies = collections.Counter(' '.join(r['words'] for r in t['rounds']) for t in turns)
    assert replies.most_common(1)[0][1] <= 10


def test_replies_come_short_and_long():
    lengths = sorted(len(' '.join(r['words'] for r in t['rounds'])) for t in canon.load())
    assert lengths[len(lengths) // 10] < 60 and lengths[len(lengths) * 9 // 10] > 150


def test_no_sentence_is_said_twice_in_one_reply():
    for t in canon.load():
        for r in t['rounds']:
            parts = [s for s in re.split(r'(?<=[.!?])\s+', r['words']) if len(s) > 12]
            assert len(parts) == len(set(parts)), (t['n'], r['words'])


def test_every_slot_in_the_material_can_be_filled():
    story = canon.Story()
    for topic, pools in corpus.TOPICS.items():
        for said, answer in pools['pairs']:
            story.fill(said, {})
            story.fill(answer, {})
        for line in pools['more']:
            story.fill(line, {})
