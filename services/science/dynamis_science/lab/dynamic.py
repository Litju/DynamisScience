"""Scalar stationary Ornstein-Uhlenbeck reference twin. Known coefficients, no fitting."""
from dataclasses import asdict
from math import exp

from .observations import CHANNELS, as_of, finite


def transition(mean, variance, days):
    a = exp(-days/5)
    return a*mean, a*a*variance + (1-a*a)


def state(mean, variance):
    radius = 1.95996398454 * variance**.5
    return dict(mean=mean, variance=variance, low=mean-radius, high=mean+radius)


def filter_twin(records, person, cutoff, *, horizon=1., channels=("force", "velocity")):
    if not finite(horizon) or not 0 <= horizon <= 7 or not channels or set(channels)-CHANNELS.keys():
        raise ValueError("Unsupported forecast horizon or observation model.")
    history = []
    mean, var, last = 0., 1., 0.
    for r in as_of(records, person, cutoff):
        if r.modality not in channels:
            continue
        mean, var = transition(mean, var, r.event-last)
        _, baseline, h, sd = CHANNELS[r.modality]
        innovation = r.value - (baseline + h*mean)
        total = h*h*var + sd**2
        prior = state(mean, var)
        mean += var*h*innovation/total
        var *= sd**2/total
        history.append(dict(sample=asdict(r), prior=prior, filtered=state(mean, var),
                            standardized_residual=innovation/total**.5))
        last = r.event
    if not history or cutoff-last > 3:
        raise ValueError("No recent eligible measurement within three days.")
    now = transition(mean, var, cutoff-last)
    future, uncertainty = transition(*now, horizon)
    predictions = {}
    for name, (unit, baseline, h, sd) in CHANNELS.items():
        predictions[name] = dict(unit=unit, **state(baseline+h*future, h*h*uncertainty+sd**2))
    return dict(model="synthetic-ou/1", cutoff=cutoff, horizon=horizon, history=history,
                latent=state(*now), forecast=predictions, channels=list(channels),
                limits="Known parameters and independent measurement errors. No causal or readiness interpretation.")
