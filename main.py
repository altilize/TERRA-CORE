#!/usr/bin/env python3
"""
TERRA-CORE : Spatial Engine
Entry point for the application.

Usage:
    cd REFACTORED/
    python main.py
"""

import sys
import os
import logging

# Ensure imports resolve from this directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt


def setup_logging():
    """Configure structured logging for the entire application."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def main():
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting TERRA-CORE Spatial Engine")

    # Enable touch and high-DPI support
    sys.argv.append("--enable-pinch")
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    QApplication.setAttribute(Qt.AA_SynthesizeTouchForUnhandledMouseEvents, True)
    QApplication.setAttribute(Qt.AA_SynthesizeMouseForUnhandledTouchEvents, True)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)

    # QtWebEngineWidgets MUST be imported before QApplication is created
    from PyQt5.QtWebEngineWidgets import QWebEngineView  # noqa: F401

    app = QApplication(sys.argv)

    from ui.main_window import AgriWandDashboard
    window = AgriWandDashboard()
    window.show()

    logger.info("Application ready")
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
