"""
Evaluation metrics for multi-label ECG classification.

Classes (fixed order):
    [NORM, MI, STTC, CD, HYP]

Metrics:
    - ROC-AUC: macro-average and per-class
    - F1-score: macro-average, micro-average, and per-class
    - Precision and Recall: per-class
"""

import numpy as np
from sklearn.metrics import roc_auc_score, f1_score, precision_score, recall_score
from typing import Dict, List, Optional

TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def compute_multilabel_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float = 0.5,
    class_names: Optional[List[str]] = None,
) -> Dict[str, any]:
    """
    Compute comprehensive multi-label evaluation metrics.

    Args:
        y_true: Binary ground truth matrix of shape (N, C) with values {0, 1}.
        y_prob: Predicted probabilities matrix of shape (N, C) with values in [0, 1].
        threshold: Decision threshold for binarization (default: 0.5).
        class_names: List of class names of length C (default: TARGET_CLASSES).

    Returns:
        Dict containing macro_auc, per_class_auc, macro_f1, micro_f1, per_class_f1,
        per_class_precision, per_class_recall, and threshold used.
    """
    if class_names is None:
        class_names = TARGET_CLASSES

    num_classes = len(class_names)
    y_pred = (y_prob >= threshold).astype(int)

    # Compute ROC-AUC (per class and macro)
    per_class_auc = {}
    valid_aucs = []
    for c_idx, c_name in enumerate(class_names):
        y_t = y_true[:, c_idx]
        y_p = y_prob[:, c_idx]
        # Only compute if at least one positive and one negative sample exists
        if len(np.unique(y_t)) > 1:
            auc = roc_auc_score(y_t, y_p)
            per_class_auc[c_name] = float(auc)
            valid_aucs.append(auc)
        else:
            per_class_auc[c_name] = float("nan")

    macro_auc = float(np.mean(valid_aucs)) if valid_aucs else float("nan")

    # Compute F1, Precision, Recall
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    micro_f1 = float(f1_score(y_true, y_pred, average="micro", zero_division=0))

    per_class_f1 = {}
    per_class_precision = {}
    per_class_recall = {}

    for c_idx, c_name in enumerate(class_names):
        y_t = y_true[:, c_idx]
        y_pr = y_pred[:, c_idx]
        per_class_f1[c_name] = float(f1_score(y_t, y_pr, zero_division=0))
        per_class_precision[c_name] = float(precision_score(y_t, y_pr, zero_division=0))
        per_class_recall[c_name] = float(recall_score(y_t, y_pr, zero_division=0))

    return {
        "macro_auc": macro_auc,
        "macro_f1": macro_f1,
        "micro_f1": micro_f1,
        "per_class_auc": per_class_auc,
        "per_class_f1": per_class_f1,
        "per_class_precision": per_class_precision,
        "per_class_recall": per_class_recall,
        "threshold": threshold,
    }
