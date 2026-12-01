"""Weighted, replayable chance for contests (user decision, 1 December 2026).

One draw per contest, derived from the world's state digest, the request id and a
label, so a replay or retry of the same request gives the same result and nobody
can reroll. Odds come from published rules (condition, skill, size, reach,
equipment, position, surprise); this module only draws and compares.
"""
import hashlib

SCALE = 10_000  # draws and odds are in hundredths of a percent


def draw(state_digest, request_id, label):
    """A whole number in [0, 10000), fixed for this state, request and label."""
    assert isinstance(state_digest, str) and state_digest
    assert isinstance(request_id, str) and request_id and isinstance(label, str) and label
    data = f'{state_digest}\x00{request_id}\x00{label}'.encode()
    return int.from_bytes(hashlib.sha256(data).digest()[:8], 'big') % SCALE


def succeeds(odds, value):
    """True when a draw falls under the odds (hundredths of a percent, 0..10000)."""
    assert type(odds) is int and 0 <= odds <= SCALE and type(value) is int and 0 <= value < SCALE
    return value < odds


def pick(weighted, value):
    """Choose an outcome from [(outcome, weight), ...] with a draw."""
    total = sum(w for _, w in weighted)
    assert total > 0 and all(type(w) is int and w >= 0 for _, w in weighted)
    point = value * total // SCALE
    for outcome, weight in weighted:
        if point < weight:
            return outcome
        point -= weight
    return weighted[-1][0]


def clamp_odds(odds, low=500, high=9500):
    """Keep contest odds away from certainty unless a rule says otherwise (5%..95%)."""
    return max(low, min(high, odds))
