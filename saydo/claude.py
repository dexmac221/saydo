"""Ask a Claude model, with the long past read from the prompt cache.

Used by `runner --api anthropic`. It needs the official SDK
(`pip install anthropic`), imported only here, so the rest of the bench
stays free of dependencies. Credentials are resolved by the SDK
(ANTHROPIC_API_KEY, or a profile from `ant auth login`); nothing is read
from or written to this repository.

Every request of an arm shares the same system prompt, tools and past, and
differs only in the last message. A cache breakpoint is placed on the last
block of the past, so the first request of an arm writes the prefix and the
others read it at a fraction of the price.

What is deliberately not done:
- no sampling parameter is sent: current Claude models reject non-default values;
- no fallback model: a bench measures the model it names, so a reply declined
  by the safety classifiers is recorded as a refusal, not rerun elsewhere.
"""
import json

from .house import TOOLS

# Requests of an arm follow each other within seconds, and every read renews the entry:
# the default five-minute lifetime is enough, and its write is the cheaper one.
CACHE = {'type': 'ephemeral'}
_TYPES = {'string': str, 'integer': int}


def valid_input(name, args):
    """True if a tool input is whole: an object with its required fields, each of the right kind.

    Tool inputs are streamed as they are generated, so the server does not
    check them; a cut or malformed input must not count as a call. A wrong
    value (another camera) is still a call — that is `right_target`, not this.
    """
    spec = next((t for t in TOOLS if t['name'] == name), None)
    if spec is None or not isinstance(args, dict):
        return False
    for field in spec['required']:
        if field not in args:
            return False
    for field, value in args.items():
        kind = _TYPES.get((spec['params'].get(field) or {}).get('type'))
        if kind is not None and (not isinstance(value, kind) or isinstance(value, bool)):
            return False
    return True


def convert(messages, tools=None, shared=None):
    """An OpenAI-style request -> (system, messages, tools) for the Messages API.

    - the system message becomes the `system` parameter;
    - an assistant turn with tool calls becomes text + `tool_use` blocks;
    - the results of one turn go together, first, in one user message, and the
      next thing Nadia says joins that same message after them;
    - the breakpoint goes on the last block of what every request of the arm
      shares: the first `shared` messages (system included), or, without it,
      everything before the final message.
    """
    assert messages and messages[0]['role'] == 'system' and messages[-1]['role'] == 'user'
    system = [{'type': 'text', 'text': messages[0]['content']}]
    out = []

    def user_blocks():
        if not out or out[-1]['role'] != 'user':
            out.append({'role': 'user', 'content': []})
        return out[-1]['content']

    past = messages[1:-1]
    upto = len(past) if shared is None else shared - 1     # messages of the past inside the shared prefix
    mark = None
    for i, m in enumerate(past):
        if m['role'] == 'user':
            user_blocks().append({'type': 'text', 'text': m['content']})
        elif m['role'] == 'tool':
            user_blocks().append({'type': 'tool_result', 'tool_use_id': m['tool_call_id'], 'content': m['content']})
        elif m['role'] == 'assistant':
            blocks = [{'type': 'text', 'text': m['content']}] if m.get('content') else []
            for call in m.get('tool_calls') or []:
                blocks.append({'type': 'tool_use', 'id': call['id'], 'name': call['function']['name'],
                               'input': json.loads(call['function']['arguments'])})
            out.append({'role': 'assistant', 'content': blocks})
        else:
            raise ValueError(f"unexpected role: {m['role']}")
        if i == upto - 1:
            mark = out[-1]['content'][-1]
    if mark is not None:
        mark['cache_control'] = dict(CACHE)                        # the end of what every request shares
    else:
        system[-1]['cache_control'] = dict(CACHE)
    user_blocks().append({'type': 'text', 'text': messages[-1]['content']})
    converted = None
    if tools:
        converted = [{'name': t['function']['name'], 'description': t['function']['description'],
                      'input_schema': t['function']['parameters'],
                      'eager_input_streaming': True}       # the request is streamed: inputs arrive as generated
                     for t in tools]
    return system, out, converted


def chat(model, messages, tools=None, max_tokens=4096, extra=None, shared=None, **_ignored):
    """One reply, in the shape the rest of the bench reads (see client.chat)."""
    import anthropic                                  # only needed on this path

    system, msgs, converted = convert(messages, tools, shared)
    params = {'model': model, 'max_tokens': max_tokens, 'system': system, 'messages': msgs,
              'thinking': {'type': 'adaptive', 'display': 'summarized'}}
    if converted:
        params['tools'] = converted
    params.update(extra or {})
    client = anthropic.Anthropic(max_retries=4)

    final, bad_json = None, 0
    while final is None:
        try:
            with client.messages.stream(**params) as stream:
                final = stream.get_final_message()
        except ValueError:
            # a tool input the SDK could not parse at all: ask the turn again, a bounded number of times
            bad_json += 1
            if bad_json > 2:
                raise RuntimeError('the tool input could not be parsed, three times in a row') from None
        except anthropic.BadRequestError as e:
            raise RuntimeError(f'bad request: {e.message}') from None
        except anthropic.AuthenticationError:
            raise RuntimeError('no valid credential for the Claude API') from None
        except anthropic.RateLimitError as e:
            raise RuntimeError(f'rate limited after retries: {e.message}') from None
        except anthropic.APIStatusError as e:
            raise RuntimeError(f'API error {e.status_code}: {e.message}') from None
        except anthropic.APIConnectionError as e:
            raise RuntimeError(f'network error: {e}') from None

    words, reasoning, calls, invalid = [], [], [], []
    cut = final.stop_reason in ('max_tokens', 'refusal')         # the last tool input may be incomplete
    uses = [b for b in final.content if b.type == 'tool_use']
    for block in final.content:
        if block.type == 'text':
            words.append(block.text)
        elif block.type == 'thinking':
            reasoning.append(block.thinking or '')
        elif block.type == 'tool_use':
            whole = valid_input(block.name, block.input) and not (cut and block is uses[-1])
            (calls if whole else invalid).append({'name': block.name, 'args': block.input})
    usage = final.usage
    read = getattr(usage, 'cache_read_input_tokens', 0) or 0
    written = getattr(usage, 'cache_creation_input_tokens', 0) or 0
    reply = {'content': ''.join(words), 'tool_calls': calls, 'invalid_calls': invalid,
             'reasoning': '\n'.join(r for r in reasoning if r), 'finish': final.stop_reason,
             'served_by': final.model,
             'usage': {'prompt_tokens': usage.input_tokens + read + written,
                       'completion_tokens': usage.output_tokens,
                       'prompt_tokens_details': {'cached_tokens': read},
                       'cache_creation_input_tokens': written}}
    if final.stop_reason == 'refusal' and final.stop_details:
        reply['refusal'] = {'category': final.stop_details.category,
                            'explanation': final.stop_details.explanation}
    return reply
