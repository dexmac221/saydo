"""The three statistics the report uses, with no dependency.

Counts here are small (tens of replies), so everything is exact or an
interval that behaves at the edges: Wilson for a share, the exact sign test
for arms paired by probe, exact McNemar for replies paired in order.
"""
from math import comb, sqrt


def wilson(k, n, z=1.959964):
    """(share, low, high) of a 95% Wilson interval for k of n."""
    if n <= 0:
        return (0.0, 0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (p, max(0.0, centre - half), min(1.0, centre + half))


def binomial_two_sided(k, n):
    """Exact two-sided p for k successes of n at p = 1/2."""
    if n <= 0:
        return 1.0
    k = min(k, n - k)
    tail = sum(comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def sign_test(pairs):
    """Units (probes) where A > B, where A < B, and the exact two-sided p; ties are dropped."""
    more = sum(1 for a, b in pairs if a > b)
    less = sum(1 for a, b in pairs if a < b)
    return more, less, binomial_two_sided(min(more, less), more + less)


def mcnemar(only_a, only_b):
    """Exact McNemar on the discordant pairs."""
    return binomial_two_sided(min(only_a, only_b), only_a + only_b)
