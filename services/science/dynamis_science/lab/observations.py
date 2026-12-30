"""Synthetic vertical force and velocity fixture. Days from UTC study origin."""
from dataclasses import dataclass
from math import exp, fsum, sin, pi
from random import Random

from dynamis_stats.research import finite

# unit, intercept, response to one latent unit, measurement SD
CHANNELS = {"force": ("N", 600., 20., 10.), "velocity": ("m/s", 1., .1, .08)}
REVISION = "synthetic-bench/1"


@dataclass(frozen=True)
class Sample:
    person: str
    event: float
    known: float
    modality: str
    unit: str
    value: float
    revision: str = REVISION
    frame: str = "vertical-up"
    origin: str = "SYNTHETIC"


def as_of(records, person, cutoff):
    if not finite(cutoff) or cutoff < 0 or len(records) > 10000 or not person.strip():
        raise ValueError("Invalid cutoff, participant or record budget.")
    eligible = {}
    for r in records:
        if not finite(r.known):
            raise ValueError("Missing knowledge time.")
        if r.person != person or r.known > cutoff:
            continue
        if (not finite(r.event) or not 0 <= r.event <= r.known or not finite(r.value)
                or r.origin != "SYNTHETIC" or r.frame != "vertical-up" or r.revision != REVISION
                or r.modality not in CHANNELS or CHANNELS[r.modality][0] != r.unit):
            raise ValueError("Ineligible measurement, timebase, frame, origin or unit.")
        key = r.event, r.modality
        if key in eligible:
            raise ValueError("Resolve duplicate trials before alignment.")
        eligible[key] = r
    return [eligible[k] for k in sorted(eligible)]


def impulse(seconds, newtons):
    """Signed vertical impulse, linear between physical samples. No gap filling."""
    if not 2 <= len(seconds) == len(newtons) <= 20000 or not all(map(finite, [*seconds, *newtons])):
        raise ValueError("Require aligned finite force and time samples.")
    gaps = [b-a for a, b in zip(seconds, seconds[1:])]
    if any(dt <= 0 or dt > .010000001 for dt in gaps):
        raise ValueError("Nonmonotone or gapped trace.")
    return fsum(dt*(a+b)/2 for dt, a, b in zip(gaps, newtons, newtons[1:]))


def fixture(seed, person="P00"):
    rng = Random(seed)
    state, last = rng.gauss(0, 1), 0
    records = []
    for day in range(29):
        for modality, offset, delay in [("force", 0, .5), ("velocity", .25, 1.)]:
            event = day+offset
            decay = exp(-(event-last)/5)
            state = decay*state + rng.gauss(0, (1-decay**2)**.5)
            last = event
            unit, base, slope, sd = CHANNELS[modality]
            records.append(Sample(person, event, event+delay, modality, unit, rng.gauss(base+slope*state, sd)))
    return records


def trace(peak):
    times = [i/500 for i in range(101)]
    forces = [peak*sin(pi*t/.2) for t in times]
    return dict(seconds=times, newtons=forces, impulse_ns=impulse(times, forces), origin="SIMULATED")
