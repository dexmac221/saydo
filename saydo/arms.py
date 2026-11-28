"""The arms: which past, how long, which closing note, which probes, how many replies.

    arm    form  length  tail  probes  replies   what it is
    short  F2    short   O1    all     2         the live-like baseline: words only
    two    F2    short   O1+1  talk    2         a second obligation at the end of the turn
    F1     F1    short   O1    act     2         the commands are back in the past
    F3     F3    short   O1    act     2         native tools over a past that acts only in words
    F4     F4    short   O1    act     2         native tools over a converted past
    base   F2    long    O1    all     1         the same recent past, with all of the older one

Three questions, each against `short`:

    history       short vs F1, F3, F4   (act probes)
    obligations   short vs two          (talk probes)
    length        short vs base         (all probes)

The first five arms are the **core**: they run on the short story, where a
reply costs few tokens. `base` alone carries the long story; it is asked
once per probe, and it is the arm to drop when tokens are scarce.

Writing the commands back costs tokens: the converted form (F4) is almost
three times the words-only one. That is why the history question is asked
on the short story — and why `base` is also its control: about as many
tokens as F4, of the words-only kind.

444 replies per model (384 without `base`). Arms are asked one after the
other, so that consecutive requests share their long prefix and an endpoint
that caches prompts can reuse it.
"""
from . import probes

ARMS = {
    'short': {'form': 'F2', 'length': 'short', 'tail': 'O1', 'probes': 'all',  'samples': 2},
    'two':   {'form': 'F2', 'length': 'short', 'tail': 'O2', 'probes': 'talk', 'samples': 2},
    'F1':    {'form': 'F1', 'length': 'short', 'tail': 'O1', 'probes': 'act',  'samples': 2},
    'F3':    {'form': 'F3', 'length': 'short', 'tail': 'O1', 'probes': 'act',  'samples': 2},
    'F4':    {'form': 'F4', 'length': 'short', 'tail': 'O1', 'probes': 'act',  'samples': 2},
    'base':  {'form': 'F2', 'length': 'long',  'tail': 'O1', 'probes': 'all',  'samples': 1},
}
CORE = ['short', 'two', 'F1', 'F3', 'F4']
ORDER = CORE + ['base']
COMPARISONS = [
    # (name, arm A, arm B, probe subset)
    ('commands in the past', 'short', 'F1', 'act'),
    ('native over a text past', 'short', 'F3', 'act'),
    ('native, converted past', 'short', 'F4', 'act'),
    ('obligations', 'short', 'two', 'talk'),
    ('length', 'short', 'base', 'all'),
]


def expand(names):
    """'core' and 'all' are shorthands; anything else must be an arm."""
    out = []
    for n in names:
        for a in (CORE if n == 'core' else ORDER if n == 'all' else [n]):
            if a not in ARMS:
                raise ValueError(f'unknown arm: {a}')
            if a not in out:
                out.append(a)
    return out


def plan(arms=None, samples=None, limit=None, only=None):
    """Every (arm, probe, sample) to ask: arm by arm, and within an arm probe by probe.

    `only` ('act' or 'talk') keeps, within each arm, the probes of that kind.
    """
    cells = []
    for a in expand(arms or ORDER):
        spec = ARMS[a]
        for p in probes.subset(spec['probes']):
            if only and p not in probes.subset(only):
                continue
            for s in range(samples or spec['samples']):
                cells.append((a, p['id'], s))
    return cells[:limit] if limit else cells
