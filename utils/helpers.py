"""
TERRA-CORE Utility Helpers
Common utility functions used across modules.
"""

import os
import base64
import logging

logger = logging.getLogger(__name__)


def encode_image_base64(filepath):
    """Read an image file and return it as a base64-encoded data URI string.

    Returns empty string if the file doesn't exist or can't be read.
    """
    if not filepath or not os.path.exists(filepath):
        return ""
    try:
        with open(filepath, 'rb') as f:
            encoded = base64.b64encode(f.read()).decode('utf-8')
        return f"data:image/png;base64,{encoded}"
    except Exception as e:
        logger.warning("Failed to encode image %s: %s", filepath, e)
        return ""


def format_currency(value, currency="USD"):
    """Format a numeric value as a currency string."""
    return f"{value:,.2f} {currency}"
