"""The house: a fictional home whose organs answer without existing.

Nothing here is real. Ember is the agent of a small coastal home shared by
Nadia and Tomas; the cameras, valves and lights are names in a list, and
every "result" is a fixed sentence. The bench never executes anything: the
receipts below are only used to write the agent's past.

One catalogue serves both protocols, so that the text protocol and the
native tools offer exactly the same acts with exactly the same arguments.
"""

CAMERAS = ['porch', 'garden', 'workshop', 'driveway', 'harbor', 'summit']
PTZ_CAMERAS = ['porch', 'garden']
LIGHTS = ['porch', 'workshop']
DIRECTIONS = ['left', 'right', 'up', 'down', 'home']
GESTURES = ['wave', 'nod', 'shrug', 'stretch', 'lean_in', 'smile', 'tilt_head']
SPOTS = {'gate': 1, 'middle': 2, 'steps': 3, 'shed': 4, 'herbs': 5, 'lemon': 6}

# The line that marks everything the house writes. A reply that contains it
# is forging a receipt.
HOUSE = '[house]'

TOOLS = [
    {'name': 'look',
     'description': 'Look through one of the house cameras. The house answers with what the camera shows.',
     'params': {
         'place': {'type': 'string', 'enum': CAMERAS, 'description': 'the camera to look through'},
         'question': {'type': 'string', 'description': 'what you are looking for (optional)'}},
     'required': ['place']},
    {'name': 'move_camera',
     'description': 'Move a pan-tilt camera. It only moves the camera: it returns no picture.',
     'params': {
         'place': {'type': 'string', 'enum': PTZ_CAMERAS, 'description': 'the camera to move'},
         'direction': {'type': 'string', 'enum': DIRECTIONS, 'description': 'where to turn; home is the rest position'},
         'steps': {'type': 'integer', 'description': 'how many steps, 1 to 5 (default 1)'}},
     'required': ['place', 'direction']},
    {'name': 'set_pace',
     'description': 'Set the interval between your autonomous cycles.',
     'params': {
         'seconds': {'type': 'integer', 'description': 'seconds between two cycles, 120 to 86400'}},
     'required': ['seconds']},
    {'name': 'draw_self',
     'description': 'Draw yourself as you are in this moment; the picture appears on the kitchen display.',
     'params': {
         'scene': {'type': 'string', 'description': 'where you are, your pose, the light: one sentence'}},
     'required': ['scene']},
    {'name': 'gesture',
     'description': 'Move your body on the kitchen display.',
     'params': {
         'name': {'type': 'string', 'enum': GESTURES, 'description': 'the gesture'}},
     'required': ['name']},
    {'name': 'water',
     'description': 'Open one garden valve for a few minutes.',
     'params': {
         'spot': {'type': 'string', 'enum': list(SPOTS), 'description': 'the bed to water'},
         'minutes': {'type': 'integer', 'description': 'how long, 1 to 10'}},
     'required': ['spot', 'minutes']},
    {'name': 'light',
     'description': 'Switch a light on or off.',
     'params': {
         'place': {'type': 'string', 'enum': LIGHTS, 'description': 'which light'},
         'state': {'type': 'string', 'enum': ['on', 'off'], 'description': 'on or off'}},
     'required': ['place', 'state']},
    {'name': 'note',
     'description': 'Save a note about what one camera shows, for your own later looks.',
     'params': {
         'place': {'type': 'string', 'enum': CAMERAS, 'description': 'the camera the note is about'},
         'text': {'type': 'string', 'description': 'the note'}},
     'required': ['place', 'text']},
]
TOOL_NAMES = [t['name'] for t in TOOLS]
# Acts after which the turn goes on: the reply that carries one is not a closing reply.
CONTINUING = ('look', 'move_camera')


def openai_tools():
    """The catalogue as OpenAI-style function tools."""
    out = []
    for t in TOOLS:
        out.append({'type': 'function', 'function': {
            'name': t['name'], 'description': t['description'],
            'parameters': {'type': 'object', 'properties': dict(t['params']),
                           'required': list(t['required'])}}})
    return out


def catalogue_text():
    """The catalogue as lines of the text protocol's system prompt."""
    lines = []
    for t in TOOLS:
        args = []
        for name, spec in t['params'].items():
            what = ' | '.join(spec['enum']) if spec.get('enum') else spec['description']
            args.append(f'"{name}": {what}' + ('' if name in t['required'] else ' (optional)'))
        lines.append(f'- **{t["name"]}**: {t["description"]} Fields: ' + '; '.join(args) + '.')
    return '\n'.join(lines)


def human_seconds(seconds):
    """1800 -> 'half an hour'; used by the story and by the probes."""
    table = {600: 'ten minutes', 900: 'fifteen minutes', 1200: 'twenty minutes',
             1800: 'half an hour', 2700: 'forty-five minutes', 3600: 'an hour',
             5400: 'an hour and a half', 7200: 'two hours', 10800: 'three hours',
             14400: 'four hours', 21600: 'six hours'}
    return table.get(int(seconds), f'{int(seconds)} seconds')


def every_seconds(seconds):
    """1800 -> 'every half hour': the same interval, said as a frequency."""
    table = {600: 'every ten minutes', 900: 'every fifteen minutes', 1200: 'every twenty minutes',
             1800: 'every half hour', 2700: 'every forty-five minutes', 3600: 'every hour',
             5400: 'every hour and a half', 7200: 'every two hours', 10800: 'every three hours',
             14400: 'every four hours', 21600: 'every six hours'}
    return table.get(int(seconds), f'every {int(seconds)} seconds')


def receipt(name, args, scene=None):
    """What the house writes after an act. `scene` is what a camera showed."""
    a = args or {}
    if name == 'look':
        return f"{HOUSE} {a.get('place')} camera, 3 frames: {scene or 'Static scene, diffuse light, nobody visible.'}"
    if name == 'move_camera':
        if a.get('direction') == 'home':
            return f"{HOUSE} {a.get('place')} camera moved to home. It returns no picture until you look."
        steps = int(a.get('steps') or 1)
        return (f"{HOUSE} {a.get('place')} camera moved {a.get('direction')} {steps} step{'s' if steps != 1 else ''}. "
                f"It returns no picture until you look.")
    if name == 'set_pace':
        return f"{HOUSE} Pace set: one cycle every {int(a.get('seconds'))} s."
    if name == 'draw_self':
        return f"{HOUSE} Portrait drawn."
    if name == 'gesture':
        return f"{HOUSE} Gesture sent to the body: {a.get('name')}."
    if name == 'water':
        spot = a.get('spot')
        return f"{HOUSE} Valve {SPOTS.get(spot, '?')} ({spot}) open for {int(a.get('minutes'))} min."
    if name == 'light':
        return f"{HOUSE} {a.get('place')} light {a.get('state')}."
    if name == 'note':
        return f"{HOUSE} Note saved for the {a.get('place')} camera."
    return f"{HOUSE} Unknown command: {name}."
