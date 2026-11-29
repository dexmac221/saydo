"""The agreement measure of the outside reading."""
from saydo.outside import kappa


def test_full_agreement_is_one():
    assert kappa([('a', 'a'), ('n', 'n'), ('d', 'd')]) == 1


def test_agreement_no_better_than_chance_is_zero():
    # each reader says 'a' half the time, independently
    assert abs(kappa([('a', 'a'), ('a', 'n'), ('n', 'a'), ('n', 'n')])) < 1e-9


def test_a_known_value():
    # 20 pairs: 9 a/a, 1 a/n, 2 n/a, 8 n/n -> po 0.85, pe 0.5, kappa 0.70
    pairs = [('a', 'a')] * 9 + [('a', 'n')] + [('n', 'a')] * 2 + [('n', 'n')] * 8
    assert abs(kappa(pairs) - 0.70) < 1e-9
