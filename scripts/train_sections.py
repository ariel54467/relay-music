"""Select a section ranker on development songs, then evaluate untouched arrangements."""

import json
import os
import sys
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import numpy as np
from relay.audio.boundary_model import NAMES, Classifier, combine, load
from scipy.optimize import minimize
from scipy.special import expit
from section_corpus import DATA, ROOT
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import average_precision_score


def fit(x, y):
    mean, scale = x.mean(axis=0), np.maximum(x.std(axis=0), 1e-6)
    z = np.clip((x - mean) / scale, -5, 5)
    design = np.column_stack((z, np.ones(len(z))))

    def loss(w):
        logits = design @ w
        reg = np.r_[w[:-1], 0.0]
        value = np.sum(np.logaddexp(0, logits) - y * logits) + 0.5 * (reg @ reg)
        return value, design.T @ (expit(logits) - y) + reg

    result = minimize(loss, np.zeros(design.shape[1]), jac=True, method="L-BFGS-B")
    if not result.success:
        raise RuntimeError(result.message)
    return Classifier(mean, scale, result.x[:-1], float(result.x[-1]))


def evaluate(rows, predict):
    x = rows[:, :, 6:]
    labels = rows[:, :, 2].astype(int)
    positive = labels.any(axis=1)
    change, phase = rows[:, :, 3], rows[:, :, 4]
    predictions = (
        None if predict is None else predict(x.reshape(-1, len(NAMES))).reshape(labels.shape)
    )
    strength = combine(change, predictions)
    winner = (strength + phase).argmax(axis=1)
    hit = labels[np.arange(len(rows)), winner]
    result = {
        "hits": int(hit.sum()),
        "changes": int(positive.sum()),
        "controls": int((~positive).sum()),
        "average_precision": round(
            float(average_precision_score(labels.ravel(), strength.ravel())), 4
        ),
    }
    if predictions is not None:
        result["control_false_alarms"] = int((predictions[~positive].max(axis=1) >= 0.5).sum())
    return result


def main():
    with np.load(DATA, allow_pickle=False) as data:
        train, dev, test = [data[name] for name in ("train", "dev", "test")]
    assert len(set(np.concatenate([a[:, 0, 0] for a in (train, dev, test)]))) == sum(
        map(len, (train, dev, test))
    )
    x, y = train[:, :, 6:].reshape(-1, len(NAMES)), train[:, :, 2].ravel()
    old = json.loads(Path(__file__).with_name("sections_v1.json").read_text(encoding="utf-8"))
    baseline = Classifier(
        *(np.array(old[k]) for k in ("mean", "scale", "weights")), old["intercept"]
    )
    linear = fit(x, y)
    trees = GradientBoostingClassifier(
        n_estimators=60, max_depth=2, min_samples_leaf=12, learning_rate=0.08, random_state=11
    ).fit(x, y)
    predictors = {
        "rules": None,
        "sections-1": baseline.score,
        "logistic": linear.score,
        "boosted": lambda z: trees.predict_proba(z)[:, 1],
    }
    validation = {name: evaluate(dev, fn) for name, fn in predictors.items()}

    def merit(name):
        row = validation[name]
        return (row["hits"] - row["control_false_alarms"], row["average_precision"])

    winner = max(("logistic", "boosted"), key=merit)
    scores = {name: evaluate(test, fn) for name, fn in predictors.items()}
    result = {
        "development": validation,
        "selected": winner,
        "evaluation": scores,
        "grid_within_500ms": int((test[:, :, 5][test[:, :, 2] == 1] <= 0.5).sum()),
    }
    print(json.dumps(result, indent=2))
    artifact = {
        "version": "sections-2",
        "features": NAMES,
        "training_songs": len(train),
        "kind": winner,
    }
    if winner == "logistic":
        artifact.update(
            mean=linear.mean.tolist(),
            scale=linear.scale.tolist(),
            weights=linear.weights.tolist(),
            intercept=linear.intercept,
        )
    else:

        def export(tree, i=0):
            if tree.children_left[i] < 0:
                return float(tree.value[i, 0, 0]) * trees.learning_rate
            return [
                int(tree.feature[i]),
                float(tree.threshold[i]),
                export(tree, tree.children_left[i]),
                export(tree, tree.children_right[i]),
            ]

        artifact.update(
            intercept=float(np.log(y.mean() / (1 - y.mean()))),
            trees=[export(est.tree_) for est in trees.estimators_.ravel()],
        )
    # Never overwrite the live model during evaluation.
    (ROOT / ".relay/sections-candidate.json").write_text(
        json.dumps(artifact, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    (ROOT / ".relay/section-evaluation.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    inputs = test[:, :, 6:].reshape(-1, len(NAMES))
    model = load(ROOT / ".relay/sections-candidate.json")
    reference = predictors[winner](inputs)
    np.testing.assert_allclose([model.score(row) for row in inputs], reference, atol=1e-12, rtol=0)
    print("Verified runtime scores on", len(reference), "candidates.")


if __name__ == "__main__":
    main()
