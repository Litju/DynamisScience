"""Executable JSON Schema fragments. Cross-field design checks stay in kernels."""
NUM = {"type": "number"}
INT = {"type": "integer", "minimum": -(2**53 - 1), "maximum": 2**53 - 1}
TEXT = {"type": "string", "pattern": r"\S"}
BOOL = {"type": "boolean"}
NULL = {"type": "null"}
ID = {"anyOf": [TEXT, INT]}
PROB = NUM | {"minimum": 0, "maximum": 1}


def array(items, minimum=1, **limits):
    return dict(type="array", items=items, minItems=minimum, **limits)


def obj(fields, optional=()):
    return dict(type="object", properties=fields, required=[k for k in fields if k not in optional],
                additionalProperties=False)


def nullable(schema):
    return {"anyOf": [schema, NULL]}


PAIR = array(NUM, 2, maxItems=2)
RUN = obj(dict(design_id=TEXT, model_revision=TEXT, replicate_id=TEXT, seed=nullable(INT),
               value=nullable(NUM), sampling={"enum": ["iid", "fixed", "dependent"]},
               status={"enum": ["ok", "failed"]}), ("sampling", "status"))
LEVEL = obj(dict(step=NUM | {"exclusiveMinimum": 0}, value=NUM, event=TEXT, model_revision=TEXT))


def argument(identity, name):
    if identity.startswith("agreement.") and name in (
            "reference", "candidate", "performed", "target", "pair_ids", "candidate_ids", "subjects"):
        minimum = {"agreement.prescription": 5, "agreement.heteroscedasticity": 4,
                   "agreement.limits.repeated": 4}.get(identity, 3)
        maximum = 1000 if identity in ("agreement.passing_bablok", "agreement.limits.repeated") else 200000
        if name.endswith("_ids"):
            return array(ID, minimum, maxItems=maximum, uniqueItems=True)
        return array(ID if name == "subjects" else NUM, minimum, maxItems=maximum)
    if name == "values":
        if identity == "reliability.log_error":
            return array(array(NUM | {"exclusiveMinimum": 0}, 2, maxItems=2), 3, maxItems=100000)
        if identity == "descriptive.cv.positive_values":
            return array(NUM | {"exclusiveMinimum": 0}, 2, maxItems=200000)
        if identity.startswith("reliability."):
            return array(array(NUM, 3 if identity.endswith("training_share") else 2),
                         4 if identity.endswith("training_share") else 3, maxItems=200000)
        if identity == "contrast.repeated":
            return array(array(nullable(NUM), 2, maxItems=12), 3, maxItems=200000)
        if identity in ("contrast.independent", "descriptive.sample"):
            return array(nullable(NUM), 6 if identity == "contrast.independent" else 1, maxItems=200000)
        if identity.startswith("trend."):
            return array(NUM, 4 if identity.endswith("ols") else 2, maxItems=1000)
        minimum = {"descriptive.quantile.type7": 1, "change.personal_variation": 3, "descriptive.mean_interval": 3}
        return array(NUM, minimum.get(identity, 2), maxItems=200000)
    if name in ("occasion_ids", "rater_ids"):
        return array(ID, 2, maxItems=200000)
    if name == "subjects":
        return array(ID, 6 if identity == "contrast.independent" else 3, maxItems=200000)
    if name == "times" and identity.startswith("trend."):
        return array(NUM, 4 if identity.endswith("ols") else 2, maxItems=1000)
    if name in ("means", "coefficients"):
        return array(NUM, maxItems=32)
    if name == "measurement_variances":
        return array(NUM | {"minimum": 0}, 3, maxItems=200000)
    if name in ("reference", "times", "first", "second", "changes"):
        return array(NUM, 1 if name == "reference" else 3 if name == "changes" else 2,
                     maxItems=200000)
    if name in ("before", "after"):
        return array(nullable(NUM), 3, maxItems=200000)
    if name in ("groups", "conditions", "family"):
        minimum, maximum = {"family": (0, 10000), "conditions": (2, 12), "groups": (6, 200000)}[name]
        return array(TEXT, minimum, maxItems=maximum, uniqueItems=name != "groups")
    if name == "ratio_scale":
        return {"const": True}
    if name in ("interval", "additive", "omit_missing", "higher_is_better"):
        return BOOL
    if name in ("runs", "left", "right"):
        return array(RUN, maxItems=100000)
    if name in ("covariance", "jacobian"):
        return array(array(NUM, maxItems=32), maxItems=32)
    if name.endswith(("_scope", "_unit")) or name == "scope":
        return TEXT
    if name in ("confidence", "level"):
        return NUM | {"exclusiveMinimum": 0, "exclusiveMaximum": 1}
    if name in ("second_sem", "between_sd", "sesoi"):
        return nullable(NUM | {"minimum": 0})
    if name in ("sem", "measurement_variance", "prior_variance"):
        return NUM | {"minimum": 0}
    if name in ("grand_mean", "variance_ratio", "maximum_gap", "half_width", "expected_sd"):
        return NUM | {"exclusiveMinimum": 0}
    return dict(function={"description": "Trusted Python callable only", "not": {}},
                bounds=array(PAIR, maxItems=32), levels=array(LEVEL, 3, maxItems=3),
                weighting={"enum": ["pair", "subject"]}, model={"enum": ["agreement", "consistency", "one_way"]},
                design={"enum": ["inter", "intra"]}, probability=PROB, quantiles=array(PROB, maxItems=32, uniqueItems=True),
                p_values=array(PROB, 0, maxItems=10000), coefficient=NUM | {"minimum": -1, "maximum": 1},
                n=INT | {"minimum": 8 if "spearman" in identity else 5}, seed=INT,
                draws=INT | {"minimum": 2, "maximum": 100000}, maximum=INT | {"minimum": 2, "maximum": 100000}).get(name, NUM)


def fields(names, **overrides):
    return obj({k: overrides.get(k, NUM) for k in names.split()})


EFFECT = fields("n df difference ci p signed_rank_p difference_sd rms_sd correction g_difference g_difference_ci g_rms g_rms_ci",
                n=INT, ci=PAIR, p=PROB, signed_rank_p=PROB, g_difference_ci=nullable(PAIR),
                g_rms=nullable(NUM), g_rms_ci=nullable(PAIR))
EFFECT.update({"if": {"properties": {"n": {"maximum": 11}}}, "then": {"properties": {"g_rms_ci": NULL}}})
SUMMARY = obj(dict(design_id=TEXT, model_revision=TEXT, sampling=TEXT, count=INT, successful=INT,
                   failed_replicates=array(TEXT, 0), mean=nullable(NUM), sd=nullable(NUM), quantiles=array(PAIR, 0),
                   mcse=nullable(NUM), mean_interval=nullable(PAIR), interval_reason=nullable(TEXT)))
TEST = fields("statistic df p", p=PROB)
GROUP = fields("groups n difference df ci p g_pooled g_pooled_ci rank_p games_howell_p games_howell_ci",
               groups=array(TEXT, 2, maxItems=2), n=array(INT, 2, maxItems=2), ci=PAIR, p=PROB,
               rank_p=PROB, g_pooled_ci=PAIR, games_howell_ci=nullable(PAIR), games_howell_p=nullable(PROB))


def result(identity, outputs):
    if not outputs:
        if identity == "multiplicity.holm":
            return array(PROB, 0, maxItems=10000)
        if identity == "uncertainty.linear":
            return array(array(NUM))
        return PAIR if identity.endswith("_interval") else NUM
    if identity == "simulation.ensemble":
        return SUMMARY
    types = {}
    for keys, schema in [
        ("version unit candidate_unit reference_unit scope model design error_interval_measure weighting direction effect_intervals intervals event model_revision left_design right_design", TEXT),
        ("exceeds_noise negative_component ties", BOOL), ("exceeds_practical", nullable(BOOL)),
        ("n k people count subjects slope_count shift replicates draws seed excluded", INT),
        ("mean first total", array(NUM) if identity in ("simulation.additive_sobol", "uncertainty.normal_mc") else NUM),
        ("errors differences", array(NUM)), ("limits ratio_limits quartiles descriptive_limits change_interval ci", PAIR),
        ("interval error_interval slope_interval g_difference_ci g_rms_ci", nullable(PAIR)),
        ("g_rms typical_error z robust_z t_score kendall_tau_b magnitude_error_correlation rank_association limit_se_core sesoi swc", nullable(NUM)),
        ("rater_ids occasion_ids", array(ID)), ("conditions groups family rank_family", array(TEXT)),
        ("rank_holm p_holm", array(PROB)), ("p signed_rank_p", PROB)
    ]:
        types.update(dict.fromkeys(keys.split(), schema))
    if identity in ("descriptive.mean_interval", "trend.ols"):
        types["interval"] = PAIR
    if identity == "descriptive.sample":
        types.update(dict.fromkeys("total variance sd".split(), nullable(NUM)))
    if identity.startswith("reliability."):
        types.update(df=nullable(PAIR), confidence=nullable(NUM), ms_occasion=nullable(NUM))
        if identity.endswith(".point"):
            types.update(interval=NULL, df=NULL, confidence=NULL, error_interval=NULL)
    if identity.startswith("contrast."):
        types.update(subjects=array(ID), excluded=array(ID, 0))
    if identity == "contrast.independent":
        types.update(pairs=array(GROUP), omnibus=nullable(obj(dict(welch=fields("statistic df p", df=PAIR, p=PROB), kruskal=TEST))))
    if identity == "contrast.repeated":
        types.update(pairs=array(obj(EFFECT["properties"] | {"conditions": array(TEXT, 2, maxItems=2)}) |
                                 {"if": EFFECT["if"], "then": EFFECT["then"]}),
                     omnibus=nullable(obj(dict(gg=fields("statistic df p epsilon", df=PAIR, p=PROB), friedman=TEST))))
    if identity == "simulation.paired_designs":
        types.update(summary=SUMMARY, pairs=array(dict(type="array", minItems=3, maxItems=3,
                                                       prefixItems=[TEXT, nullable(INT), nullable(NUM)])))
    if identity == "change.shrink_empirical":
        types["estimates"] = array(fields("scope unshrunk shrunk weight measurement_variance prior_mean prior_variance", scope=TEXT))
    if identity == "uncertainty.normal_mc":
        types.update(covariance=array(array(NUM)), quantiles=array(dict(type="array", minItems=2, maxItems=2, prefixItems=[PROB, array(NUM)])))
    schema = fields(outputs, **types)
    if "icc" in schema["properties"]:
        schema["if"] = {"properties": {"model": {"const": "agreement"}, "k": {"const": 2}}}
        schema["then"] = {"properties": {"interval": NULL, "df": NULL}}
    if identity == "contrast.paired":
        schema.update({"if": {"properties": {"n": {"maximum": 11}}},
                       "then": {"properties": {"g_rms_ci": NULL}}})
    return schema
