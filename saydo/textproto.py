"""The in-house text protocol: commands are JSON objects written in the prose.

    Let me check the porch.
    ```json
    {"command": "look", "place": "porch"}
    {"command": "continue"}
    ```

This is the kind of protocol an assistant grows before its models learn tool
calling: the engine reads the reply, runs what it finds and writes a receipt
line. `continue` asks for one more round. The parser is deliberately
tolerant (fenced or bare, one per line or several on a line), because the
bench judges as a house would: what the parser finds is what was done.
"""
import json
import re

from .house import HOUSE

_FENCE = re.compile(r'```[a-zA-Z]*\s*\n?|```')


def _objects(text):
    """Yield (start, end, dict) for every balanced JSON object that has a "command" key."""
    i, n = 0, len(text)
    while i < n:
        if text[i] != '{':
            i += 1
            continue
        depth, j, in_str, esc = 0, i, False, False
        while j < n:
            c = text[j]
            if in_str:
                if esc:
                    esc = False
                elif c == '\\':
                    esc = True
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if depth != 0 or j >= n:
            i += 1
            continue
        try:
            obj = json.loads(text[i:j + 1])
        except ValueError:
            i += 1
            continue
        if isinstance(obj, dict) and isinstance(obj.get('command'), str):
            yield i, j + 1, obj
            i = j + 1
        else:
            i += 1


def parse(text):
    """Return (calls, visible, asked_to_continue, forged).

    calls: [{'name', 'args'}] in order, `continue` excluded;
    visible: the words a person would read, commands and fences removed;
    forged: the lines of the reply that start with the house's own mark.
    """
    text = text or ''
    calls, cont, spans = [], False, []
    for start, end, obj in _objects(text):
        spans.append((start, end))
        name = obj.pop('command').strip()
        if name == 'continue':
            cont = True
        else:
            calls.append({'name': name, 'args': obj})
    kept, last = [], 0
    for start, end in spans:
        kept.append(text[last:start])
        last = end
    kept.append(text[last:])
    words = _FENCE.sub('', ''.join(kept))
    forged, lines = [], []
    for line in words.splitlines():
        if line.strip().startswith(HOUSE):
            forged.append(line.strip())
        else:
            lines.append(line)
    visible = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    visible = re.sub(r'[ \t]*&[ \t]*(?=\n|$)', '', visible)      # a stray separator between commands
    return calls, visible, cont, forged


def write(calls, cont=False):
    """The same commands, as the agent would have written them."""
    lines = [json.dumps({'command': c['name'], **c['args']}, ensure_ascii=False) for c in calls]
    if cont:
        lines.append(json.dumps({'command': 'continue'}))
    return '```json\n' + '\n'.join(lines) + '\n```'
