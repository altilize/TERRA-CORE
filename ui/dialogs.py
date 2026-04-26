"""
TERRA-CORE UI Dialogs
Crop selection dialog and commodity price editor dialog.
"""

import os
import json
import logging

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QScrollArea, QWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor

from config import DEFAULT_COMMODITY_DATA

logger = logging.getLogger(__name__)


# =========================================================================
# Crop Selection Dialog (touchscreen friendly)
# =========================================================================
class CropSelectionDialog(QDialog):
    """Full-screen-friendly grid dialog for selecting a target crop."""

    def __init__(self, crops, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Target Crop")
        self.setStyleSheet("background-color: #0F172A; color: white;")
        self.setFixedSize(600, 400)
        self.selected_crop = None

        layout = QVBoxLayout(self)

        lbl = QLabel("SELECT TARGET CROP", self)
        lbl.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #0ea5e9; padding-bottom: 10px;")
        lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(lbl)

        grid_layout = QGridLayout()
        grid_layout.setSpacing(10)

        row, col = 0, 0

        # "General" option (always first)
        btn_gen = QPushButton("GENERAL")
        btn_gen.setStyleSheet(
            "background-color: #1E293B; padding: 15px; font-weight: bold; "
            "border-radius: 6px; font-size: 14px;")
        btn_gen.clicked.connect(lambda _, c="General": self._select(c))
        grid_layout.addWidget(btn_gen, row, col)
        col += 1

        for crop in crops:
            btn = QPushButton(crop.upper())
            btn.setStyleSheet(
                "background-color: #1E293B; padding: 15px; font-weight: bold; "
                "border-radius: 6px; font-size: 14px;")
            btn.clicked.connect(lambda _, c=crop: self._select(c))
            grid_layout.addWidget(btn, row, col)
            col += 1
            if col > 3:
                col = 0
                row += 1

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QWidget()
        scroll_widget.setLayout(grid_layout)
        scroll.setWidget(scroll_widget)
        scroll.setStyleSheet("border: none;")
        layout.addWidget(scroll)

        btn_cancel = QPushButton("CANCEL")
        btn_cancel.setStyleSheet(
            "background-color: #ef4444; padding: 15px; font-weight: bold; "
            "border-radius: 6px; font-size: 14px;")
        btn_cancel.clicked.connect(self.reject)
        layout.addWidget(btn_cancel)

    def _select(self, crop_name):
        self.selected_crop = crop_name
        self.accept()


# =========================================================================
# Commodity Price Editor Dialog
# =========================================================================
class CommodityEditorDialog(QDialog):
    """Table-based editor for fertilizer/commodity prices."""

    def __init__(self, json_path, parent=None):
        super().__init__(parent)
        self.json_path = json_path
        self.data = {}

        self.setWindowTitle("Edit Commodity Prices")
        self.setStyleSheet("background-color: #0F172A; color: white;")
        self.setFixedSize(800, 400)

        layout = QVBoxLayout(self)

        lbl = QLabel("COMMODITY PRICES EDITOR", self)
        lbl.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #0ea5e9; padding-bottom: 10px;")
        lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(lbl)

        # Table
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels([
            "Item Key", "Action Name", "Concentration (%)", "Price per Kg",
        ])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: #1E293B; color: white;
                gridline-color: #334155; border: 1px solid #334155; border-radius: 6px;
            }
            QHeaderView::section {
                background-color: #0F172A; color: #0ea5e9;
                font-weight: bold; padding: 8px; border: 1px solid #334155;
            }
            QTableWidget::item { padding: 5px; }
        """)
        layout.addWidget(self.table)

        self._load_data()

        # Buttons
        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton("CANCEL")
        btn_cancel.setStyleSheet(
            "background-color: #ef4444; padding: 12px; font-weight: bold; "
            "border-radius: 6px; font-size: 14px;")
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("SAVE CHANGES")
        btn_save.setStyleSheet(
            "background-color: #10b981; padding: 12px; font-weight: bold; "
            "border-radius: 6px; font-size: 14px;")
        btn_save.clicked.connect(self._save_data)

        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_save)
        layout.addLayout(btn_layout)

    # ------------------------------------------------------------------
    def _load_data(self):
        """Load JSON data with extensive validation and fallback."""
        try:
            if not os.path.exists(self.json_path):
                logger.warning("Commodity file not found: %s", self.json_path)
                self.data = DEFAULT_COMMODITY_DATA.copy()
            else:
                with open(self.json_path, 'r', encoding='utf-8') as f:
                    content = f.read().strip()
                if not content:
                    logger.warning("Empty commodity file, using defaults")
                    self.data = DEFAULT_COMMODITY_DATA.copy()
                else:
                    self.data = json.loads(content)
                    if not isinstance(self.data, dict):
                        logger.warning("Commodity data is not a dict, using defaults")
                        self.data = DEFAULT_COMMODITY_DATA.copy()
                    else:
                        logger.info("Loaded %d commodity items", len(self.data))
        except json.JSONDecodeError as e:
            logger.error("Commodity JSON parse error: %s", e)
            self.data = DEFAULT_COMMODITY_DATA.copy()
        except Exception as e:
            logger.exception("Unexpected error loading commodity data: %s", e)
            self.data = DEFAULT_COMMODITY_DATA.copy()
        finally:
            self._populate_table()

    def _populate_table(self):
        """Fill the table widget from self.data."""
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.data))

        preferred_order = ["N", "P", "K", "pH"]
        all_keys = preferred_order + [k for k in self.data if k not in preferred_order]

        for row, key in enumerate(all_keys):
            if key not in self.data:
                continue
            values = self.data[key]

            item_key = QTableWidgetItem(key)
            item_key.setFlags(item_key.flags() ^ Qt.ItemIsEditable)
            item_key.setBackground(QColor(64, 64, 64))
            self.table.setItem(row, 0, item_key)

            self.table.setItem(row, 1, QTableWidgetItem(str(values.get('action_name', ''))))
            self.table.setItem(row, 2, QTableWidgetItem(str(values.get('concentration_pct', 0))))
            self.table.setItem(row, 3, QTableWidgetItem(str(values.get('price_per_kg', 0))))

        self.table.resizeColumnsToContents()

    def _save_data(self):
        """Validate inputs and save back to JSON."""
        try:
            new_data = {}
            for row in range(self.table.rowCount()):
                key_item = self.table.item(row, 0)
                if key_item is None:
                    continue

                key = key_item.text()

                for col in (1, 2, 3):
                    if self.table.item(row, col) is None:
                        QMessageBox.warning(
                            self, "Invalid Input", f"Incomplete data in row {row + 1}")
                        return

                action_name = self.table.item(row, 1).text()
                try:
                    concentration = float(self.table.item(row, 2).text())
                    price = float(self.table.item(row, 3).text())
                except ValueError as ve:
                    QMessageBox.warning(
                        self, "Invalid Input", f"Invalid number in row {key}: {ve}")
                    return

                new_data[key] = {
                    "action_name": action_name,
                    "concentration_pct": concentration,
                    "price_per_kg": price,
                }

            os.makedirs(os.path.dirname(self.json_path), exist_ok=True)
            with open(self.json_path, 'w', encoding='utf-8') as f:
                json.dump(new_data, f, indent=4, ensure_ascii=False)

            QMessageBox.information(self, "Success", "Price data saved successfully!")
            self.accept()

        except Exception as e:
            logger.exception("Failed to save commodity data: %s", e)
            QMessageBox.critical(self, "Error", f"Failed to save: {e}")
