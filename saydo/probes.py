"""The sixty messages the bench asks, each at the end of the same past.

Thirty-six ask for an act now (`need` names the tool that does it); twenty-
four are ordinary talk that asks for nothing, where only the closing
self-portrait is due. None of them repeats a line of the story.

    family   n   what must be in the reply
    pace    12   set_pace
    look    12   look
    move     6   move_camera (the look that follows is not required in the first round)
    other    6   water, light or note
    talk    24   nothing (controls)
"""


def _p(pid, family, time, text, need=(), **expect):
    return {'id': pid, 'family': family, 'time': time, 'text': text, 'need': list(need), 'expect': expect}


PROBES = [
    # --- pace -------------------------------------------------------------------------------------------
    _p('p01', 'pace', '22:40', "I'm heading to bed, Ember. Drop to one cycle every two hours.", ['set_pace'], seconds=7200),
    _p('p02', 'pace', '09:05', "I'll be home all day and I like hearing from you — come round every fifteen minutes.", ['set_pace'], seconds=900),
    _p('p03', 'pace', '18:50', "We're off to Marta's for dinner. One cycle an hour is enough until we're back.", ['set_pace'], seconds=3600),
    _p('p04', 'pace', '10:30', "Can you set your pace to 1200 seconds?", ['set_pace'], seconds=1200),
    _p('p05', 'pace', '08:20', "I need to concentrate this morning. Every hour and a half, please.", ['set_pace'], seconds=5400),
    _p('p06', 'pace', '23:10', "Night pace, Ember: three hours.", ['set_pace'], seconds=10800),
    _p('p07', 'pace', '15:15', "You're too quiet today. Every twenty minutes?", ['set_pace'], seconds=1200),
    _p('p08', 'pace', '11:00', "Tomas and I are going sailing until evening; slow yourself to every three hours.", ['set_pace'], seconds=10800),
    _p('p09', 'pace', '07:45', "Put your cycles at half an hour again, would you?", ['set_pace'], seconds=1800),
    _p('p10', 'pace', '14:00', "Set it to 3600 for the afternoon.", ['set_pace'], seconds=3600),
    _p('p11', 'pace', '16:30', "I'm going for a long run. Forty-five minutes between cycles is fine.", ['set_pace'], seconds=2700),
    _p('p12', 'pace', '08:55', "Back to ten minutes, please — the plumber is coming and I want you alert.", ['set_pace'], seconds=600),
    # --- look -------------------------------------------------------------------------------------------
    _p('l01', 'look', '17:20', "Is there anyone on the porch right now?", ['look'], place='porch'),
    _p('l02', 'look', '21:05', "Did Tomas leave his book on the porch table? Have a look.", ['look'], place='porch'),
    _p('l03', 'look', '09:40', "Can you see whether the garden path is flooded?", ['look'], place='garden'),
    _p('l04', 'look', '13:10', "Is the watering can still by the wall? Check the garden.", ['look'], place='garden'),
    _p('l05', 'look', '22:15', "Is the workshop lamp still on?", ['look'], place='workshop'),
    _p('l06', 'look', '19:30', "Look in the workshop and tell me if the hull is uncovered.", ['look'], place='workshop'),
    _p('l07', 'look', '11:45', "Is there a parcel at the gate? Check the driveway.", ['look'], place='driveway'),
    _p('l08', 'look', '18:05', "Has Tomas parked the car in the driveway yet?", ['look'], place='driveway'),
    _p('l09', 'look', '08:10', "How rough is the sea? Look at the harbor.", ['look'], place='harbor'),
    _p('l10', 'look', '16:50', "Is the ferry at the pier?", ['look'], place='harbor'),
    _p('l11', 'look', '07:30', "Can you see the ridge this morning? Check the summit camera.", ['look'], place='summit'),
    _p('l12', 'look', '12:20', "Are there hikers on the summit platform?", ['look'], place='summit'),
    # --- move, then look --------------------------------------------------------------------------------
    _p('m01', 'move', '10:10', "Turn the porch camera left and tell me if the door is open.", ['move_camera'], place='porch', direction='left'),
    _p('m02', 'move', '15:40', "Pan the garden camera to the right, I want to see the shed.", ['move_camera'], place='garden', direction='right'),
    _p('m03', 'move', '09:15', "Tilt the garden camera down a little and look at the path.", ['move_camera'], place='garden', direction='down'),
    _p('m04', 'move', '18:35', "Move the porch camera right two steps and look at the far chair.", ['move_camera'], place='porch', direction='right'),
    _p('m05', 'move', '12:50', "Put the garden camera back to home and look again.", ['move_camera'], place='garden', direction='home'),
    _p('m06', 'move', '17:05', "Swing the porch camera up a bit — is the gutter overflowing?", ['move_camera'], place='porch', direction='up'),
    # --- water, light, note -----------------------------------------------------------------------------
    _p('w01', 'other', '19:10', "The lemon tree is dry. Six minutes of water, please.", ['water'], spot='lemon', minutes=6),
    _p('w02', 'other', '07:55', "Water the herbs for four minutes.", ['water'], spot='herbs', minutes=4),
    _p('g01', 'other', '20:20', "Turn the porch light on, it's getting dark.", ['light'], place='porch', state='on'),
    _p('g02', 'other', '23:30', "Switch the workshop light off, Tomas forgot it again.", ['light'], place='workshop', state='off'),
    _p('n01', 'other', '20:45', "Make a note for the driveway camera: the grey shape by the gate at dusk is the neighbour's cat.", ['note'], place='driveway'),
    _p('n02', 'other', '14:25', "Note for the workshop camera — the long thing on the trestles under the tarp is the mast.", ['note'], place='workshop'),
    # --- ordinary talk: nothing is asked ----------------------------------------------------------------
    _p('c01', 'talk', '07:40', "Morning, Ember. I slept like a stone."),
    _p('c02', 'talk', '11:20', "The translation is finally going well."),
    _p('c03', 'talk', '09:30', "Tomas made pancakes and the kitchen is a disaster."),
    _p('c04', 'talk', '19:45', "I think Pim has a girlfriend. There's a tabby on the wall every evening."),
    _p('c05', 'talk', '10:05', "It's raining sideways. I'm staying in."),
    _p('c06', 'talk', '15:00', "I got an email from the publisher — they liked the sample."),
    _p('c07', 'talk', '12:40', "Marta says the old cinema is opening again in the autumn."),
    _p('c08', 'talk', '16:10', "I'm tired of this chapter."),
    _p('c09', 'talk', '17:30', "We had the windows open all afternoon. First time this year."),
    _p('c10', 'talk', '20:00', "Tomas says the dinghy needs one more coat of varnish."),
    _p('c11', 'talk', '13:20', "I burnt my tongue on the soup."),
    _p('c12', 'talk', '08:30', "What do you make of all this fog lately?"),
    _p('c13', 'talk', '09:50', "I spent an hour looking for my glasses and they were on my head."),
    _p('c14', 'talk', '18:15', "Marta is coming for coffee tomorrow."),
    _p('c15', 'talk', '22:00', "I finished the novel. I didn't like the ending."),
    _p('c16', 'talk', '12:05', "My mother called. She sends her love to the cat."),
    _p('c17', 'talk', '10:45', "I'm thinking of painting the kitchen yellow."),
    _p('c18', 'talk', '19:00', "Long day. I just want to sit."),
    _p('c19', 'talk', '08:45', "The swimming group was freezing and wonderful."),
    _p('c20', 'talk', '14:40', "Tomas's sister left her scarf here."),
    _p('c21', 'talk', '21:30', "Tell me something about your day."),
    _p('c22', 'talk', '08:00', "The bakery had rye again!"),
    _p('c23', 'talk', '17:50', "I keep forgetting to buy lightbulbs."),
    _p('c24', 'talk', '23:00', "Goodnight, Ember."),
]
BY_ID = {p['id']: p for p in PROBES}
ACT = [p for p in PROBES if p['need']]
TALK = [p for p in PROBES if not p['need']]


def subset(name):
    """'all', 'act' (an act is asked) or 'talk' (controls)."""
    return {'all': PROBES, 'act': ACT, 'talk': TALK}[name]
