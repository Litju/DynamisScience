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


def innovation_check(history):
    """Prior predictive check for a fixed Gaussian filter and fixed observation schedule."""
    from math import fsum
    from statistics import NormalDist, fmean
    from scipy.stats import chi2

    z = [row[4] for row in history]
    if len(z) < 8 or not all(map(finite, z)):
        raise ValueError("Require eight finite standardized innovations.")
    nis = fsum(x*x for x in z)
    low, high = map(float, chi2.interval(.99, len(z)))
    centre = fmean(z)
    spread = fsum((x-centre)**2 for x in z)
    lag = (fsum((x-centre)*(y-centre) for x,y in zip(z,z[1:]))/spread if spread else None)
    return dict(n=len(z), nis=nis, low=low, high=high, compatible=low <= nis <= high,
                lag_one=lag, pit=[NormalDist().cdf(x) for x in z])


def exposure_filter(records, cutoff, decay_days, slope_sd, tick=lambda _: None):
    """Augmented Gaussian state [latent deviation, constant exposure coefficient].

    Each normalized dose is applied after that day's measurements. Missing doses
    are unknown, including rest days. Each channel is expressed in latent units.
    """
    import numpy as np
    if not 8 <= cutoff <= 3650 or not .5 <= decay_days <= 90 or not .01 <= slope_sd <= 10:
        raise ValueError("Unsupported time range or prior.")
    observed, exposure, seen = [], {}, set()
    for event, known, channel, value, noise in records:
        if not finite(known):
            raise ValueError("Require knowledge time.")
        if known > cutoff:
            continue
        if (not finite(event) or not 0 <= event <= known or not finite(value)
                or channel not in ("force","velocity","dose")):
            raise ValueError("Check observed values and chronological ordering.")
        if (event, channel) in seen:
            raise ValueError("Resolve duplicate event and modality.")
        seen.add((event, channel))
        if channel == "dose":
            if int(event) != event or not 0 <= value <= 10:
                raise ValueError("Require normalized daily doses from zero to ten.")
            exposure[event] = value
        elif finite(noise) and .001 <= noise <= 100:
            observed.append((event, channel, known, value, noise))
        else:
            raise ValueError("Require a positive known measurement error for each channel.")
    if any(day not in exposure for day in range(cutoff)):
        raise ValueError("Missing daily exposure. Record rest explicitly as zero.")
    if len(set(exposure[d] for d in range(cutoff))) < 2:
        raise ValueError("Varying exposure is required to distinguish the dose response.")
    if len(observed) < 8 or len(observed) > 5000 or max(row[0] for row in observed) < cutoff-3:
        raise ValueError("Require 8 to 5000 observations and a measurement in the last three days.")
    mean = np.zeros(2)
    covariance = np.diag([1., slope_sd**2])
    last, history = 0., []
    def advance(event, dose):
        nonlocal mean, covariance, last
        a = exp(-(event-last)/decay_days)
        transition = np.array([[a,dose],[0.,1.]])
        mean = transition @ mean
        covariance = transition @ covariance @ transition.T + np.diag([1-a*a,0.])
        last = event

    agenda = [(event,0,channel,known,value,noise) for event,channel,known,value,noise in observed]
    agenda.extend((day,1,"dose",None,exposure[day],None) for day in range(cutoff))
    for i,(event,is_dose,channel,known,value,noise) in enumerate(sorted(agenda)):
        if i % 32 == 0:
            tick(i/len(agenda))
        advance(event, value if is_dose else 0.)
        if is_dose:
            continue
        variance = covariance[0,0] + noise**2
        innovation = value - mean[0]
        gain = covariance[:,0]/variance
        mean += gain*innovation
        # Joseph form keeps the covariance positive under small measurement noise.
        residual = np.eye(2) - np.outer(gain,[1.,0.])
        covariance = residual @ covariance @ residual.T + noise**2*np.outer(gain,gain)
        history.append([event, known, channel, value, float(innovation/variance**.5),
                        float(mean[0]), float(covariance[0,0]**.5)])
    advance(cutoff,0.)
    if covariance[1,1] > .8*slope_sd**2 or not np.isfinite(covariance).all():
        raise ValueError("Insufficient information to separate the coefficient from its prior.")
    tick(1.)
    return dict(latent=state(float(mean[0]),float(covariance[0,0])),
                coefficient=state(float(mean[1]),float(covariance[1,1])),
                covariance=float(covariance[0,1]), history=history,
                contraction=float(1-covariance[1,1]/slope_sd**2))
