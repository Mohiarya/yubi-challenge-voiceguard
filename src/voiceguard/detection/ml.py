"""Small supervised classifier that catches injection paraphrases the rules miss.

It is deliberately advisory: it can only raise a LOW finding for human review.
Measured performance is produced by scripts/evaluate_detectors.py.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline

TRAIN_FILE = Path(__file__).with_name("injection_train.csv")
THRESHOLD = 0.65


@lru_cache(maxsize=1)
def _model() -> Pipeline:
    with TRAIN_FILE.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    model = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
        LogisticRegression(C=10.0, class_weight="balanced", max_iter=1000, random_state=0),
    )
    model.fit([r["text"].lower() for r in rows], [int(r["label"]) for r in rows])
    return model


def injection_probabilities(texts: list[str]) -> list[float]:
    if not texts:
        return []
    return [float(p) for p in _model().predict_proba(texts)[:, 1]]


def warm_up() -> None:
    _model()
