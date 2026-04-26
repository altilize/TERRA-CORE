"""
TERRA-CORE Main Window
Primary application window that orchestrates all UI, map, prediction, and export features.
"""

import os
import json
import base64
import logging
from datetime import datetime
from io import BytesIO

import numpy as np
from PyQt5.QtCore import QUrl, Qt, QTimer, QPropertyAnimation, QRect
from PyQt5.QtGui import QPixmap, QImage
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QComboBox, QPushButton, QButtonGroup, QProgressBar,
    QMessageBox, QDialog, QGraphicsOpacityEffect,
)

from config import (
    get_param_config, DEFAULT_PARAM_RANGES, FOLDER_DATASET,
    COMMODITY_FILE, LOGO_DIR,
    ALERT_BLINK_INTERVAL_MS, FULLSCREEN, LEFT_PANEL_WIDTH,
)
from models.soil_analyzer import (
    calculate_suitability_score, get_averaged_features,
)
from models.crop_predictor import CropPredictor
from services.weather_api import WeatherService
from services.pdf_exporter import (
    build_full_report_html, render_pdf, generate_pdf_path, UploadWorker,
)
from ui.dialogs import CropSelectionDialog, CommodityEditorDialog
from ui.map_renderer import render_map, render_empty_map

logger = logging.getLogger(__name__)


class AgriWandDashboard(QMainWindow):
    """Main application window for TERRA-CORE Spatial Engine."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TERRA-CORE : Spatial Engine")
        if FULLSCREEN:
            self.showFullScreen()
        self.setStyleSheet("background-color: #020617; font-family: sans-serif;")

        # ---- State ----
        self.ui_ready = False
        self.raw_data = []
        self.current_file_name = "Not Loaded"
        self.target_crop = "General"
        self.optimization_mode = False
        self.current_param_key = 'suit'

        # ---- Instance-level param config (never mutate module defaults) ----
        self.param_config = get_param_config()

        # ---- Alert state ----
        self.is_alert_active = False
        self.alert_toggle = False
        self.alert_timer = QTimer(self)
        self.alert_timer.timeout.connect(self._blink_alert)
        self.alert_timer.start(ALERT_BLINK_INTERVAL_MS)

        # ---- ML Predictor & Weather Service ----
        self.predictor = CropPredictor()
        self.weather = WeatherService()

        # ---- Toast notification state ----
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)

        # ---- Build UI ----
        self._init_ui()
        self._init_empty_map()
        self._scan_dataset_folder()
        self.ui_ready = True

    # =====================================================================
    # UI CONSTRUCTION
    # =====================================================================
    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(8, 6, 8, 6)
        main_layout.setSpacing(6)

        # ---- Top Bar ----
        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)

        title_lbl = QLabel("TERRA-CORE")
        title_lbl.setStyleSheet(
            "color: #0ea5e9; font-size: 22px; font-weight: 900; letter-spacing: 3px; border: none;")
        top_bar.addWidget(title_lbl)

        subtitle_lbl = QLabel("Spatial Engine")
        subtitle_lbl.setStyleSheet(
            "color: #475569; font-size: 12px; font-weight: bold; border: none; padding-top: 5px;")
        top_bar.addWidget(subtitle_lbl)

        self.combo_main_file = QComboBox()
        self.combo_main_file.currentIndexChanged.connect(self._load_main_from_combo)
        self.combo_main_file.setMinimumWidth(175)

        self.action_menu = QComboBox()
        self.action_menu.addItem("  ▼")
        self.action_menu.addItem("Edit Fertilizer Prices")
        self.action_menu.addItem("Export PDF Report")
        self.action_menu.addItem("Exit Application")
        self.action_menu.setStyleSheet("""
            QComboBox {
                background-color: #0ea5e9; color: white; padding: 4px;
                border-radius: 6px; font-weight: bold;
                min-width: 42px; max-width: 42px; border: none;
            }
            QComboBox::drop-down { border: 0px; }
            QComboBox QAbstractItemView {
                background-color: #1e293b; color: white;
                selection-background-color: #0ea5e9; min-width: 200px;
                border: 1px solid #334155;
            }
            QComboBox QLineEdit { background: transparent; border: none; color: white; }
        """)
        self.action_menu.activated.connect(self._handle_menu_selection)

        top_bar.addStretch()
        lbl_timeline = QLabel("TIMELINE")
        lbl_timeline.setStyleSheet("color: #475569; font-size: 11px; font-weight: bold; border: none;")
        top_bar.addWidget(lbl_timeline)
        top_bar.addWidget(self.combo_main_file)
        top_bar.addWidget(self.action_menu)
        main_layout.addLayout(top_bar)

        # ---- Middle Area (Left Panel + Map) ----
        middle_area = QHBoxLayout()
        middle_area.setSpacing(8)

        self.left_panel = QWidget()
        self.left_panel.setFixedWidth(LEFT_PANEL_WIDTH)
        self.left_panel.setStyleSheet(
            "background-color: #0F172A; border: 1px solid #1E293B; border-radius: 12px;")
        left_layout = QVBoxLayout(self.left_panel)
        left_layout.setContentsMargins(18, 18, 18, 14)
        left_layout.setSpacing(4)

        self.lbl_param_title = QLabel("LAND SUITABILITY")
        self.lbl_param_title.setStyleSheet(
            "color: #64748B; font-weight: bold; font-size: 11px; "
            "letter-spacing: 1px; border: none;")
        left_layout.addWidget(self.lbl_param_title)

        self.lbl_param_value = QLabel("0.0")
        self.lbl_param_value.setStyleSheet(
            "color: white; font-size: 42px; font-weight: bold; border: none; padding: 0;")
        left_layout.addWidget(self.lbl_param_value)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(14)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: none; border-radius: 7px; background-color: #1E293B;
            }
            QProgressBar::chunk {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 #059669, stop:1 #10b981);
                border-radius: 7px;
            }
        """)
        left_layout.addWidget(self.progress_bar)

        self.lbl_param_target = QLabel("Target: 80 - 100")
        self.lbl_param_target.setStyleSheet(
            "color: #38bdf8; font-size: 12px; font-weight: bold; border: none; padding-top: 2px;")
        left_layout.addWidget(self.lbl_param_target)

        line = QWidget()
        line.setFixedHeight(1)
        line.setStyleSheet("background-color: #1E293B; border: none;")
        left_layout.addWidget(line)
        left_layout.addSpacing(4)

        # Target Crop button
        self.btn_target_crop = QPushButton("TARGET: GENERAL")
        self.btn_target_crop.setStyleSheet("""
            QPushButton {
                background-color: #1e293b; color: #f59e0b; border: 1px solid #334155;
                padding: 10px; border-radius: 8px; font-weight: bold; font-size: 13px;
            }
            QPushButton:hover { background-color: #334155; border-color: #f59e0b; }
        """)
        self.btn_target_crop.clicked.connect(self._show_crop_dialog)
        left_layout.addWidget(self.btn_target_crop)

        left_layout.addSpacing(4)

        self.lbl_insight = QLabel("Please select a field to begin.")
        self.lbl_insight.setWordWrap(True)
        self.lbl_insight.setStyleSheet(
            "color: #fcd34d; font-size: 13px; border: none; padding: 4px 0;")
        left_layout.addWidget(self.lbl_insight, stretch=1)

        # Action buttons
        action_btn_style = """
            QPushButton {{
                background-color: {bg}; color: white; font-weight: bold;
                padding: 13px; border-radius: 8px; border: none; font-size: 13px;
            }}
            QPushButton:hover {{ background-color: {hover}; }}
            QPushButton:disabled {{ background-color: #1E293B; color: #475569; }}
        """

        self.btn_ai = QPushButton("GET PREDICTIONS")
        self.btn_ai.setStyleSheet(action_btn_style.format(bg="#4f46e5", hover="#6366f1"))
        self.btn_ai.clicked.connect(self._run_ai_recommendation)
        left_layout.addWidget(self.btn_ai)

        self.btn_shap = QPushButton("PREDICTION EXPLANATION")
        self.btn_shap.setStyleSheet(action_btn_style.format(bg="#7c3aed", hover="#8b5cf6"))
        self.btn_shap.clicked.connect(self._show_shap_analysis)
        self.btn_shap.setEnabled(False)
        left_layout.addWidget(self.btn_shap)

        middle_area.addWidget(self.left_panel)

        # Map container (browser + loading overlay)
        from PyQt5.QtWebEngineWidgets import QWebEngineView
        map_container = QWidget()
        map_stack = QVBoxLayout(map_container)
        map_stack.setContentsMargins(0, 0, 0, 0)

        self.browser = QWebEngineView()
        self.browser.setStyleSheet("border-radius: 12px; border: 1px solid #1E293B;")
        map_stack.addWidget(self.browser)

        # Loading overlay (hidden by default)
        self.loading_overlay = QLabel("RENDERING...")
        self.loading_overlay.setAlignment(Qt.AlignCenter)
        self.loading_overlay.setStyleSheet("""
            background-color: rgba(2, 6, 23, 0.85);
            color: #0ea5e9; font-size: 16px; font-weight: bold;
            letter-spacing: 3px; border-radius: 12px;
        """)
        self.loading_overlay.setParent(map_container)
        self.loading_overlay.hide()

        # Toast notification (hidden by default)
        self.toast_label = QLabel("")
        self.toast_label.setAlignment(Qt.AlignCenter)
        self.toast_label.setFixedHeight(36)
        self.toast_label.setStyleSheet("""
            background-color: #1E293B; color: #e2e8f0;
            font-size: 12px; font-weight: bold; border-radius: 8px;
            padding: 0 20px; border: 1px solid #334155;
        """)
        self.toast_label.setParent(map_container)
        self.toast_label.hide()

        middle_area.addWidget(map_container, stretch=1)

        main_layout.addLayout(middle_area, stretch=1)

        # ---- Bottom Bar (Parameter Buttons) ----
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(65)
        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(0, 4, 0, 0)
        bottom_layout.setSpacing(6)

        self.param_btn_group = QButtonGroup(self)
        self.param_btn_group.setExclusive(True)
        self.param_btn_group.buttonClicked.connect(self._on_param_button_clicked)

        btn_style = """
            QPushButton {
                background-color: #0F172A; color: #64748b; font-weight: bold;
                border-radius: 10px; font-size: 14px; border: 1px solid #1E293B;
            }
            QPushButton:hover { background-color: #1E293B; color: #94a3b8; }
            QPushButton:checked {
                background-color: #0ea5e9; color: white;
                border: 1px solid #38bdf8;
            }
        """

        from config import DEFAULT_PARAM_CONFIG
        for i, (key, val) in enumerate(DEFAULT_PARAM_CONFIG.items()):
            btn = QPushButton(val['short'])
            btn.setCheckable(True)
            btn.setSizePolicy(btn.sizePolicy().Expanding, btn.sizePolicy().Expanding)
            btn.setStyleSheet(btn_style)
            btn.setProperty('param_key', key)
            self.param_btn_group.addButton(btn, i)
            bottom_layout.addWidget(btn)
            if key == 'suit':
                btn.setChecked(True)

        self.btn_map_style = QPushButton("SAT")
        self.btn_map_style.setCheckable(True)
        self.btn_map_style.setFixedSize(80, 52)
        self.btn_map_style.setStyleSheet(btn_style)
        self.btn_map_style.clicked.connect(self._toggle_map_style)
        bottom_layout.addWidget(self.btn_map_style)

        main_layout.addWidget(bottom_bar)

        # Global styles
        self.setStyleSheet(self.styleSheet() + """
            QComboBox {
                background-color: #1E293B; border: 1px solid #1E293B;
                padding: 8px 12px; border-radius: 8px; color: white; font-size: 13px;
            }
            QComboBox:hover { border-color: #334155; }
            QComboBox::drop-down { border: 0px; }
            QLabel { color: #e2e8f0; font-size: 13px; }
        """)

    # =====================================================================
    # OVERLAY, TOAST & PARAM INDICATORS
    # =====================================================================
    def _show_loading_overlay(self):
        """Show a rendering overlay on top of the map area."""
        parent = self.browser.parentWidget()
        if parent:
            self.loading_overlay.setGeometry(0, 0, parent.width(), parent.height())
            self.loading_overlay.raise_()
            self.loading_overlay.show()

    def _hide_loading_overlay(self):
        """Hide the rendering overlay."""
        self.loading_overlay.hide()

    def _show_toast(self, message, duration_ms=2500):
        """Show a non-blocking toast notification at the bottom of the map area."""
        self.toast_label.setText(message)
        parent = self.browser.parentWidget()
        if parent:
            w = min(400, parent.width() - 40)
            x = (parent.width() - w) // 2
            y = parent.height() - 50
            self.toast_label.setGeometry(x, y, w, 36)
            self.toast_label.raise_()
            self.toast_label.show()
        self._toast_timer.start(duration_ms)

    def _hide_toast(self):
        """Hide the toast notification."""
        self.toast_label.hide()

    def _update_param_button_colors(self):
        """Color-code parameter buttons based on current soil data status."""
        if len(self.raw_data) == 0:
            return

        suitability_fn = lambda d: calculate_suitability_score(d, self.param_config)

        for btn in self.param_btn_group.buttons():
            key = btn.property('param_key')
            if key == 'suit':
                avg = float(np.mean([suitability_fn(d) for d in self.raw_data]))
                if avg >= 80:
                    indicator = "#10b981"
                elif avg >= 60:
                    indicator = "#f59e0b"
                else:
                    indicator = "#ef4444"
            else:
                vals = [d['soil'].get(key, 0) for d in self.raw_data]
                avg = float(np.mean(vals))
                conf = self.param_config.get(key, {})
                opt_min = conf.get('opt_min', 0)
                opt_max = conf.get('opt_max', 999)
                if opt_min <= avg <= opt_max:
                    indicator = "#10b981"
                else:
                    indicator = "#ef4444"

            # Apply indicator color as a top border on unchecked buttons
            if not btn.isChecked():
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: #0F172A; color: #64748b; font-weight: bold;
                        border-radius: 10px; font-size: 14px;
                        border: 1px solid #1E293B; border-top: 3px solid {indicator};
                    }}
                    QPushButton:hover {{ background-color: #1E293B; color: #94a3b8; }}
                    QPushButton:checked {{
                        background-color: #0ea5e9; color: white;
                        border: 1px solid #38bdf8; border-top: 3px solid #38bdf8;
                    }}
                """)
            # Checked buttons keep their main style but with indicator
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: #0F172A; color: #64748b; font-weight: bold;
                        border-radius: 10px; font-size: 14px;
                        border: 1px solid #1E293B; border-top: 3px solid {indicator};
                    }}
                    QPushButton:hover {{ background-color: #1E293B; color: #94a3b8; }}
                    QPushButton:checked {{
                        background-color: #0ea5e9; color: white;
                        border: 1px solid #38bdf8; border-top: 3px solid {indicator};
                    }}
                """)

    # =====================================================================
    # LOGIC FUNCTIONS
    # =====================================================================
    def _handle_menu_selection(self, index):
        if index == 1:
            self._show_price_editor()
        elif index == 2:
            self._generate_report()
        elif index == 3:
            self.close()
        self.action_menu.setCurrentIndex(0)

    def _show_crop_dialog(self):
        dialog = CropSelectionDialog(self.predictor.crop_list, self)
        if dialog.exec_() == QDialog.Accepted and dialog.selected_crop:
            self.target_crop = dialog.selected_crop
            self.btn_target_crop.setText(f"{self.target_crop.upper()}")

            if self.target_crop == "General":
                self._reset_param_config()
                self._update_map()
            else:
                self._activate_crop_mode()

    def _show_price_editor(self):
        dialog = CommodityEditorDialog(COMMODITY_FILE, self)
        dialog.exec_()

    def _toggle_map_style(self):
        if self.btn_map_style.isChecked():
            self.btn_map_style.setText("DARK")
        else:
            self.btn_map_style.setText("SAT")
        self._reactive_render()

    def _on_param_button_clicked(self, button):
        self.current_param_key = button.property('param_key')
        self._reactive_render()

    def _reactive_render(self):
        if self.ui_ready:
            self._update_map()

    def _init_empty_map(self):
        html_path = render_empty_map()
        self.browser.setUrl(QUrl.fromLocalFile(html_path))


    def _blink_alert(self):
        if not self.is_alert_active:
            return
        self.alert_toggle = not self.alert_toggle
        border_color = "#ef4444" if self.alert_toggle else "#1E293B"
        bg_color = "#450a0a" if self.alert_toggle else "#0F172A"
        self.left_panel.setStyleSheet(
            f"background-color: {bg_color}; border: 3px solid {border_color}; border-radius: 10px;")

    # ------------------------------------------------------------------
    # Dataset loading
    # ------------------------------------------------------------------
    def _scan_dataset_folder(self):
        self.ui_ready = False
        self.combo_main_file.blockSignals(True)
        self.combo_main_file.clear()

        if not os.path.exists(FOLDER_DATASET):
            os.makedirs(FOLDER_DATASET)

        files = [f for f in os.listdir(FOLDER_DATASET) if f.endswith('.json')]
        parsed_files = []

        for f in files:
            try:
                date_obj = datetime.strptime(f.lower().replace('.json', ''), "%d-%m-%y")
                parsed_files.append({
                    'file': f,
                    'date': date_obj,
                    'label': date_obj.strftime("%d %b %Y"),
                })
            except ValueError:
                parsed_files.append({
                    'file': f,
                    'date': datetime.now(),
                    'label': f,
                })

        parsed_files.sort(key=lambda x: x['date'], reverse=True)

        for item in parsed_files:
            self.combo_main_file.addItem(
                item['label'], os.path.join(FOLDER_DATASET, item['file']))

        self.combo_main_file.blockSignals(False)
        self.ui_ready = True

        if parsed_files:
            self._load_main_from_combo()

    def _load_main_from_combo(self):
        if not self.ui_ready:
            return
        file_path = self.combo_main_file.currentData()
        if not file_path:
            return
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
                self.raw_data = [
                    d for d in data
                    if d['location']['valid'] and d['location']['lat'] != 0.0
                ]
            self.current_file_name = self.combo_main_file.currentText()
            self._reset_param_config()
            self._update_map()
            self._show_toast(f"Loaded {len(self.raw_data)} sampling points")
        except Exception as e:
            logger.exception("Failed to load dataset from %s: %s", file_path, e)
            QMessageBox.warning(self, "Data Error", f"Cannot load dataset:\n{e}")

    # ------------------------------------------------------------------
    # Param config management (instance-level, never global)
    # ------------------------------------------------------------------
    def _reset_param_config(self):
        self.param_config = get_param_config()
        self.optimization_mode = False
        self.target_crop = "General"
        self.btn_target_crop.setText("TARGET: GENERAL")

    def _activate_crop_mode(self):
        """Activate crop-specific optimization mode using ML dataset ranges."""
        if not self.ui_ready or len(self.raw_data) == 0:
            return

        ranges = self.predictor.get_crop_optimal_ranges(self.target_crop)
        if ranges is None:
            QMessageBox.warning(
                self, "Crop Data Error",
                f"Could not find optimal ranges for {self.target_crop}.")
            return

        for param_key, (opt_min, opt_max) in ranges.items():
            if param_key in self.param_config:
                self.param_config[param_key]['opt_min'] = opt_min
                self.param_config[param_key]['opt_max'] = opt_max
                self.param_config[param_key]['optimal'] = f"{opt_min:.1f} - {opt_max:.1f}"

        self.optimization_mode = True
        self._update_map()

    # ------------------------------------------------------------------
    # Map update
    # ------------------------------------------------------------------
    def _update_map(self):
        if len(self.raw_data) < 3:
            return

        self._show_loading_overlay()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            use_dark = self.btn_map_style.isChecked()
            suitability_fn = lambda d: calculate_suitability_score(d, self.param_config)

            html_path, avg_val = render_map(
                self.raw_data, self.param_config, self.current_param_key,
                suitability_fn, use_dark_style=use_dark,
            )

            if html_path is None:
                QMessageBox.warning(self, "Map Error", "Failed to render map.")
                return

            conf = self.param_config[self.current_param_key]

            # Update UI text
            self.lbl_param_title.setText(conf['nama'].upper())
            self.lbl_param_value.setText(
                f"{avg_val:.1f} <span style='font-size:20px; color:#94a3b8;'>{conf['unit']}</span>")
            self.lbl_param_target.setText(f"TARGET RANGE: {conf['optimal']} {conf['unit']}")

            self.progress_bar.setRange(int(conf['min']), int(conf['max']))
            self.progress_bar.setValue(int(avg_val))

            # Alert logic
            self.is_alert_active = False
            if self.current_param_key == 'suit':
                if avg_val >= 80:
                    insight = f"STATUS: HIGHLY SUITABLE\nField is optimized for {self.target_crop.upper()}."
                    bar_color = "#10b981"
                elif avg_val >= 60:
                    insight = f"STATUS: MARGINAL\nCan support {self.target_crop.upper()}, check yellow-zone anomalies."
                    bar_color = "#f59e0b"
                else:
                    insight = "CRITICAL ALERT\nOverall field conditions are hostile. Immediate intervention required."
                    bar_color = "#ef4444"
                    self.is_alert_active = True
            else:
                opt_min, opt_max = conf['opt_min'], conf['opt_max']
                if avg_val < opt_min:
                    insight = (f"DEFICIENCY DETECTED\nShort by {opt_min - avg_val:.1f} {conf['unit']}. "
                               "Variable Rate Supplementation advised.")
                    bar_color = "#ef4444"
                    self.is_alert_active = True
                elif avg_val > opt_max:
                    insight = (f"EXCESSIVE LEVEL DETECTED\nExceeds safe limits by {avg_val - opt_max:.1f} {conf['unit']}. "
                               "Flushing or neutralization required.")
                    bar_color = "#ef4444"
                    self.is_alert_active = True
                else:
                    insight = "OPTIMAL CONDITION\nValue is well within the acceptable target range."
                    bar_color = "#10b981"

            # Don't overwrite AI results
            if "TOP 3" not in self.lbl_insight.text():
                self.lbl_insight.setText(insight)

            self.progress_bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid #334155; border-radius: 5px; background-color: #1E293B; }} "
                f"QProgressBar::chunk {{ background-color: {bar_color}; border-radius: 4px; }}")

            if not self.is_alert_active:
                self.left_panel.setStyleSheet(
                    "background-color: #0F172A; border: 1px solid #1E293B; border-radius: 10px;")

            self.browser.setUrl(QUrl.fromLocalFile(html_path))

            # Update parameter button indicators
            self._update_param_button_colors()

        except Exception as e:
            logger.exception("Map update failed: %s", e)
            QMessageBox.warning(self, "Map Error", f"Failed to update map:\n{e}")
        finally:
            QApplication.restoreOverrideCursor()
            self._hide_loading_overlay()

    # ------------------------------------------------------------------
    # AI Recommendation
    # ------------------------------------------------------------------
    def _run_ai_recommendation(self):
        if not self.predictor.model_ready or len(self.raw_data) == 0:
            QMessageBox.warning(self, "Not Ready", "Load a dataset and ensure the model is available.")
            return

        self.btn_ai.setText("PROCESSING...")
        QApplication.processEvents()

        try:
            # Get averaged soil features
            soil_features = get_averaged_features(self.raw_data)

            # Fetch real rainfall from API
            avg_lat = np.mean([d['location']['lat'] for d in self.raw_data])
            avg_lng = np.mean([d['location']['lng'] for d in self.raw_data])
            rainfall = self.weather.get_rainfall(avg_lat, avg_lng)
            logger.info("Rainfall used for prediction: %.1f mm (coords: %.4f, %.4f)",
                        rainfall, avg_lat, avg_lng)

            result = self.predictor.predict(soil_features, rainfall)
            if result is None:
                self.lbl_insight.setText("Prediction failed. Check model or data.")
                return

            top3_crops, top3_probs, _ = result

            # Format top-3 results
            res_txt = "<span style='color:#a7f3d0; font-size: 18px;'><b>TOP 3 PREDICTIONS:</b></span><br>"
            colors = ["#10b981", "#f59e0b", "#94a3b8"]
            for i in range(min(3, len(top3_crops))):
                res_txt += (
                    f"<span style='color:{colors[i]}; font-size:16px;'>"
                    f"{i+1}. {top3_crops[i].upper()} ({top3_probs[i]:.1f}%)</span><br>"
                )
            res_txt += (
                f"<br><span style='color:#64748b; font-size:11px;'>"
                f"Rainfall: {rainfall:.1f} mm/mo (via Open-Meteo API)</span>"
            )

            self.lbl_insight.setText(res_txt)

            # Auto-set target to #1
            self.target_crop = top3_crops[0]
            self.btn_target_crop.setText(f"{self.target_crop.upper()}")
            self._activate_crop_mode()
            self.btn_shap.setEnabled(True)

        except Exception as e:
            logger.exception("AI recommendation failed: %s", e)
            self.lbl_insight.setText(f"Processing failed: {str(e)}")
        finally:
            self.btn_ai.setText("GET PREDICTIONS")
            self._show_toast(f"Prediction: {self.target_crop.upper()}")

    # ------------------------------------------------------------------
    # SHAP Explanation
    # ------------------------------------------------------------------
    def _show_shap_analysis(self):
        if not self.predictor.model_ready or self.predictor.last_input_features is None:
            QMessageBox.warning(self, "SHAP Error", 'Run "GET PREDICTIONS" first.')
            return

        try:
            self.btn_shap.setText("COMPUTING DECISION...")
            QApplication.processEvents()

            png_bytes, pred_crop = self.predictor.render_shap_chart(
                target_crop=self.target_crop, figsize=(7, 4.2), dpi=110)

            if png_bytes is None:
                QMessageBox.critical(self, "SHAP Error", "Failed to compute SHAP values.")
                return

            qimg = QImage.fromData(png_bytes)
            pixmap = QPixmap.fromImage(qimg)

            dialog = QDialog(self)
            dialog.setWindowTitle("Crop Prediction Breakdown")
            dialog.setWindowState(Qt.WindowMaximized)
            dialog.setStyleSheet("background-color: #0F172A;")
            dialog.setMinimumSize(720, 460)
            dlg_layout = QVBoxLayout(dialog)

            lbl_img = QLabel()
            lbl_img.setPixmap(pixmap.scaled(700, 420, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            lbl_img.setAlignment(Qt.AlignCenter)
            dlg_layout.addWidget(lbl_img)

            lbl_info = QLabel(
                "<span style='color:#64748b; font-size:11px;'>"
                "<b>GREEN</b> = Supports prediction &nbsp;&nbsp; | &nbsp;&nbsp;"
                "<b>RED</b> = Hinders prediction</span>")
            lbl_info.setAlignment(Qt.AlignCenter)
            dlg_layout.addWidget(lbl_info)

            btn_close = QPushButton("CLOSE")
            btn_close.setStyleSheet(
                "background-color: #0ea5e9; color: white; font-weight: bold; "
                "padding: 10px; border-radius: 6px;")
            btn_close.clicked.connect(dialog.accept)
            dlg_layout.addWidget(btn_close)

            dialog.exec_()

        except Exception as e:
            logger.exception("SHAP analysis failed: %s", e)
            QMessageBox.critical(self, "SHAP Error", f"Failed to calculate SHAP values:\n{e}")
        finally:
            self.btn_shap.setText("PREDICTION EXPLANATION")

    # ------------------------------------------------------------------
    # PDF Report Generation
    # ------------------------------------------------------------------
    def _generate_report(self):
        if len(self.raw_data) == 0:
            QMessageBox.warning(self, "No Data", "No dataset loaded to export.")
            return

        try:
            pdf_path = generate_pdf_path()

            # Get SHAP chart as base64 (if prediction was run)
            shap_b64 = None
            if self.predictor.last_input_features is not None:
                png_bytes, _ = self.predictor.render_shap_chart(
                    target_crop=self.target_crop, figsize=(6.5, 3.8), dpi=100)
                if png_bytes:
                    shap_b64 = base64.b64encode(png_bytes).decode('utf-8')

            logo_paths = {
                'uksw': os.path.join(LOGO_DIR, 'uksw-logo.png'),
                'r2c':  os.path.join(LOGO_DIR, 'r2c-logo.png'),
            }

            full_html = build_full_report_html(
                raw_data=self.raw_data,
                param_config=self.param_config,
                target_crop=self.target_crop,
                current_file_name=self.current_file_name,
                current_param_key=self.current_param_key,
                shap_chart_b64=shap_b64,
                logo_paths=logo_paths,
            )

            # Render PDF in main thread (thread-safe)
            self.statusBar().showMessage("Rendering PDF...")
            QApplication.processEvents()
            render_pdf(full_html, pdf_path)

            # Upload in background thread
            self.statusBar().showMessage("Uploading PDF...")
            self._upload_worker = UploadWorker(pdf_path)
            self._upload_worker.progress_msg.connect(self.statusBar().showMessage)
            self._upload_worker.upload_done.connect(
                lambda url: self._on_export_done(pdf_path, url))
            self._upload_worker.upload_error.connect(self._on_export_error)
            self._upload_worker.start()

        except Exception as e:
            logger.exception("Report generation failed: %s", e)
            QMessageBox.critical(self, "Export Failed",
                                 f"An error occurred while preparing PDF:\n{e}")

    def _on_export_done(self, pdf_path, public_url):
        self.statusBar().clearMessage()

        if not public_url:
            QMessageBox.warning(
                self, "Upload Failed",
                f"PDF saved locally at:\n{pdf_path}\n\n"
                "Upload failed. Ensure internet access is available.")
            return

        # Generate QR Code (lazy import — only needed for this feature)
        import qrcode
        qr = qrcode.QRCode(version=1, box_size=8, border=2)
        qr.add_data(public_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#0F172A", back_color="white")

        buf = BytesIO()
        img.save(buf, format="PNG")
        qimg = QImage.fromData(buf.getvalue())
        pixmap = QPixmap.fromImage(qimg)

        qr_dialog = QDialog(self)
        qr_dialog.setWindowTitle("PDF Uploaded Successfully")
        qr_dialog.setStyleSheet("background-color: #0F172A; color: white;")
        qr_layout = QVBoxLayout(qr_dialog)

        lbl_title = QLabel("SCAN TO DOWNLOAD PDF")
        lbl_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #10b981;")
        lbl_title.setAlignment(Qt.AlignCenter)
        qr_layout.addWidget(lbl_title)

        lbl_qr = QLabel()
        lbl_qr.setPixmap(pixmap)
        lbl_qr.setAlignment(Qt.AlignCenter)
        lbl_qr.setStyleSheet("background-color: white; padding: 10px; border-radius: 8px;")
        qr_layout.addWidget(lbl_qr)

        lbl_url = QLabel(f"Or visit:\n{public_url}")
        lbl_url.setStyleSheet("color: #64748b; font-size: 11px; margin-top: 5px;")
        lbl_url.setAlignment(Qt.AlignCenter)
        qr_layout.addWidget(lbl_url)

        btn_close = QPushButton("CLOSE")
        btn_close.setStyleSheet(
            "background-color: #0ea5e9; font-weight: bold; padding: 10px; border-radius: 6px;")
        btn_close.clicked.connect(qr_dialog.accept)
        qr_layout.addWidget(btn_close)

        qr_dialog.exec_()

    def _on_export_error(self, error_msg):
        self.statusBar().clearMessage()
        QMessageBox.critical(self, "Export Failed",
                             f"An error occurred during PDF export:\n{error_msg}")
