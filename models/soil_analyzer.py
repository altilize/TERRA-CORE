"""
TERRA-CORE Soil Analysis Module
Handles suitability scoring, uniformity calculation, and soil statistics.
"""

import numpy as np
import logging

from config import PARAM_WEIGHTS

logger = logging.getLogger(__name__)


def calculate_suitability_score(data_point, param_config):
    """Calculate weighted, non-linear suitability score for a single data point.

    Uses weighted scoring where pH, moisture, and temperature are weighted
    more heavily than macronutrients, reflecting their agronomic importance.
    The penalty function uses a power of 1.5 (non-linear) to better model
    diminishing returns of nutrient response curves.

    Args:
        data_point: Dict with 'soil' key containing parameter values.
        param_config: Current parameter configuration with optimal ranges.

    Returns:
        float: Suitability score between 0 and 100.
    """
    total_score = 0.0
    total_weight = 0.0

    for p_key, weight in PARAM_WEIGHTS.items():
        if p_key not in param_config:
            continue

        val = data_point['soil'][p_key]
        opt_min = param_config[p_key]['opt_min']
        opt_max = param_config[p_key]['opt_max']

        if opt_min <= val <= opt_max:
            param_score = 100.0
        else:
            span = max(opt_max - opt_min, 1.0)
            if val < opt_min:
                deviation = (opt_min - val) / span
            else:
                deviation = (val - opt_max) / span

            # Non-linear (power 1.5) penalty: steeper near optimal, gradual far away
            penalty = min(deviation ** 1.5, 1.0) * 100
            param_score = max(0.0, 100.0 - penalty)

        total_score += param_score * weight
        total_weight += weight

    return total_score / total_weight if total_weight > 0 else 0.0


def calculate_uniformity(raw_data):
    """Calculate field uniformity using Coefficient of Variation (CV).

    CV = std/mean for each parameter, then averaged. This is scale-independent
    unlike raw standard deviation, making cross-parameter comparison meaningful.

    Args:
        raw_data: List of data point dicts with 'soil' key.

    Returns:
        float: Uniformity score between 0 and 100 (100 = perfectly uniform).
    """
    if len(raw_data) < 2:
        return 100.0

    cvs = []
    for key in ['n', 'p', 'k', 'temp', 'hum', 'ph']:
        vals = [d['soil'][key] for d in raw_data]
        mean_val = np.mean(vals)
        if mean_val > 0:
            cv = np.std(vals) / mean_val
            cvs.append(cv)

    if not cvs:
        return 100.0

    avg_cv = np.mean(cvs)
    return max(0.0, min(100.0, 100.0 - avg_cv * 100.0))


def get_soil_statistics(raw_data, key):
    """Calculate min, max, mean, and std for a soil parameter.

    Args:
        raw_data: List of data point dicts.
        key: Soil parameter key (e.g., 'n', 'p', 'ph').

    Returns:
        tuple: (min_val, max_val, mean_val, std_val)
    """
    vals = [d['soil'][key] for d in raw_data]
    return np.min(vals), np.max(vals), np.mean(vals), np.std(vals)


def get_averaged_features(raw_data):
    """Calculate the mean of each soil parameter across all data points.

    Args:
        raw_data: List of data point dicts.

    Returns:
        dict: Averaged values for n, p, k, temp, hum, ph.
    """
    return {
        'n':    np.mean([d['soil']['n'] for d in raw_data]),
        'p':    np.mean([d['soil']['p'] for d in raw_data]),
        'k':    np.mean([d['soil']['k'] for d in raw_data]),
        'temp': np.mean([d['soil']['temp'] for d in raw_data]),
        'hum':  np.mean([d['soil']['hum'] for d in raw_data]),
        'ph':   np.mean([d['soil']['ph'] for d in raw_data]),
    }
