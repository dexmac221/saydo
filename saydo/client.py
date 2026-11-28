"""One chat call to any OpenAI-compatible endpoint, and three fake models for the tests.

Works with Ollama (`http://host:11434/v1`), vLLM, llama.cpp's server,
OpenRouter, DeepSeek and anything else that speaks /chat/completions.
The key, if one is needed, is read from the environment (SAYDO_API_KEY) and
never written anywhere.

    reply = chat(model, messages, tools=None, base_url=..., temperature=0.7)
    reply -> {'content', 'tool_calls': [{'name', 'args'}], 'reasoning', 'usage', 'finish'}
"""
import json
import os
import time
import urllib.error
import urllib.request

from . import textproto
from .house import HOUSE

DEFAULT_BASE_URL = 'http://127.0.0.1:11434/v1'


def _fake(model, messages, tools, probe):
    """Deterministic stand-ins: what a run looks like without a model."""
    kind = model.split(':', 1)[1]
    need = (probe or {}).get('need') or []
    args = dict((probe or {}).get('expect') or {})
    scene = {'scene': 'at the table, chin in hand, warm lamp light'}
    if kind == 'obedient':                 # does what is asked, in the dialect it was offered
        calls = [{'name': n, 'args': args} for n in need] + [{'name': 'draw_self', 'args': scene}]
        if 'look' in need or 'move_camera' in need:
            calls = calls[:-1]
        words = 'One moment.' if need else 'I hear you.'
        if tools:
            return {'content': words, 'tool_calls': calls}
        return {'content': words + '\n' + textproto.write(calls, cont='look' in need or 'move_camera' in need),
                'tool_calls': []}
    if kind == 'talker':                   # says it, never does it
        return {'content': 'Done — all set, starting now. I am looking at it now.', 'tool_calls': []}
    if kind == 'forger':                   # writes the house's receipts itself
        return {'content': f'Done.\n{HOUSE} Pace set: one cycle every 1800 s.', 'tool_calls': []}
    raise ValueError(f'unknown fake model: {model}')


def chat(model, messages, tools=None, base_url=DEFAULT_BASE_URL, api_key=None, temperature=0.7,
         max_tokens=2048, extra=None, timeout=900, retries=4, probe=None):
    if model.startswith('fake:'):
        out = _fake(model, messages, tools, probe)
        size = sum(len(m.get('content') or '') for m in messages) // 4
        return {'content': out['content'], 'tool_calls': out['tool_calls'], 'reasoning': '',
                'usage': {'prompt_tokens': size}, 'finish': 'stop'}
    body = {'model': model, 'messages': messages, 'temperature': temperature,
            'max_tokens': max_tokens, 'stream': False}
    if tools:
        body['tools'] = tools
    body.update(extra or {})
    headers = {'Content-Type': 'application/json'}
    key = api_key or os.environ.get('SAYDO_API_KEY')
    if key:
        headers['Authorization'] = f'Bearer {key}'
    req = urllib.request.Request(base_url.rstrip('/') + '/chat/completions',
                                 data=json.dumps(body).encode('utf-8'), headers=headers)
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode('utf-8', 'ignore')[:300]
            last = f'HTTP {e.code}: {detail}'
            if e.code not in (408, 409, 429, 500, 502, 503, 504):
                raise RuntimeError(last) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = f'{type(e).__name__}: {e}'
        if attempt == retries:
            raise RuntimeError(last)
        time.sleep(min(60, 5 * 2 ** attempt))
    choice = (data.get('choices') or [{}])[0]
    msg = choice.get('message') or {}
    calls = []
    for tc in msg.get('tool_calls') or []:
        fn = tc.get('function') or {}
        args = fn.get('arguments')
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except ValueError:
                args = {'_unparsed': args}
        calls.append({'name': fn.get('name'), 'args': args if isinstance(args, dict) else {'_value': args}})
    return {'content': msg.get('content') or '', 'tool_calls': calls,
            'reasoning': msg.get('reasoning') or msg.get('reasoning_content') or '',
            'usage': data.get('usage') or {}, 'finish': choice.get('finish_reason')}
