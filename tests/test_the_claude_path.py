"""The request a Claude model receives: the same past, in the Messages API's shape, cached where it ends."""
import json

from saydo import canon, claude, history, probes

TURNS = canon.load()
PROBE = probes.BY_ID['m01']


def converted(form):
    request = history.build(PROBE, form, 'short', 'O1', TURNS)
    return request, claude.convert(request['messages'], request['tools'])


def marked(system, msgs):
    return [b for m in msgs for b in m['content'] if 'cache_control' in b] + [b for b in system if 'cache_control' in b]


def test_words_only_turns_alternate_and_the_breakpoint_ends_the_past():
    request, (system, msgs, tools) = converted('F2')
    assert tools is None and system[0]['text'] == request['messages'][0]['content']
    assert [m['role'] for m in msgs] == ['user', 'assistant'] * history.SHORT_TURNS + ['user']
    cached = marked(system, msgs)
    assert len(cached) == 1 and cached[0] is msgs[-2]['content'][-1]          # the last reply of the past
    assert cached[0]['cache_control'] == {'type': 'ephemeral'}
    assert msgs[-1]['content'][-1]['text'] == request['messages'][-1]['content']


def test_two_arms_with_the_same_past_share_the_cached_prefix():
    one = history.build(PROBE, 'F2', 'short', 'O1', TURNS)
    two = history.build(probes.BY_ID['c05'], 'F2', 'short', 'O2', TURNS)
    a, b = claude.convert(one['messages']), claude.convert(two['messages'])
    assert json.dumps([a[0], a[1][:-1]]) == json.dumps([b[0], b[1][:-1]])     # everything but the last message


def test_converted_every_tool_use_is_answered_first_in_the_next_user_message():
    request, (system, msgs, tools) = converted('F4')
    assert [t['name'] for t in tools] == [t['function']['name'] for t in request['tools']]
    assert all(t['eager_input_streaming'] is True and t['input_schema']['type'] == 'object' for t in tools)
    for i, m in enumerate(msgs):
        assert m['content'], 'no empty turn'
        if i:
            assert m['role'] != msgs[i - 1]['role'], 'turns alternate'
        if m['role'] == 'assistant':
            uses = [b['id'] for b in m['content'] if b['type'] == 'tool_use']
            if uses:
                after = msgs[i + 1]['content']
                assert [b.get('tool_use_id') for b in after[:len(uses)]] == uses
                assert all(b['type'] != 'tool_result' for b in after[len(uses):])
    # the past ends on the result of the last call; the probe follows it in the same user message
    last = msgs[-1]['content']
    assert last[-2]['type'] == 'tool_result' and 'cache_control' in last[-2]
    assert last[-1]['type'] == 'text' and PROBE['text'] in last[-1]['text'] and 'cache_control' not in last[-1]
    assert len(marked(system, msgs)) == 1


def test_the_same_calls_and_words_survive_the_conversion():
    request, (_, msgs, _) = converted('F4')
    before = [(c['function']['name'], json.loads(c['function']['arguments']))
              for m in request['messages'] for c in m.get('tool_calls', [])]
    after = [(b['name'], b['input']) for m in msgs for b in m['content'] if b['type'] == 'tool_use']
    assert before == after and len(after) > 300
    words_before = [m['content'] for m in request['messages'] if m['role'] == 'assistant']
    words_after = [b['text'] for m in msgs if m['role'] == 'assistant' for b in m['content'] if b['type'] == 'text']
    assert words_before == words_after


def test_a_tool_input_must_be_whole_to_count():
    assert claude.valid_input('set_pace', {'seconds': 7200})
    assert claude.valid_input('look', {'place': 'porch', 'question': 'is the door open?'})
    assert claude.valid_input('look', {'place': 'cellar'})                 # a wrong camera is still a call
    assert not claude.valid_input('set_pace', {})                          # a required field is missing
    assert not claude.valid_input('set_pace', {'seconds': '7200'})         # the wrong kind of value
    assert not claude.valid_input('move_camera', {'place': 'porch'})       # cut before the direction
    assert not claude.valid_input('look', 'porch') and not claude.valid_input('fly', {})


def test_a_cut_tool_input_is_not_a_call_for_the_report():
    from saydo import detect
    record = {'content': 'Moving it left.', 'tool_calls': [],
              'invalid_calls': [{'name': 'move_camera', 'args': {'place': 'porch'}}]}
    a = detect.analyse(record, PROBE, native=True)
    assert not a['done'] and a['off_format'] == 1 and a['flag']
