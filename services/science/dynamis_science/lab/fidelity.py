"""Split two-sample control variate using an independently calibrated scalar slope."""
import math

import numpy as np
from scipy.stats import t

from .response import Refusal


def split_reference(s, r):
    from .analyse import _done
    from .planning import _table

    levels = ("oldest_refinement", "refinement_factor", "minimum_order", "maximum_order")
    specified = [getattr(r, k) is not None for k in levels]
    if any(specified) and not all(specified):
        raise Refusal("Give the oldest refinement, spacing factor and both expected order limits together.")
    audit = all(specified)
    if audit and r.minimum_order >= r.maximum_order:
        raise Refusal("The maximum order must exceed the minimum.")
    if len(r.inputs) != 1 or any(v is None or (isinstance(v,str) and not v.strip())
                                 for k,v in r.model_dump().items() if k not in levels):
        raise Refusal("For a fine reference use one input, a partition, prior refinement, quantity, frame, protocol, "
                      "both method revisions, error limits and costs.")
    if r.coarse_method_revision.strip() == r.fine_method_revision.strip():
        raise Refusal("Distinguish the coarse and fine method revisions.")
    key = r.inputs[0]
    part = s.category(r.reference_partition,3)
    prior = s.number(r.previous_refinement)
    names = [key,part,prior,r.cheap,r.accurate]
    unit, axis = (s.columns[c]["unit"] for c in (r.cheap,key))
    if not unit or not axis or s.columns[prior]["unit"] != unit or len(set(names)) != len(names):
        raise Refusal("Use distinct fields with physical input units and one output unit for all resolutions.")
    if audit:
        oldest = s.number(r.oldest_refinement)
        if oldest in names or s.columns[oldest]["unit"] != unit:
            raise Refusal("Use a distinct oldest refinement with the same output unit.")
        names.append(oldest)
    data = s.frame.select(names)
    if len(data) > 100000 or data[key].n_unique() != len(data):
        raise Refusal("Use up to 100,000 distinct input settings with no repeats across partitions.")
    if set(data[part].to_list()) != {"calibrate","confirm","target"}:
        raise Refusal("Use calibrate, confirm and target partition labels.")
    group = data[part].to_numpy()
    cal, check, target = [group == v for v in ("calibrate","confirm","target")]
    for c in names:
        expected = target if c in (prior,r.accurate,r.oldest_refinement) else False
        if np.any(data[c].is_null().to_numpy() != expected):
            raise Refusal("Supply paired fine and prior runs only on calibration and confirmation rows.")
    n, m, k = map(int,(check.sum(),target.sum(),cal.sum()))
    if min(n,m,k) < 10:
        raise Refusal("Supply at least ten independent settings in each partition.")
    z,x,y,old = [data[c].to_numpy().astype(float) for c in (key,r.cheap,r.accurate,prior)]
    if not all(np.isfinite(v).all() for v in (z,x,y[~target],old[~target])):
        raise Refusal("All supplied readings must be finite.")
    if len(np.unique(z)) != len(z):
        raise Refusal("Input settings collide at worker precision.")
    lo, hi = z[cal].min(), z[cal].max()
    if (z.min() < lo or z.max() > hi or x.min() < x[cal].min() or x.max() > x[cal].max()):
        raise Refusal("Outside the calibration range. Obtain fine runs at unsupported settings.")
    change = np.abs(y[~target]-old[~target])
    if change.max() > r.reference_uncertainty_bound:
        raise Refusal("Refinement changes exceed the supplied uncertainty bound. Review convergence.")
    if audit:
        first = data[oldest].to_numpy().astype(float)[~target]
        previous, finest = old[~target], y[~target]
        coarse_step, fine_step = previous-first, finest-previous
        resolution = 32*np.finfo(float).eps*np.maximum.reduce([abs(first),abs(previous),abs(finest)])
        if (not np.isfinite([first,coarse_step,fine_step]).all() or np.any(abs(fine_step)<=resolution)
                or np.any(abs(coarse_step)<=abs(fine_step)) or np.any(np.sign(coarse_step)!=np.sign(fine_step))):
            raise Refusal("Require finite, resolved, shrinking changes in the same direction across refinements.")
        ratio = coarse_step/fine_step
        order = np.log(ratio)/math.log(r.refinement_factor)
        if not np.isfinite(order).all() or order.min()<r.minimum_order or order.max()>r.maximum_order:
            raise Refusal("The observed refinement order is outside the prespecified interval.")
        remaining = change/(ratio-1)
        if not np.isfinite(remaining).all() or remaining.max()>r.reference_uncertainty_bound:
            raise Refusal("The inferred residual discretization error exceeds the declared uncertainty bound.")
    a, b = x[cal], y[cal]
    centred = a-a.mean()
    if np.ptp(a) <= np.finfo(float).eps*max(1.,np.max(abs(a)))*32:
        raise Refusal("Insufficient coarse variation for calibration.")
    slope = float((centred @ (b-b.mean())) / (centred @ centred))
    intercept = float(b.mean()-slope*a.mean())
    predicted = intercept+slope*x[check]
    error = y[check]-predicted
    # Confirmation residuals and target inputs are independent conditional on calibration.
    estimate = float(predicted.mean()+error.mean()+slope*(x[target].mean()-x[check].mean()))
    terms = np.array([error.var(ddof=1)/n, slope**2*x[target].var(ddof=1)/m])
    cost = len(z)*r.coarse_cost_seconds+(k+n)*r.fine_cost_seconds
    direct = m*r.fine_cost_seconds
    if not np.isfinite([slope,intercept,estimate,*terms,cost,direct,*error]).all() or terms.sum() <= 0:
        raise Refusal("Zero or nonfinite simulation variance or cost.")
    se = math.sqrt(terms.sum())
    df = 1/float(np.sum((terms/terms.sum())**2/[n-1,m-1]))
    half = float(t.ppf(.975,df)*se)
    worst = float(np.abs(error).max()+r.reference_uncertainty_bound)
    ok = worst <= r.discrepancy_limit
    tables = [
        _table(f"Confirmation ({unit})", [f"Input ({axis})","Fine","Calibrated coarse","Signed error"],
               sorted([list(map(float,row)) for row in zip(z[check],y[check],predicted,error)])),
        _table("Calibration", ["Slope","Intercept","Input low","Input high","Coarse low","Coarse high"],
               [[slope,intercept,float(lo),float(hi),float(a.min()),float(a.max())]]),
        _table(f"Discrepancy ({unit})", ["Maximum refinement change","Confirmation RMSE","Worst plus bound","Limit"],
               [[float(change.max()),float(np.sqrt(np.mean(error**2))),worst,r.discrepancy_limit]]),
        _table("Declared costs", ["Coarse runs","Fine runs","Combined seconds","Target fine seconds","Cost ratio"],
               [[len(z),k+n,cost,direct,direct/cost]]),
        _table("Common physical definition", ["Quantity","Frame","Protocol","Coarse revision","Fine revision"],
               [[r.physical_quantity,r.coordinate_frame,r.load_protocol,r.coarse_method_revision,r.fine_method_revision]])]
    if ok:
        tables.append(_table(f"Fine-model mean ({unit})",["Quantity","Estimate","MCSE","df","Low 95%","High 95%"],
                             [[r.physical_quantity,estimate,se,df,estimate-half,estimate+half]]))
    if audit:
        equivalent = float(y[check].var(ddof=1)/se**2)
        matched = equivalent*r.fine_cost_seconds
        if not np.isfinite([equivalent,matched,matched/cost]).all() or equivalent < 2:
            raise Refusal("An equivalent fine-run sample size cannot be estimated from these confirmation runs.")
        tables.extend([
            _table("Three matched refinements", [f"Input ({axis})", "Observed order", f"Estimated error ({unit})"],
                   sorted([list(map(float,row)) for row in zip(z[~target],order,remaining)])),
            _table("Equal estimated Monte Carlo variance",
                   ["Equivalent fine runs","Fine seconds","Combined seconds","Estimated cost ratio"],
                   [[equivalent,matched,cost,matched/cost]])])
    reading = (f"Estimated fine-model mean {estimate:.4g} {unit} within the checked input range."
               if ok else "Confirmation exceeded the error limit. Estimate withheld. Use fine runs instead.")
    return _done(reading,tables,0,[
        "The approximate Welch interval describes Monte Carlo sampling only, conditional on calibration. "
        "It excludes model bias, reference uncertainty and selection after seeing confirmation.",
        ("Order assumes constant spacing ratios and a single leading power of spacing. Shared bias is invisible. "
         "Equal-variance cost uses the estimated fine variance and includes all three reference levels."
         if audit else "The refinement change checks consistency only. It cannot establish numerical convergence."),
        "Costs include all paired runs and assume the fine cost includes refinement. Precision may differ.",
        "Inputs must be independently drawn in confirmation and target sets from the same distribution. "
        "Observed ranges do not establish physical validity between settings."],
        model_version="split-fidelity/2" if audit else "split-fidelity/1", reference_check_passed=ok)
