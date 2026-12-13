#!/usr/bin/env python3
"""Minimal reproducible linear regression experiment (standard library only)."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path


def fit_ols(xs: list[float], ys: list[float]) -> tuple[float, float]:
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=False))
    den = sum((x - mx) ** 2 for x in xs)
    slope = num / den
    intercept = my - slope * mx
    return slope, intercept


def fit_huber_irls(
    xs: list[float], ys: list[float], delta: float = 1.35, steps: int = 30
) -> tuple[float, float]:
    slope, intercept = fit_ols(xs, ys)
    for _ in range(steps):
        weights = []
        for x, y in zip(xs, ys, strict=False):
            r = abs(y - (slope * x + intercept))
            weights.append(1.0 if r <= delta else delta / r)
        sw = sum(weights)
        mx = sum(w * x for w, x in zip(weights, xs, strict=False)) / sw
        my = sum(w * y for w, y in zip(weights, ys, strict=False)) / sw
        num = sum(w * (x - mx) * (y - my) for w, x, y in zip(weights, xs, ys, strict=False))
        den = sum(w * (x - mx) ** 2 for w, x in zip(weights, xs, strict=False))
        slope = num / den
        intercept = my - slope * mx
    return slope, intercept


def rmse(xs: list[float], ys: list[float], slope: float, intercept: float) -> float:
    return math.sqrt(
        sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys, strict=False)) / len(xs)
    )


def main() -> None:
    ols_scores: list[float] = []
    huber_scores: list[float] = []
    for seed in range(10):
        rng = random.Random(seed)
        train_x = [rng.uniform(-3.0, 3.0) for _ in range(120)]
        train_y = [2.0 * x - 0.5 + rng.gauss(0.0, 0.5) for x in train_x]
        for idx in range(0, 18):
            train_y[idx] += rng.choice([-12.0, 12.0])
        test_x = [rng.uniform(-3.0, 3.0) for _ in range(120)]
        test_y = [2.0 * x - 0.5 + rng.gauss(0.0, 0.5) for x in test_x]

        ols_scores.append(rmse(test_x, test_y, *fit_ols(train_x, train_y)))
        huber_scores.append(rmse(test_x, test_y, *fit_huber_irls(train_x, train_y)))

    mean_ols = round(sum(ols_scores) / len(ols_scores), 4)
    mean_huber = round(sum(huber_scores) / len(huber_scores), 4)
    results = {
        "seeds": 10,
        "contamination_rate": 0.15,
        "ols_mean_rmse": mean_ols,
        "huber_mean_rmse": mean_huber,
        "relative_reduction": round((mean_ols - mean_huber) / mean_ols, 4),
    }
    Path("results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results))


if __name__ == "__main__":
    main()
