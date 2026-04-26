"""
TERRA-CORE Crop Prediction Module
Handles ML model management, prediction, and SHAP explainability.
"""

import io
import logging

import numpy as np
import pandas as pd
import joblib
import shap
import matplotlib.pyplot as plt

from config import MODEL_FILE, ENCODER_FILE, CSV_FILE

logger = logging.getLogger(__name__)


class CropPredictor:
    """Manages the Random Forest crop prediction model and SHAP explanations."""

    FEATURE_COLUMNS = ['N', 'P', 'K', 'temperature', 'humidity', 'ph', 'rainfall']

    def __init__(self):
        self.model = None
        self.label_encoder = None
        self.crop_list = []
        self._explainer = None          # cached SHAP TreeExplainer
        self.last_input_features = None
        self.model_ready = False

        self._load_model()
        self._load_crop_list()

    # ------------------------------------------------------------------
    # Initialization
    # ------------------------------------------------------------------
    def _load_model(self):
        """Load the Random Forest model and label encoder from disk."""
        try:
            self.model = joblib.load(MODEL_FILE)
            self.label_encoder = joblib.load(ENCODER_FILE)
            self.model_ready = True
            logger.info("ML model loaded successfully from %s", MODEL_FILE)
        except FileNotFoundError:
            logger.error("Model files not found: %s or %s", MODEL_FILE, ENCODER_FILE)
        except Exception as e:
            logger.exception("Failed to load ML model: %s", e)

    def _load_crop_list(self):
        """Load the list of unique crops from the training CSV."""
        try:
            import os
            if os.path.exists(CSV_FILE):
                df = pd.read_csv(CSV_FILE)
                self.crop_list = sorted(df['label'].unique().tolist())
                logger.info("Loaded %d crop types from %s", len(self.crop_list), CSV_FILE)
        except Exception as e:
            logger.exception("Failed to load crop list from CSV: %s", e)

    # ------------------------------------------------------------------
    # SHAP Explainer (lazy, cached)
    # ------------------------------------------------------------------
    @property
    def explainer(self):
        """Lazily create and cache the SHAP TreeExplainer."""
        if self._explainer is None and self.model_ready:
            self._explainer = shap.TreeExplainer(self.model)
            logger.info("SHAP TreeExplainer created and cached")
        return self._explainer

    # ------------------------------------------------------------------
    # Prediction
    # ------------------------------------------------------------------
    def predict(self, soil_features, rainfall):
        """Run crop prediction and return top-3 results.

        Args:
            soil_features: Dict with keys n, p, k, temp, hum, ph.
            rainfall: Estimated rainfall in mm.

        Returns:
            tuple: (top3_crops, top3_probabilities, input_features_df) or None.
        """
        if not self.model_ready:
            logger.warning("Model not ready — cannot predict")
            return None

        try:
            input_features = pd.DataFrame([[
                soil_features['n'], soil_features['p'], soil_features['k'],
                soil_features['temp'], soil_features['hum'], soil_features['ph'],
                rainfall,
            ]], columns=self.FEATURE_COLUMNS)

            self.last_input_features = input_features

            if hasattr(self.model, "predict_proba"):
                probs = self.model.predict_proba(input_features)[0]
                top3_idx = np.argsort(probs)[-3:][::-1]
                top3_crops = self.label_encoder.inverse_transform(top3_idx)
                top3_probs = probs[top3_idx] * 100
                return top3_crops, top3_probs, input_features
            else:
                pred = self.label_encoder.inverse_transform(
                    self.model.predict(input_features)
                )[0]
                return [pred], [100.0], input_features

        except Exception as e:
            logger.exception("Prediction failed: %s", e)
            return None

    # ------------------------------------------------------------------
    # SHAP values
    # ------------------------------------------------------------------
    def get_shap_values(self, target_crop=None):
        """Calculate SHAP values for the last prediction.

        Args:
            target_crop: Specific crop to explain.
                         If None or "General", explains the top predicted crop.

        Returns:
            tuple (shap_vals, crop_name, feature_names, feature_values) or None.
        """
        if not self.model_ready or self.last_input_features is None:
            logger.warning("Cannot compute SHAP: model not ready or no prediction yet")
            return None

        try:
            shap_values = self.explainer.shap_values(self.last_input_features)

            if target_crop is None or target_crop.lower() == "general":
                pred_class_idx = int(np.argmax(
                    self.model.predict_proba(self.last_input_features)[0]
                ))
                pred_crop = self.label_encoder.inverse_transform([pred_class_idx])[0]
            else:
                pred_class_idx = int(
                    self.label_encoder.transform([target_crop.lower()])[0]
                )
                pred_crop = target_crop

            # Extract SHAP values for the target class
            if isinstance(shap_values, list):
                sv = shap_values[pred_class_idx][0]
            elif isinstance(shap_values, np.ndarray) and len(shap_values.shape) == 3:
                sv = shap_values[0, :, pred_class_idx]
            else:
                sv = shap_values[0]

            feature_names = self.last_input_features.columns.tolist()
            feature_values = self.last_input_features.values[0]

            return sv, pred_crop.upper(), feature_names, feature_values

        except Exception as e:
            logger.exception("SHAP computation failed: %s", e)
            return None

    # ------------------------------------------------------------------
    # SHAP chart rendering (single source of truth, used by both UI & PDF)
    # ------------------------------------------------------------------
    def render_shap_chart(self, target_crop=None, figsize=(7, 4.2), dpi=110):
        """Render a SHAP horizontal-bar chart as PNG bytes.

        Args:
            target_crop: Crop to explain (None = top prediction).
            figsize: Matplotlib figure size tuple.
            dpi: Output resolution.

        Returns:
            tuple: (png_bytes, crop_name_str) or (None, None) on failure.
        """
        result = self.get_shap_values(target_crop)
        if result is None:
            return None, None

        sv, pred_crop, feature_names, feature_values = result

        fig, ax = plt.subplots(figsize=figsize)
        fig.patch.set_facecolor('#0F172A')
        ax.set_facecolor('#1E293B')

        colors = ['#ef4444' if v < 0 else '#10b981' for v in sv]
        y_pos = range(len(feature_names))

        bars = ax.barh(y_pos, sv, color=colors, edgecolor='none', height=0.6)
        ax.set_yticks(list(y_pos))
        ax.set_yticklabels(
            [f"{n}\n({v:.2f})" for n, v in zip(feature_names, feature_values)],
            color='white', fontsize=11,
        )

        ax.set_xlabel("Impact on Decision", color='#94a3b8', fontsize=10)
        ax.set_title(
            f"Why the system chose: {pred_crop}",
            color='#0ea5e9', fontsize=11, fontweight='bold', pad=15,
        )

        ax.tick_params(colors='white')
        ax.spines[:].set_color('#334155')
        ax.axvline(0, color='#64748b', linewidth=0.8, linestyle='--')

        for bar, val in zip(bars, sv):
            x_pos = bar.get_width()
            ha = 'left' if x_pos >= 0 else 'right'
            offset = 0.001 if x_pos >= 0 else -0.001
            ax.text(
                x_pos + offset, bar.get_y() + bar.get_height() / 2,
                f"{val:+.2f}", va='center', ha=ha,
                color='white', fontsize=10, fontweight='bold',
            )

        x_min, x_max = ax.get_xlim()
        padding = (x_max - x_min) * 0.15
        ax.set_xlim(x_min - padding, x_max + padding)

        plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format='png', dpi=dpi, bbox_inches='tight',
                    facecolor=fig.get_facecolor())
        buf.seek(0)
        plt.close(fig)

        return buf.read(), pred_crop

    # ------------------------------------------------------------------
    # Crop optimal ranges (from CSV dataset)
    # ------------------------------------------------------------------
    def get_crop_optimal_ranges(self, crop_name):
        """Get optimal parameter ranges for a specific crop from the CSV dataset.

        Uses the 10th and 90th percentile of the training data for that crop.

        Args:
            crop_name: Name of the crop (case-insensitive).

        Returns:
            dict mapping param_key → (opt_min, opt_max), or None on failure.
        """
        try:
            df = pd.read_csv(CSV_FILE)
            df_crop = df[df['label'] == crop_name.lower()]

            if df_crop.empty:
                logger.warning("No data found for crop: %s", crop_name)
                return None

            key_mapping = {
                'n': 'N', 'p': 'P', 'k': 'K',
                'temp': 'temperature', 'hum': 'humidity', 'ph': 'ph',
            }

            ranges = {}
            for param_key, csv_col in key_mapping.items():
                ranges[param_key] = (
                    df_crop[csv_col].quantile(0.1),
                    df_crop[csv_col].quantile(0.9),
                )
            return ranges

        except Exception as e:
            logger.exception("Failed to get optimal ranges for %s: %s", crop_name, e)
            return None
