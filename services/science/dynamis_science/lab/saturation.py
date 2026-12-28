"""Exact mixture over three shared saturating dose transformations for a new participant."""
from math import exp, fsum, log

from .dynamic import exposure_filter
from .observations import finite

SHAPES = (0., .25, 1.)


def compare(panel, target, cutoff, decay, person_sd, population_sd, tick=lambda _: None):
    from scipy.special import logsumexp, softmax
    from dynamis_stats.research import provider

    if (target not in panel or not 9 <= len(panel) <= 128 or not 8 <= cutoff <= 3650
            or not .5 <= decay <= 90 or not .01 <= person_sd <= 10 or not .01 <= population_sd <= 10
            or sum(map(len, panel.values())) > 100000):
        raise ValueError("Use 8 to 127 peers and supported days, calibration and prior scales.")
    peers, history, support, doses, held = {}, [], [], {}, {}
    for person in sorted(panel):
        rows = []
        for event, known, channel, value, noise in panel[person]:
            if not finite(known):
                raise ValueError("Require knowledge time.")
            if known > cutoff or (known == cutoff and person != target):
                continue
            if not finite(event) or not 0 <= event <= known or not finite(value):
                raise ValueError("Check chronology and measured values.")
            if channel == "dose":
                if known == cutoff:
                    continue
                if int(event) != event:
                    raise ValueError("Use integer exposure days.")
                if not 0 <= value <= 10:
                    raise ValueError("Daily exposure outside [0, 10].")
                if person == target:
                    if event in doses:
                        raise ValueError("Duplicate target exposure.")
                    doses[event] = value
                else:
                    support.append(value)
                    rows.append((event, known, channel, value, None))
            elif channel not in ("force", "velocity"):
                raise ValueError("Unknown channel.")
            elif person != target:
                if abs(value) > 100:
                    raise ValueError("Peer reading exceeds standardized numerical support.")
                rows.append((event, known, channel, value, noise))
                history.append(value)
            elif known == event == cutoff:
                if channel in held or not finite(noise) or not .001 <= noise <= 100 or abs(value) > 100:
                    raise ValueError("Use a single calibrated held-out observation per channel.")
                held[channel] = value, noise
        if person != target:
            peers[person] = rows
    if len(doses) != cutoff or not held:
        raise ValueError("Supply daily exposure known before cutoff and a target reading at cutoff.")
    if (len(set(support)) < 3 or min(doses.values()) < min(support)
            or max(doses.values()) > max(support)):
        raise ValueError("Use three or more peer dose levels and stay within their range.")

    # Peer marginal likelihood for a fixed population mean of zero, then integrate
    # the common mean exactly. Each prior on a peer slope has variance person_sd².
    score = provider("research.logscore", "normal/v1", "1")
    components = []
    variance = person_sd**2
    for index, k in enumerate(SHAPES):
        information, linear, losses = [], [], []
        for i, records in enumerate(peers.values()):
            transformed = [(t, known, channel, x/(1+k*x) if channel == "dose" else x, noise)
                           for t, known, channel, x, noise in records]
            coefficient = exposure_filter(transformed, cutoff, decay, person_sd,
                                          likelihood=lambda y, m, v: losses.append(score(y, m, v)))["coefficient"]
            information.append((variance-coefficient["variance"])/variance**2)
            linear.append(coefficient["mean"]/variance)
            tick((index+(i+1)/len(peers))/len(SHAPES))
        v = 1/(population_sd**-2+fsum(information))
        m = v*fsum(linear)
        if v > .8*population_sd**2:
            raise ValueError("Insufficient information about the population response.")
        evidence = -fsum(losses) + .5*(log(v/population_sd**2)+m*m/v)
        z = fsum(exp((d-cutoff)/decay)*doses[d]/(1+k*doses[d]) for d in range(cutoff))
        components.append([k, evidence, m, v, z*m, 1+z*z*(variance+v)])
    weights = softmax([c[1] for c in components]).tolist()
    mean = fsum(w*c[4] for w, c in zip(weights, components))
    latent = fsum(w*(c[5]+(c[4]-mean)**2) for w, c in zip(weights, components))
    if not all(finite(x) for row in components for x in row) or not finite(latent):
        raise ValueError("Unresolved mixture.")
    baseline = fsum(history)/len(history)
    scores = []
    for channel, (value, noise) in sorted(held.items()):
        losses = [score(value, c[4], c[5]+noise**2) for c in components]
        loss = -float(logsumexp([-x for x in losses], b=weights))
        for label, prediction, var, nll in (
            ("Mixture", mean, latent+noise**2, loss),
            ("Linear", components[0][4], components[0][5]+noise**2, losses[0]),
            ("Peer mean", baseline, None, None),
        ):
            scores.append([channel, label, value, prediction, var, (value-prediction)**2, nll])
    return [c+[w] for c, w in zip(components, weights)], scores

