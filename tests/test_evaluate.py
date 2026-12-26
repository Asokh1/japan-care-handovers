import numpy as np
import pytest

from jpsucc import evaluate


def test_lift():
    labels = np.zeros(10_000)
    labels[:100] = 1
    assert evaluate.lift(labels, labels, 0.01) == pytest.approx(100)
    assert evaluate.in_top(labels, labels, 0.01).all()
    # A score that says nothing finds about its share.
    assert evaluate.in_top(labels, np.zeros(10_000), 0.5).mean() == pytest.approx(0.5, abs=0.15)
