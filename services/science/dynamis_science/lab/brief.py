"""A research brief: a question, the stored results that bear on it, and what a person concludes. Once written it does not change.

The brief copies each result's own words, status and cautions, so what a reader sees is what was computed. Only the conclusion, the alternatives and
the next step are written by a person, and they are marked as such.
"""
from __future__ import annotations

from typing import Annotated

from pydantic import Field, model_validator

from .response import Refusal
from .sheets import Name
from .squad import Request

VERSION = "brief@1.0.0"
Text = Annotated[str, Field(max_length=3000)]
# what kind of statement a stored result is; the order is the order of the brief
KINDS = {"analyse_experiment": "Experiment", "register_experiment": "Plan of an experiment", "analyse": "Seen in the records", "fit_model": "Model", "twin": "Model", "pool": "Model",
         "project_model": "What the model expects", "search_plans": "What the model expects", "simulation": "What the model expects", "sweep": "What the model expects", "stress": "What the model expects", "sensitivity": "What the model expects"}


class WriteBrief(Request):
    """Put stored results together to answer one question, with your conclusion beside them. A brief is not changed afterwards; a new version is a new brief."""
    title: Name
    question: Annotated[str, Field(min_length=5, max_length=500)]
    results: Annotated[list[str], Field(min_length=1, max_length=20)]
    conclusion: Annotated[Text, Field(min_length=5)]
    alternatives: Text = ""        # other explanations of the same results
    next_step: Text = ""

    @model_validator(mode="after")
    def _once(self):
        if len(set(self.results)) < len(self.results):
            raise ValueError("name every result once")
        return self


def write(r: WriteBrief, found: list[tuple[str, str, dict]]) -> dict:
    """found: (digest, kind, body) of each result."""
    rows, cautions, origins = [], [], []
    for digest, kind, body in found:
        if kind not in KINDS:
            raise Refusal(f"{digest[:12]} is a {kind.replace('_', ' ')}. A brief holds results, models and experiments.")
        words = body.get("reading") or f"{body.get('metric', 'Result')} of {body.get('athlete', 'a squad')}: {body.get('status', 'no status')}"
        rows.append([KINDS[kind], words, body["origin"].capitalize(), body.get("status", "–"), digest[:12]])
        origins.append(body["origin"])
        own = [*body.get("cautions", []), *(x["message"] for x in body.get("limits", []))]
        cautions += [c for c in own if c not in cautions]
    order = list(dict.fromkeys(KINDS.values()))
    rows.sort(key=lambda q: order.index(q[0]))
    kinds = {q[0] for q in rows}
    evidence = set(origins) - {"DESIGN"}
    origin = "DESIGN" if not evidence else next(iter(evidence)) if len(evidence) == 1 else "MIXED"
    if "MIXED" in evidence or "SYNTHETIC" in evidence:
        cautions.insert(0, "Some of this rests on synthetic data. It shows how the method works, not how people respond.")
    if "Experiment" not in kinds or not any(k == "analyse_experiment" and b.get("kept") for _, k, b in found):
        cautions.insert(0, "There is no experiment with verified conduct here, so this evidence does not show that one thing causes another.")
    return dict(reading=r.conclusion, question=r.question, alternatives=r.alternatives, next_step=r.next_step, tables=[dict(title="What it rests on", head=["Kind", "Result", "Origin", "Status", "Record"], rows=rows)], cautions=cautions, checks=[], left_out=0,
                origin=origin, figure=None)
