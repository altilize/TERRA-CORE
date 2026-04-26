"""
TERRA-CORE Configuration Module
Reads settings from settings.ini with hardcoded fallbacks.
"""

import os
import copy
import tempfile
import configparser

# =============================================================================
# LOAD SETTINGS FROM .INI FILE
# =============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_settings_file = os.path.join(BASE_DIR, 'settings.ini')
_cfg = configparser.ConfigParser()
if os.path.exists(_settings_file):
    _cfg.read(_settings_file)

def _get(section, key, fallback, cast=str):
    """Read a value from settings.ini with type casting and fallback."""
    try:
        val = _cfg.get(section, key, fallback=str(fallback))
        return cast(val)
    except (ValueError, TypeError):
        return fallback

# =============================================================================
# FILE PATHS
# =============================================================================
FOLDER_DATASET = os.path.join(BASE_DIR, 'dataset')
MODEL_DIR = os.path.join(BASE_DIR, 'model')
MODEL_FILE = os.path.join(MODEL_DIR, 'rf_crop_model.joblib')
ENCODER_FILE = os.path.join(MODEL_DIR, 'label_encoder.joblib')
CSV_FILE = os.path.join(MODEL_DIR, 'Crop_recommendation.csv')
COMMODITY_FILE = os.path.join(BASE_DIR, 'commodity_prices.json')
CROP_YIELDS_FILE = os.path.join(BASE_DIR, 'crop_yields.json')
LOGO_FILE = os.path.join(BASE_DIR, 'uksw_logo.png')
LOGO_DIR = os.path.join(BASE_DIR, 'logo')

_TEMP_DIR = tempfile.mkdtemp(prefix="terracore_")
TEMP_HTML = os.path.join(_TEMP_DIR, 'map.html')
TEMP_OVERLAY = os.path.join(_TEMP_DIR, 'overlay.png')
REPORT_DIR = os.path.join(BASE_DIR, 'report')

# =============================================================================
# MAP RENDERING (from settings.ini [general])
# =============================================================================
GRID_RESOLUTION = _get('general', 'grid_resolution', 300, int)
FADE_RADIUS_DEGREES = _get('general', 'fade_radius_degrees', 0.00005, float)
MAX_OVERLAY_OPACITY = _get('general', 'max_overlay_opacity', 0.8, float)
MAP_MARGIN_DEGREES = _get('general', 'map_margin_degrees', 0.0001, float)

# =============================================================================
# DISPLAY (from settings.ini [display])
# =============================================================================
ALERT_BLINK_INTERVAL_MS = _get('display', 'alert_blink_interval_ms', 600, int)
MAP_DEFAULT_ZOOM = _get('display', 'map_default_zoom', 20, int)
MAP_MAX_ZOOM = _get('display', 'map_max_zoom', 22, int)
FULLSCREEN = _get('display', 'fullscreen', 'true').lower() == 'true'
LEFT_PANEL_WIDTH = _get('display', 'left_panel_width', 320, int)

# =============================================================================
# SYSTEM (from settings.ini [system])
# =============================================================================
HEALTH_MONITOR_INTERVAL_SEC = _get('system', 'health_monitor_interval_sec', 5, int)

# =============================================================================
# SUITABILITY SCORING WEIGHTS (from settings.ini [weights])
# =============================================================================
PARAM_WEIGHTS = {
    'ph':   _get('weights', 'ph',   2.0, float),
    'hum':  _get('weights', 'hum',  1.5, float),
    'temp': _get('weights', 'temp', 1.5, float),
    'n':    _get('weights', 'n',    1.2, float),
    'p':    _get('weights', 'p',    1.0, float),
    'k':    _get('weights', 'k',    1.0, float),
}

# =============================================================================
# PARAMETER CONFIGURATION (immutable defaults)
# =============================================================================
DEFAULT_PARAM_CONFIG = {
    'suit': {
        'nama': 'Suitability', 'short': 'SUIT', 'unit': '%',
        'min': 0, 'max': 100,
        'warna': ['#dc2626', '#f59e0b', '#10b981'],
        'optimal': '80 - 100', 'opt_min': 80, 'opt_max': 100,
    },
    'n': {
        'nama': 'Nitrogen', 'short': 'N', 'unit': 'mg/kg',
        'min': 0, 'max': 255,
        'warna': ['#dc2626', '#f59e0b', '#10b981'],
        'optimal': '> 40', 'opt_min': 40, 'opt_max': 255,
    },
    'p': {
        'nama': 'Phosphorus', 'short': 'P', 'unit': 'mg/kg',
        'min': 0, 'max': 255,
        'warna': ['#dc2626', '#f59e0b', '#10b981'],
        'optimal': '> 20', 'opt_min': 20, 'opt_max': 255,
    },
    'k': {
        'nama': 'Potassium', 'short': 'K', 'unit': 'mg/kg',
        'min': 0, 'max': 255,
        'warna': ['#dc2626', '#f59e0b', '#10b981'],
        'optimal': '> 30', 'opt_min': 30, 'opt_max': 255,
    },
    'temp': {
        'nama': 'Temperature', 'short': 'TEMP', 'unit': '°C',
        'min': 15, 'max': 45,
        'warna': ['#3b82f6', '#10b981', '#dc2626'],
        'optimal': '20 - 32', 'opt_min': 20, 'opt_max': 32,
    },
    'hum': {
        'nama': 'Moisture', 'short': 'HUM', 'unit': '%',
        'min': 0, 'max': 100,
        'warna': ['#dc2626', '#f59e0b', '#10b981', '#dc2626'],
        'optimal': '40 - 80', 'opt_min': 40, 'opt_max': 80,
    },
    'ph': {
        'nama': 'Soil pH', 'short': 'pH', 'unit': '',
        'min': 0, 'max': 14,
        'warna': ['#dc2626', '#f59e0b', '#10b981', '#f59e0b', '#dc2626'],
        'optimal': '6.0 - 7.5', 'opt_min': 6.0, 'opt_max': 7.5,
    },
    'ec': {
        'nama': 'Elec. Cond', 'short': 'EC', 'unit': 'uS/cm',
        'min': 0, 'max': 2000,
        'warna': ['#10b981', '#f59e0b', '#dc2626'],
        'optimal': '200 - 1500', 'opt_min': 200, 'opt_max': 1500,
    },
}

DEFAULT_PARAM_RANGES = {
    'hum': (40, 80), 'temp': (20, 32), 'ph': (6.0, 7.5),
    'ec': (200, 1500), 'n': (40, 255), 'p': (20, 255), 'k': (30, 255),
}

DEFAULT_COMMODITY_DATA = {
    "N":  {"action_name": "Urea Fertilizer Application",           "concentration_pct": 46,  "price_per_kg": 0},
    "P":  {"action_name": "DAP Fertilizer Application",            "concentration_pct": 36,  "price_per_kg": 0},
    "K":  {"action_name": "MOP Fertilizer Application",            "concentration_pct": 60,  "price_per_kg": 0},
    "pH": {"action_name": "Dolomite Powder (100 Mesh) Application", "concentration_pct": 100, "price_per_kg": 0},
}

# =============================================================================
# WEATHER / RAINFALL
# =============================================================================
OPEN_METEO_API_URL = _get('api', 'open_meteo_url',
                          'https://archive-api.open-meteo.com/v1/archive')
WEATHER_API_TIMEOUT = _get('api', 'weather_api_timeout', 10, int)
UPLOAD_EXPIRY = _get('api', 'upload_expiry', '1h')
DEFAULT_RAINFALL_MM = _get('general', 'default_rainfall_mm', 200.0, float)


def get_param_config():
    """Return a deep copy of the default parameter configuration."""
    return copy.deepcopy(DEFAULT_PARAM_CONFIG)
