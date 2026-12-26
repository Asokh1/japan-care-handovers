import numpy as np


def lift(labels: np.ndarray, scores: np.ndarray, share: float, seed: int = 0) -> float:
    # Ties are broken at random, so an uninformative score gets a lift near 1.
    order = np.lexsort((np.random.default_rng(seed).random(len(scores)), -scores))
    top = order[: max(1, int(len(scores) * share))]
    return float(labels[top].mean() / labels.mean())


def in_top(labels: np.ndarray, scores: np.ndarray, share: float, seed: int = 0) -> np.ndarray:
    # For each positive: is it among the top share?
    order = np.lexsort((np.random.default_rng(seed).random(len(scores)), -scores))
    top = np.zeros(len(scores), bool)
    top[order[: max(1, int(len(scores) * share))]] = True
    return top[labels == 1]


def pooled_change(new: np.ndarray, old: np.ndarray, share: float, rounds=2000, seed=0):
    # Change in lift, with a 95% bootstrap interval, from in_top results of several years.
    gain = (new.astype(int) - old.astype(int)) / share
    rng = np.random.default_rng(seed)
    means = [gain[rng.integers(0, len(gain), len(gain))].mean() for _ in range(rounds)]
    return float(gain.mean()), *(float(x) for x in np.percentile(means, [2.5, 97.5]))
