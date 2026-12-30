import math

import pytest

from dynamis_stats.research import provider


def test_independent_precision_and_density():
    pool = provider("research.synthesis", "known-tau/v1", "kg")
    result = pool([("A", 0, 1), ("B", 10, 2)])
    assert result["estimate"] == 2 and result["residual_q"] == 20
    assert result["se"] == pytest.approx(math.sqrt(.8))
    with pytest.raises(ValueError):
        pool([("A", 0, 1), ("A", 2, 1)])
    score = provider("research.logscore", "normal/v1", "kg")
    assert score(0, 0, 1) == pytest.approx(.9189385332046727)
    with pytest.raises(ValueError):
        score(0, 0, 0)
    with pytest.raises(ValueError):
        provider("research.synthesis", "estimated-tau", "kg")
