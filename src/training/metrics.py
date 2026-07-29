"""
Inventra AI — shared forecast error metrics (Step 6e / Step 8).

Each function takes:
  y_true — real sales values (list or numpy array)
  y_pred — forecast values (same length)

and returns one float score (lower is usually better).
"""

import numpy as np


def _to_numpy(y_true, y_pred):
    """
    Convert inputs to numpy arrays and drop rows where either side is NaN.

    Inputs:
      y_true, y_pred — array-like
    Output:
      (clean_true, clean_pred) numpy arrays
    """
    a = np.asarray(y_true, dtype=float)
    b = np.asarray(y_pred, dtype=float)
    mask = (~np.isnan(a)) & (~np.isnan(b))
    return a[mask], b[mask]


def mape(y_true, y_pred):
    """
    Mean Absolute Percentage Error.

    MAPE = mean( |true - pred| / |true| ) * 100

    Note: rows where true == 0 are skipped (division by zero).
    """
    a, b = _to_numpy(y_true, y_pred)
    nonzero = a != 0
    a = a[nonzero]
    b = b[nonzero]
    if len(a) == 0:
        return float("nan")
    return float(np.mean(np.abs(a - b) / np.abs(a)) * 100.0)


def rmse(y_true, y_pred):
    """
    Root Mean Squared Error.

    RMSE = sqrt( mean( (true - pred)^2 ) )
    """
    a, b = _to_numpy(y_true, y_pred)
    if len(a) == 0:
        return float("nan")
    return float(np.sqrt(np.mean((a - b) ** 2)))


def mae(y_true, y_pred):
    """
    Mean Absolute Error.

    MAE = mean( |true - pred| )
    """
    a, b = _to_numpy(y_true, y_pred)
    if len(a) == 0:
        return float("nan")
    return float(np.mean(np.abs(a - b)))


def wape(y_true, y_pred):
    """
    Weighted Absolute Percentage Error.

    WAPE = sum(|true - pred|) / sum(|true|) * 100

    More stable than MAPE when some days have near-zero sales.
    """
    a, b = _to_numpy(y_true, y_pred)
    denom = np.sum(np.abs(a))
    if denom == 0:
        return float("nan")
    return float(np.sum(np.abs(a - b)) / denom * 100.0)


def smape(y_true, y_pred):
    """
    Symmetric Mean Absolute Percentage Error.

    sMAPE = mean( 2*|true-pred| / (|true|+|pred|) ) * 100

    Handles zeros better than plain MAPE.
    """
    a, b = _to_numpy(y_true, y_pred)
    denom = np.abs(a) + np.abs(b)
    nonzero = denom != 0
    a = a[nonzero]
    b = b[nonzero]
    denom = denom[nonzero]
    if len(a) == 0:
        return float("nan")
    return float(np.mean(2.0 * np.abs(a - b) / denom) * 100.0)


def all_metrics(y_true, y_pred):
    """
    Compute every metric in one convenient dictionary.

    Output example:
      {"MAPE": ..., "RMSE": ..., "MAE": ..., "WAPE": ..., "sMAPE": ...}
    """
    return {
        "MAPE": mape(y_true, y_pred),
        "RMSE": rmse(y_true, y_pred),
        "MAE": mae(y_true, y_pred),
        "WAPE": wape(y_true, y_pred),
        "sMAPE": smape(y_true, y_pred),
    }
