"""
Trained local multilingual NLP classifier (pure NumPy — zero extra heavy dependencies).
Combines:
  - Word 1–2 n-grams + char_wb 3–5 n-grams (handles English accents, Whisper ASR typos,
    Kannada Unicode, Devanagari Unicode, Kanglish, and Hinglish seamlessly)
  - Sublinear TF-IDF with L2 row normalization
  - L2-regularized Multinomial Logistic Regression (Softmax) trained with full-batch Adam/GD

Trained weights persist to `nlp_model_weights.npz` / `nlp_model_meta.json` and load in <20 ms.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from app.chatbot.nlp_dataset import INTENT_TRAINING_DATA, ROUTINE_TOPIC_TRAINING_DATA

_MODEL_DIR = Path(__file__).resolve().parent
_INTENT_CACHE: dict[str, Any] | None = None
_TOPIC_CACHE: dict[str, Any] | None = None

_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F\u0C80-\u0CFF]+")


def _normalize_text(text: str) -> str:
    low = text.lower().strip()
    low = re.sub(r"\s+", " ", low)
    return low


def _extract_features(text: str) -> list[str]:
    norm = _normalize_text(text)
    words = _TOKEN_RE.findall(norm)
    feats: list[str] = []
    # Word unigrams + bigrams
    for w in words:
        feats.append(f"w:{w}")
    for i in range(len(words) - 1):
        feats.append(f"b:{words[i]}_{words[i + 1]}")
    # Char_wb 3–5 n-grams for typo / ASR / Indic suffix resilience
    for w in words:
        padded = f"<{w}>"
        L = len(padded)
        for n in (3, 4, 5):
            if L >= n:
                for i in range(L - n + 1):
                    feats.append(f"c:{padded[i:i + n]}")
    return feats


class TfidfSoftmaxModel:
    def __init__(self, vocab: dict[str, int], idf: np.ndarray, labels: list[str], W: np.ndarray, b: np.ndarray):
        self.vocab = vocab
        self.idf = idf
        self.labels = labels
        self.W = W
        self.b = b

    def _vectorize_one(self, text: str) -> np.ndarray:
        vec = np.zeros(len(self.vocab), dtype=np.float32)
        counts = Counter(_extract_features(text))
        for feat, cnt in counts.items():
            idx = self.vocab.get(feat)
            if idx is not None:
                vec[idx] = (1.0 + math.log(cnt)) * self.idf[idx]
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec /= norm
        return vec

    def predict_proba(self, text: str) -> dict[str, float]:
        x = self._vectorize_one(text)
        logits = x @ self.W + self.b
        logits -= np.max(logits)
        exp = np.exp(logits)
        probs = exp / float(np.sum(exp))
        return {lbl: float(probs[i]) for i, lbl in enumerate(self.labels)}

    def predict(self, text: str) -> tuple[str, float]:
        probs = self.predict_proba(text)
        best = max(probs, key=lambda k: probs[k])
        return best, round(probs[best], 4)

    def save(self, prefix: Path) -> None:
        meta = {
            "labels": self.labels,
            "vocab": self.vocab,
        }
        prefix.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        np.savez_compressed(prefix.with_suffix(".npz"), idf=self.idf, W=self.W, b=self.b)

    @classmethod
    def load(cls, prefix: Path) -> "TfidfSoftmaxModel":
        meta = json.loads(prefix.with_suffix(".json").read_text(encoding="utf-8"))
        arrs = np.load(prefix.with_suffix(".npz"))
        return cls(
            vocab={str(k): int(v) for k, v in meta["vocab"].items()},
            idf=arrs["idf"].astype(np.float32),
            labels=[str(l) for l in meta["labels"]],
            W=arrs["W"].astype(np.float32),
            b=arrs["b"].astype(np.float32),
        )


def _train_tfidf_softmax(
    samples: list[tuple[str, str]],
    *,
    min_df: int = 1,
    l2_reg: float = 0.00015,
    epochs: int = 400,
    lr: float = 0.16,
) -> TfidfSoftmaxModel:
    labels = sorted({lbl for _, lbl in samples})
    lbl_to_idx = {l: i for i, l in enumerate(labels)}
    N = len(samples)
    C = len(labels)

    doc_feats = [_extract_features(t) for t, _ in samples]
    df_counts: Counter[str] = Counter()
    for feats in doc_feats:
        for f in set(feats):
            df_counts[f] += 1

    vocab = {f: idx for idx, (f, cnt) in enumerate(sorted(df_counts.items())) if cnt >= min_df}
    V = len(vocab)
    idf = np.zeros(V, dtype=np.float32)
    for f, idx in vocab.items():
        idf[idx] = math.log((1.0 + N) / (1.0 + df_counts[f])) + 1.0

    X = np.zeros((N, V), dtype=np.float32)
    y = np.zeros(N, dtype=np.int64)
    for i, (feats, (_, lbl)) in enumerate(zip(doc_feats, samples)):
        counts = Counter(feats)
        for f, cnt in counts.items():
            idx = vocab.get(f)
            if idx is not None:
                X[i, idx] = (1.0 + math.log(cnt)) * idf[idx]
        norm = float(np.linalg.norm(X[i]))
        if norm > 1e-8:
            X[i] /= norm
        y[i] = lbl_to_idx[lbl]

    # Balanced class weights so majority classes (e.g. SHOW_DAILY_ROUTINE) never dominate predictions
    class_counts = np.bincount(y, minlength=C).astype(np.float32)
    class_weights = N / (C * np.maximum(class_counts, 1.0))
    sw = class_weights[y][:, None]
    sw_sum = float(np.sum(sw))

    Y_oh = np.zeros((N, C), dtype=np.float32)
    Y_oh[np.arange(N), y] = 1.0

    # Adam optimizer on convex class-balanced L2-regularized multinomial logistic regression
    W = np.zeros((V, C), dtype=np.float32)
    b = np.zeros(C, dtype=np.float32)
    mW = np.zeros_like(W)
    vW = np.zeros_like(W)
    mb = np.zeros_like(b)
    vb = np.zeros_like(b)
    beta1, beta2, eps = 0.9, 0.999, 1e-8

    for t in range(1, epochs + 1):
        logits = X @ W + b
        logits -= np.max(logits, axis=1, keepdims=True)
        exp = np.exp(logits)
        probs = exp / np.sum(exp, axis=1, keepdims=True)

        diff = (probs - Y_oh) * sw / sw_sum
        gW = X.T @ diff + l2_reg * W
        gb = np.sum(diff, axis=0)

        mW = beta1 * mW + (1.0 - beta1) * gW
        vW = beta2 * vW + (1.0 - beta2) * (gW * gW)
        mb = beta1 * mb + (1.0 - beta1) * gb
        vb = beta2 * vb + (1.0 - beta2) * (gb * gb)

        bc1 = 1.0 - (beta1 ** t)
        bc2 = 1.0 - (beta2 ** t)
        W -= lr * (mW / bc1) / (np.sqrt(vW / bc2) + eps)
        b -= lr * (mb / bc1) / (np.sqrt(vb / bc2) + eps)

    return TfidfSoftmaxModel(vocab=vocab, idf=idf, labels=labels, W=W, b=b)


def cross_validate(samples: list[tuple[str, str]], k: int = 5) -> dict[str, Any]:
    """Stratified k-fold cross-validation returning accuracy and per-class stats."""
    by_label: dict[str, list[tuple[str, str]]] = {}
    for s in samples:
        by_label.setdefault(s[1], []).append(s)
    folds: list[list[tuple[str, str]]] = [[] for _ in range(k)]
    for lbl in sorted(by_label):
        items = list(by_label[lbl])
        for i, item in enumerate(items):
            folds[i % k].append(item)

    correct = 0
    total = 0
    errors: list[tuple[str, str, str, float]] = []
    for f_idx in range(k):
        val = folds[f_idx]
        train = [x for j, fl in enumerate(folds) if j != f_idx for x in fl]
        mdl = _train_tfidf_softmax(train, epochs=320, lr=0.16, l2_reg=0.00015)
        for text, truth in val:
            pred, conf = mdl.predict(text)
            total += 1
            if pred == truth:
                correct += 1
            else:
                errors.append((text, truth, pred, conf))
    return {
        "folds": k,
        "total": total,
        "correct": correct,
        "accuracy": round(correct / max(1, total), 4),
        "errors": errors,
    }


def train_and_save_all() -> dict[str, Any]:
    intent_prefix = _MODEL_DIR / "nlp_intent_model"
    topic_prefix = _MODEL_DIR / "nlp_topic_model"

    intent_cv = cross_validate(INTENT_TRAINING_DATA, k=5)
    topic_cv = cross_validate(ROUTINE_TOPIC_TRAINING_DATA, k=5)

    intent_model = _train_tfidf_softmax(INTENT_TRAINING_DATA)
    topic_model = _train_tfidf_softmax(ROUTINE_TOPIC_TRAINING_DATA)
    intent_model.save(intent_prefix)
    topic_model.save(topic_prefix)

    global _INTENT_CACHE, _TOPIC_CACHE
    _INTENT_CACHE = {"model": intent_model}
    _TOPIC_CACHE = {"model": topic_model}

    return {
        "intent_samples": len(INTENT_TRAINING_DATA),
        "intent_vocab": len(intent_model.vocab),
        "intent_cv_accuracy": intent_cv["accuracy"],
        "intent_cv_errors": intent_cv["errors"],
        "topic_samples": len(ROUTINE_TOPIC_TRAINING_DATA),
        "topic_vocab": len(topic_model.vocab),
        "topic_cv_accuracy": topic_cv["accuracy"],
        "topic_cv_errors": topic_cv["errors"],
    }


def get_intent_model() -> TfidfSoftmaxModel:
    global _INTENT_CACHE
    if _INTENT_CACHE is None:
        prefix = _MODEL_DIR / "nlp_intent_model"
        if prefix.with_suffix(".json").exists() and prefix.with_suffix(".npz").exists():
            _INTENT_CACHE = {"model": TfidfSoftmaxModel.load(prefix)}
        else:
            mdl = _train_tfidf_softmax(INTENT_TRAINING_DATA)
            mdl.save(prefix)
            _INTENT_CACHE = {"model": mdl}
    return _INTENT_CACHE["model"]


def get_topic_model() -> TfidfSoftmaxModel:
    global _TOPIC_CACHE
    if _TOPIC_CACHE is None:
        prefix = _MODEL_DIR / "nlp_topic_model"
        if prefix.with_suffix(".json").exists() and prefix.with_suffix(".npz").exists():
            _TOPIC_CACHE = {"model": TfidfSoftmaxModel.load(prefix)}
        else:
            mdl = _train_tfidf_softmax(ROUTINE_TOPIC_TRAINING_DATA)
            mdl.save(prefix)
            _TOPIC_CACHE = {"model": mdl}
    return _TOPIC_CACHE["model"]


def predict_intent_ml(text: str) -> tuple[str, float]:
    return get_intent_model().predict(text)


def predict_routine_topic_ml(text: str) -> tuple[str, float]:
    return get_topic_model().predict(text)


if __name__ == "__main__":
    report = train_and_save_all()
    print(json.dumps({
        k: (v if not k.endswith("_errors") else len(v))
        for k, v in report.items()
    }, indent=2))
    if report["intent_cv_errors"]:
        print("\nIntent CV errors:")
        for txt, truth, pred, conf in report["intent_cv_errors"][:15]:
            print(f"  '{txt}' | truth={truth} pred={pred} ({conf:.2f})")
    if report["topic_cv_errors"]:
        print("\nTopic CV errors:")
        for txt, truth, pred, conf in report["topic_cv_errors"][:15]:
            print(f"  '{txt}' | truth={truth} pred={pred} ({conf:.2f})")
