"""
TERRA-CORE PDF Export Service
Generates a multi-page Technical Assessment Report with:
  1. Executive Summary & Field Data
  2. Methodology
  3. AI Prediction & SHAP Explainability
  4. Action Plan & Cost Estimation
  5. ROI Analysis
  6. Disclaimer
"""

import os
import json
import base64
import logging
from datetime import datetime

import numpy as np
from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtPrintSupport import QPrinter
from PyQt5.QtGui import QTextDocument

from config import COMMODITY_FILE, CROP_YIELDS_FILE, DEFAULT_COMMODITY_DATA, REPORT_DIR
from models.soil_analyzer import (
    get_soil_statistics, calculate_suitability_score, calculate_uniformity,
)
from services.file_uploader import upload_pdf

logger = logging.getLogger(__name__)

# =========================================================================
# Constants
# =========================================================================
BRAND_COLOR = "#0ea5e9"
DARK_BG = "#1e293b"
TEXT_MAIN = "#1e293b"
TEXT_MUTED = "#64748b"
TEXT_LIGHT = "#94a3b8"
GREEN = "#10b981"
YELLOW = "#f59e0b"
RED = "#ef4444"
PURPLE = "#8b5cf6"

# =========================================================================
# Upload worker
# =========================================================================
class UploadWorker(QThread):
    progress_msg = pyqtSignal(str)
    upload_done  = pyqtSignal(str)
    upload_error = pyqtSignal(str)

    def __init__(self, pdf_path, parent=None):
        super().__init__(parent)
        self.pdf_path = pdf_path

    def run(self):
        try:
            self.progress_msg.emit("Uploading PDF to web server...")
            public_url = upload_pdf(self.pdf_path)
            self.upload_done.emit(public_url or "")
        except Exception as e:
            self.upload_error.emit(str(e))

# =========================================================================
# PDF rendering
# =========================================================================
def render_pdf(html_content, pdf_path):
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(pdf_path)
    printer.setPageSize(QPrinter.A4)
    printer.setPageMargins(12, 15, 12, 18, QPrinter.Millimeter)
    doc = QTextDocument()
    doc.setHtml(html_content)
    doc.print_(printer)
    logger.info("PDF rendered to %s", pdf_path)

def generate_pdf_path():
    os.makedirs(REPORT_DIR, exist_ok=True)
    filename = datetime.now().strftime("%d-%m-%y_%H-%M") + "_TERRA-CORE.pdf"
    return os.path.abspath(os.path.join(REPORT_DIR, filename))

# =========================================================================
# Data loaders
# =========================================================================
def load_commodity_data():
    try:
        with open(COMMODITY_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.warning("Commodity load failed (%s), using defaults", e)
    return DEFAULT_COMMODITY_DATA.copy()

def load_crop_yields():
    try:
        with open(CROP_YIELDS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.warning("Crop yields load failed: %s", e)
    return {}

def _calc_correction_cost(stats, param_config, commodity_data):
    total = 0.0
    details = []
    for pkey, jkey in [('n','N'),('p','P'),('k','K'),('ph','pH')]:
        avg = stats[pkey][2]
        opt_min = param_config[pkey]['opt_min']
        if avg < opt_min and jkey in commodity_data:
            cd = commodity_data[jkey]
            deficit = opt_min - avg
            kg = (deficit * 2) / (cd['concentration_pct'] / 100)
            cost = kg * cd['price_per_kg']
            total += cost
            details.append((cd['action_name'], kg, cost))
    return total, details

# =========================================================================
# HTML helpers
# =========================================================================
def _page_header(subtitle, page_num, total_pages):
    now = datetime.now()
    return f"""
    <table width="100%" cellpadding="0" cellspacing="0"
           style="border-bottom: 2px solid {BRAND_COLOR}; padding-bottom: 6px; margin-bottom: 14px;">
        <tr>
            <td style="padding:0;">
                <span style="color:{BRAND_COLOR}; font-size:18pt; font-weight:bold; letter-spacing:1px;">TERRA-CORE</span>
                <span style="color:{TEXT_MUTED}; font-size:9pt; padding-left:8px;">{subtitle}</span>
            </td>
            <td align="right" valign="bottom" style="padding:0;">
                <span style="font-size:8pt; color:{TEXT_LIGHT};">
                    Doc: TC-RPT-{now.strftime('%y%m%d%H%M')} &nbsp;|&nbsp;
                    Page {page_num}/{total_pages}
                </span>
            </td>
        </tr>
    </table>"""

def _page_footer(current_file_name, page_num, total_pages):
    now = datetime.now()
    return f"""
    <div style="margin-top: 25px; padding-top: 8px; border-top: 1px solid #e2e8f0;
                font-size: 7.5pt; color:{TEXT_LIGHT};">
        <table width="100%" cellpadding="0" cellspacing="0">
            <tr>
                <td style="padding:0;">R2C Team — Faculty of Electronics &amp; Computer Engineering, UKSW</td>
                <td align="center" style="padding:0;">Generated: {now.strftime('%d %b %Y, %H:%M')} | Timeline: {current_file_name}</td>
                <td align="right" style="padding:0;">Page {page_num} of {total_pages}</td>
            </tr>
        </table>
    </div>"""

def _section_title(number, title, accent_color=BRAND_COLOR):
    return f"""
    <h3 style="color:{TEXT_MAIN}; font-size:12pt; margin:14px 0 8px 0;
               border-left:4px solid {accent_color}; padding-left:10px;">{number}. {title}</h3>"""

def _dss_row(label, pkey, unit, avg, opt_min, opt_max, low_action, high_action, commodity_data):
    if avg < opt_min:
        status_color, status_text, action = YELLOW, "BELOW", low_action
        jkey = pkey.upper() if pkey != 'ph' else 'pH'
        cost_est = "N/A"
        if jkey in commodity_data:
            cd = commodity_data[jkey]
            deficit = opt_min - avg
            kg = (deficit * 2) / (cd['concentration_pct'] / 100)
            cost = kg * cd['price_per_kg']
            cost_est = f"{cost:,.2f} USD/ha<br><span style='font-size:7.5pt; color:{TEXT_LIGHT};'>({kg:.1f} kg {cd['action_name']})</span>"
    elif avg > opt_max:
        status_color, status_text, action = RED, "ABOVE", high_action
        cost_est = "Operational"
    else:
        status_color, status_text, action = GREEN, "OK", "Maintain current management practices."
        cost_est = "—"
    return f"""
    <tr>
        <td style="border:1px solid #e2e8f0; padding:5px 7px;"><b>{label}</b><br>
            <span style='color:{TEXT_LIGHT}; font-size:8pt;'>{unit}</span></td>
        <td style="border:1px solid #e2e8f0; padding:5px; text-align:center;">{avg:.2f}</td>
        <td style="border:1px solid #e2e8f0; padding:5px; text-align:center;">{opt_min:.1f}–{opt_max:.1f}</td>
        <td style="border:1px solid #e2e8f0; padding:5px; text-align:center;
                color:{status_color}; font-weight:bold;">{status_text}</td>
        <td style="border:1px solid #e2e8f0; padding:5px; font-size:9pt;">{action}</td>
        <td style="border:1px solid #e2e8f0; padding:5px; text-align:right; font-size:9pt;">{cost_est}</td>
    </tr>"""

# =========================================================================
# Main report builder
# =========================================================================
def build_full_report_html(
    raw_data, param_config, target_crop, current_file_name,
    current_param_key, shap_chart_b64=None, logo_paths=None,
):
    from utils.helpers import encode_image_base64

    now = datetime.now()
    logo_paths = logo_paths or {}
    uksw_b64 = encode_image_base64(logo_paths.get('uksw', ''))
    r2c_b64  = encode_image_base64(logo_paths.get('r2c', ''))
    uksw_img = f"<img src='{uksw_b64}' height='50'>" if uksw_b64 else ""
    r2c_img  = f"<img src='{r2c_b64}' height='50' style='margin-left:10px;'>" if r2c_b64 else ""

    sample_size = len(raw_data)
    stats = {k: get_soil_statistics(raw_data, k) for k in ['n','p','k','temp','hum','ph']}

    suit_scores = [calculate_suitability_score(d, param_config) for d in raw_data]
    avg_suit = float(np.mean(suit_scores))
    uniformity = calculate_uniformity(raw_data)

    condition_status = "Optimal" if avg_suit >= 80 else "Marginal" if avg_suit >= 60 else "Critical"
    color_status = GREEN if condition_status == "Optimal" else YELLOW if condition_status == "Marginal" else RED

    commodity_data = load_commodity_data()
    crop_yields = load_crop_yields()

    # Determine total pages
    crop_key = target_crop.lower()
    has_roi = (crop_key in crop_yields and crop_key != "general")
    total_pages = 6 if has_roi else 5

    fn = current_file_name

    # =================================================================
    # PAGE 1: Executive Summary & Field Data Analysis
    # =================================================================
    nutrient_rows = ""
    for label, key, unit_str in [
        ("Nitrogen (N)",'n','mg/kg'), ("Phosphorus (P)",'p','mg/kg'),
        ("Potassium (K)",'k','mg/kg'), ("Temperature",'temp','°C'),
        ("Moisture",'hum','%'), ("Soil pH",'ph','—'),
    ]:
        s_min, s_max, s_avg, s_std = stats[key]
        opt_str = param_config[key]['optimal']
        in_range = param_config[key]['opt_min'] <= s_avg <= param_config[key]['opt_max']
        status_dot = f"<span style='color:{GREEN};'>●</span>" if in_range else f"<span style='color:{RED};'>●</span>"
        nutrient_rows += f"""
        <tr>
            <td style="border:1px solid #e2e8f0; padding:6px;">{status_dot} <b>{label}</b></td>
            <td style="border:1px solid #e2e8f0; padding:6px; text-align:center; background:#f0fdf4; font-weight:bold;">{opt_str}</td>
            <td style="border:1px solid #e2e8f0; padding:6px; text-align:center;">{s_min:.1f}</td>
            <td style="border:1px solid #e2e8f0; padding:6px; text-align:center;">{s_max:.1f}</td>
            <td style="border:1px solid #e2e8f0; padding:6px; text-align:center; font-weight:bold;">{s_avg:.1f}</td>
            <td style="border:1px solid #e2e8f0; padding:6px; text-align:center; color:{TEXT_MUTED};">± {s_std:.2f}</td>
        </tr>"""

    page1 = f"""
    <div style='font-family: Arial, Helvetica, sans-serif; color:{TEXT_MAIN}; line-height:1.55; font-size:10pt;'>
        <!-- Title Block -->
        <table width="100%" style="margin-bottom:12px;">
            <tr>
                <td width="60%" valign="top">
                    <h1 style='color:{BRAND_COLOR}; font-size:24pt; margin:0; letter-spacing:1px;'>TERRA-CORE</h1>
                    <h2 style='color:{TEXT_MUTED}; font-size:12pt; margin:4px 0 0 0; font-weight:normal;'>
                        Technical Assessment Report — Land Suitability Analysis</h2>
                </td>
                <td width="40%" align="right" valign="top" style="padding-top:5px;">
                    {uksw_img}{r2c_img}
                </td>
            </tr>
        </table>
        <table width="100%" style="font-size:9pt; color:{TEXT_MUTED}; border-top:2px solid {BRAND_COLOR};
                                   border-bottom:1px solid #e2e8f0; padding:6px 0; margin-bottom:12px;">
            <tr>
                <td><b>Document ID:</b> TC-RPT-{now.strftime('%y%m%d%H%M')}</td>
                <td><b>Date:</b> {now.strftime('%d %B %Y')}</td>
                <td><b>Target Crop:</b> {target_crop.upper()}</td>
                <td align="right"><b>Samples:</b> {sample_size} locations</td>
            </tr>
        </table>

        {_section_title(1, "Executive Summary")}
        <p style="text-align:justify; font-size:10pt; background:#f8fafc; padding:10px;
                  border:1px solid #e2e8f0; border-radius:4px;">
            This Technical Assessment Report presents the results of a comprehensive land suitability
            analysis conducted across <b>{sample_size}</b> geo-referenced sampling locations. The analysis
            evaluates soil nutrient levels, environmental conditions, and their aggregate impact on
            crop cultivation potential for <b>{target_crop.upper()}</b>. The overall land suitability
            score is <b style="color:{color_status};">{avg_suit:.1f}%</b>
            (Status: <b style="color:{color_status};">{condition_status}</b>).
            Field uniformity index is <b>{uniformity:.1f}%</b>, indicating
            {"consistent" if uniformity > 80 else "moderate variability in" if uniformity > 60 else "significant heterogeneity across"}
            soil conditions across the survey area.
        </p>

        {_section_title(2, "Field Data Analysis", GREEN)}
        <table width="100%" cellspacing="0" cellpadding="0"
               style="font-size:9.5pt; border-collapse:collapse; border:1px solid #e2e8f0;">
            <tr style="background-color:{DARK_BG}; color:white; text-align:left;">
                <th style="border:1px solid #e2e8f0; padding:7px;">Parameter</th>
                <th style="border:1px solid #e2e8f0; padding:7px; text-align:center;">Optimal Range</th>
                <th style="border:1px solid #e2e8f0; padding:7px; text-align:center;">Min</th>
                <th style="border:1px solid #e2e8f0; padding:7px; text-align:center;">Max</th>
                <th style="border:1px solid #e2e8f0; padding:7px; text-align:center;">Mean</th>
                <th style="border:1px solid #e2e8f0; padding:7px; text-align:center;">Std Dev</th>
            </tr>
            {nutrient_rows}
        </table>
        <p style="font-size:8pt; color:{TEXT_LIGHT}; margin-top:6px;">
            ● = within optimal range &nbsp;&nbsp; ● = outside optimal range.
            Optimal ranges sourced from agronomic literature and ML dataset statistical analysis.
        </p>
    </div>
    {_page_footer(fn, 1, total_pages)}"""

    # =================================================================
    # PAGE 2: Methodology
    # =================================================================
    page2 = f"""
    <div style='page-break-before:always; font-family:Arial, Helvetica, sans-serif;
                color:{TEXT_MAIN}; line-height:1.55; font-size:10pt;'>
        {_page_header("Methodology", 2, total_pages)}

        {_section_title(3, "Analysis Methodology", PURPLE)}

        <h4 style="color:{TEXT_MAIN}; font-size:10.5pt; margin:10px 0 5px 0;">3.1 Machine Learning Model</h4>
        <p style="text-align:justify; font-size:9.5pt;">
            Crop recommendation is performed using a <b>Random Forest Classifier</b> trained on a
            curated dataset of 2,200 samples across 22 crop types. Input features include soil
            macronutrients (N, P, K), environmental parameters (temperature, humidity, pH), and
            monthly rainfall. The model achieves a cross-validated classification accuracy exceeding
            99% due to the well-separated feature distributions in the training data.
        </p>

        <h4 style="color:{TEXT_MAIN}; font-size:10.5pt; margin:10px 0 5px 0;">3.2 SHAP Explainability</h4>
        <p style="text-align:justify; font-size:9.5pt;">
            Prediction transparency is provided using <b>SHAP (SHapley Additive exPlanations)</b>,
            a game-theory-based approach that assigns contribution values to each input feature.
            SHAP values indicate how much each soil parameter <span style="color:{GREEN};">supports</span>
            or <span style="color:{RED};">opposes</span> the model's prediction for a given crop.
            This enables agronomists to identify which specific soil conditions drive the recommendation.
        </p>

        <h4 style="color:{TEXT_MAIN}; font-size:10.5pt; margin:10px 0 5px 0;">3.3 Weighted Suitability Scoring</h4>
        <p style="text-align:justify; font-size:9.5pt;">
            The land suitability score (0–100%) is derived from a <b>weighted multi-parameter model</b>.
            Each soil parameter is scored based on its deviation from the crop-specific optimal range,
            with a non-linear penalty function (power 1.5) applied to deviations. Parameter weights
            reflect agronomic significance:
        </p>
        <table width="60%" cellspacing="0" cellpadding="5"
               style="font-size:9.5pt; border-collapse:collapse; border:1px solid #e2e8f0; margin:5px auto;">
            <tr style="background-color:{DARK_BG}; color:white;">
                <th style="border:1px solid #e2e8f0; padding:5px;">Parameter</th>
                <th style="border:1px solid #e2e8f0; padding:5px;">Weight</th>
                <th style="border:1px solid #e2e8f0; padding:5px;">Rationale</th>
            </tr>
            <tr><td style="border:1px solid #e2e8f0; padding:5px;">pH</td>
                <td style="border:1px solid #e2e8f0; padding:5px; text-align:center; font-weight:bold;">2.0</td>
                <td style="border:1px solid #e2e8f0; padding:5px; font-size:8.5pt;">Primary nutrient availability driver</td></tr>
            <tr><td style="border:1px solid #e2e8f0; padding:5px;">Humidity / Temperature</td>
                <td style="border:1px solid #e2e8f0; padding:5px; text-align:center; font-weight:bold;">1.5</td>
                <td style="border:1px solid #e2e8f0; padding:5px; font-size:8.5pt;">Environmental growth factors</td></tr>
            <tr><td style="border:1px solid #e2e8f0; padding:5px;">Nitrogen (N)</td>
                <td style="border:1px solid #e2e8f0; padding:5px; text-align:center; font-weight:bold;">1.2</td>
                <td style="border:1px solid #e2e8f0; padding:5px; font-size:8.5pt;">Critical for vegetative growth</td></tr>
            <tr><td style="border:1px solid #e2e8f0; padding:5px;">Phosphorus / Potassium</td>
                <td style="border:1px solid #e2e8f0; padding:5px; text-align:center; font-weight:bold;">1.0</td>
                <td style="border:1px solid #e2e8f0; padding:5px; font-size:8.5pt;">Essential macronutrients</td></tr>
        </table>

        <h4 style="color:{TEXT_MAIN}; font-size:10.5pt; margin:10px 0 5px 0;">3.4 Spatial Interpolation</h4>
        <p style="text-align:justify; font-size:9.5pt;">
            Discrete sampling data points are spatially interpolated using <b>linear barycentric
            interpolation</b> (scipy.griddata) to produce continuous heatmap overlays. A distance-based
            fade mask (cKDTree) ensures visualization accuracy degrades gracefully beyond the convex
            hull of sampled points, preventing extrapolation artifacts.
        </p>

        <h4 style="color:{TEXT_MAIN}; font-size:10.5pt; margin:10px 0 5px 0;">3.5 Rainfall Data</h4>
        <p style="text-align:justify; font-size:9.5pt;">
            Monthly rainfall estimates are dynamically retrieved from the <b>Open-Meteo Historical
            Weather API</b> based on the centroid coordinates of the survey area. The system computes
            a 12-month rolling average to account for seasonal variability. A cached fallback value
            of 200 mm/month is used when the API is unreachable.
        </p>
    </div>
    {_page_footer(fn, 2, total_pages)}"""

    # =================================================================
    # PAGE 3: SHAP Prediction Explainability
    # =================================================================
    shap_img = ""
    if shap_chart_b64:
        shap_img = f"""
        <div style="text-align:center; margin:10px 0; padding:8px;
                    background:#f8fafc; border:1px solid #e2e8f0; border-radius:4px;">
            <img src="data:image/png;base64,{shap_chart_b64}"
                 style="max-width:95%; height:auto; max-height:340px;">
        </div>"""
    else:
        shap_img = f"<p style='color:{TEXT_MUTED}; font-style:italic;'>SHAP visualization not available. Execute prediction before exporting.</p>"

    page3 = f"""
    <div style='page-break-before:always; font-family:Arial, Helvetica, sans-serif;
                color:{TEXT_MAIN}; line-height:1.55; font-size:10pt;'>
        {_page_header("AI Explainability", 3, total_pages)}

        {_section_title(4, f"Prediction Explainability — {target_crop.upper()}", PURPLE)}
        <p style="font-size:9.5pt; text-align:justify;">
            The waterfall chart below illustrates the contribution of each soil parameter to the
            model's prediction for <b>{target_crop.upper()}</b>. Features shown in
            <b style="color:{GREEN};">green</b> increase the prediction probability, while features in
            <b style="color:{RED};">red</b> decrease it. The base value represents the average model
            output across all training samples, and the final prediction is the sum of the base value
            plus all individual SHAP contributions.
        </p>
        {shap_img}
        <p style="font-size:8.5pt; color:{TEXT_MUTED}; text-align:justify; margin-top:8px;
                  background:#fefce8; padding:8px; border:1px solid #fde68a; border-radius:4px;">
            <b>Interpretation Guide:</b> Long green bars indicate parameters that strongly support
            the prediction. Long red bars indicate parameters that significantly hinder suitability.
            If a key nutrient shows a red bar, correcting that parameter (see Section 5) is expected
            to improve the prediction confidence.
        </p>
    </div>
    {_page_footer(fn, 3, total_pages)}"""

    # =================================================================
    # PAGE 4: Action Plan & Cost Estimation
    # =================================================================
    n_avg, p_avg, k_avg = stats['n'][2], stats['p'][2], stats['k'][2]
    t_avg, h_avg, ph_avg = stats['temp'][2], stats['hum'][2], stats['ph'][2]

    dss_rows = (
        _dss_row("Nitrogen (N)", "n", "mg/kg", n_avg,
                 param_config['n']['opt_min'], param_config['n']['opt_max'],
                 "Apply nitrogen-rich fertilizer (e.g., Urea at 46% N). Consider supplementing with organic compost.",
                 "Reduce nitrogen input. Risk of leaching and groundwater contamination.",
                 commodity_data) +
        _dss_row("Phosphorus (P)", "p", "mg/kg", p_avg,
                 param_config['p']['opt_min'], param_config['p']['opt_max'],
                 "Apply DAP fertilizer (36% P₂O₅). Add organic matter to improve phosphorus bioavailability.",
                 "Reduce phosphate application. Excess P can induce Zn/Fe deficiency.",
                 commodity_data) +
        _dss_row("Potassium (K)", "k", "mg/kg", k_avg,
                 param_config['k']['opt_min'], param_config['k']['opt_max'],
                 "Apply MOP fertilizer (60% K₂O). Critical for stomatal regulation and disease resistance.",
                 "Limit potassium fertilizer. Excess K interferes with Mg/Ca absorption.",
                 commodity_data) +
        _dss_row("Temperature", "temp", "°C", t_avg,
                 param_config['temp']['opt_min'], param_config['temp']['opt_max'],
                 "Apply mulching or protective covers. Consider microclimate management strategies.",
                 "Implement shade netting or adjust planting schedule to cooler periods.",
                 commodity_data) +
        _dss_row("Moisture", "hum", "%", h_avg,
                 param_config['hum']['opt_min'], param_config['hum']['opt_max'],
                 "Increase irrigation frequency. Inspect drainage infrastructure for blockages.",
                 "Improve drainage channels. Consider raised bed cultivation technique.",
                 commodity_data) +
        _dss_row("Soil pH", "ph", "—", ph_avg,
                 param_config['ph']['opt_min'], param_config['ph']['opt_max'],
                 "Apply agricultural lime (dolomite powder) to raise pH. Re-test after 4–6 weeks.",
                 "Apply elemental sulfur or ammonium sulfate to lower pH gradually.",
                 commodity_data)
    )

    page4 = f"""
    <div style='page-break-before:always; font-family:Arial, Helvetica, sans-serif;
                color:{TEXT_MAIN}; line-height:1.55; font-size:10pt;'>
        {_page_header("Action Plan", 4, total_pages)}

        {_section_title(5, "Corrective Action Plan & Cost Estimation", YELLOW)}
        <p style="font-size:9.5pt; text-align:justify; margin-bottom:8px;">
            The following table presents parameter-specific corrective actions based on the gap
            between measured field averages and crop-optimal ranges. Cost estimates are calculated
            using current fertilizer market prices (editable via <code>commodity_prices.json</code>).
        </p>
        <table width="100%" cellspacing="0" cellpadding="0"
               style="font-size:9pt; border-collapse:collapse; border:1px solid #e2e8f0;">
            <tr style="background-color:{DARK_BG}; color:white; text-align:left;">
                <th style="border:1px solid #e2e8f0; padding:6px; width:15%;">Parameter</th>
                <th style="border:1px solid #e2e8f0; padding:6px; width:9%;">Current</th>
                <th style="border:1px solid #e2e8f0; padding:6px; width:11%;">Optimal</th>
                <th style="border:1px solid #e2e8f0; padding:6px; width:7%;">Status</th>
                <th style="border:1px solid #e2e8f0; padding:6px; width:38%;">Recommended Action</th>
                <th style="border:1px solid #e2e8f0; padding:6px; width:15%;">Est. Cost</th>
            </tr>
            {dss_rows}
        </table>
    </div>
    {_page_footer(fn, 4, total_pages)}"""

    # =================================================================
    # PAGE 5: ROI Analysis (conditional)
    # =================================================================
    page5 = ""
    roi_page_num = 5

    if has_roi:
        yd = crop_yields[crop_key]
        opt_yield = yd['yield_ton_per_ha']
        price_ton = yd['price_per_ton_usd']
        data_src = yd.get('source', 'FAO/BPS Estimates')

        target_suit = min(95.0, avg_suit + 20)
        current_yield = opt_yield * (avg_suit / 100.0)
        improved_yield = opt_yield * (target_suit / 100.0)
        curr_rev = current_yield * price_ton
        impr_rev = improved_yield * price_ton
        rev_increase = impr_rev - curr_rev

        total_corr, cost_details = _calc_correction_cost(stats, param_config, commodity_data)
        net_benefit = rev_increase - total_corr
        roi_pct = (net_benefit / total_corr * 100) if total_corr > 0 else float('inf') if rev_increase > 0 else 0
        roi_color = GREEN if roi_pct > 0 else RED
        roi_display = f"{roi_pct:,.1f}%" if roi_pct != float('inf') else "∞ (no cost required)"

        cost_rows = ""
        for aname, kg, cost in cost_details:
            cost_rows += f"""
            <tr>
                <td style="border:1px solid #e2e8f0; padding:5px;">{aname}</td>
                <td style="border:1px solid #e2e8f0; padding:5px; text-align:center;">{kg:.1f} kg</td>
                <td style="border:1px solid #e2e8f0; padding:5px; text-align:right; font-weight:bold;">{cost:,.2f} USD</td>
            </tr>"""
        if not cost_rows:
            cost_rows = f"<tr><td colspan='3' style='border:1px solid #e2e8f0; padding:8px; text-align:center; color:{GREEN};'>All parameters within optimal range — no correction cost required.</td></tr>"

        page5 = f"""
        <div style='page-break-before:always; font-family:Arial, Helvetica, sans-serif;
                    color:{TEXT_MAIN}; line-height:1.55; font-size:10pt;'>
            {_page_header("ROI Analysis", 5, total_pages)}

            {_section_title(6, "Return on Investment Analysis", GREEN)}
            <p style="font-size:9.5pt; text-align:justify;">
                This section estimates the financial return from implementing the corrective actions
                outlined in Section 5. Revenue projections are based on crop yield data from
                <b>{data_src}</b> and current market prices. The suitability improvement is
                conservatively estimated at +20 percentage points (capped at 95%).
            </p>

            <h4 style="color:{TEXT_MAIN}; font-size:10pt; margin:10px 0 5px 0;">6.1 Revenue Projection</h4>
            <table width="100%" cellspacing="0" cellpadding="6"
                   style="font-size:9.5pt; border-collapse:collapse; border:1px solid #e2e8f0; margin-bottom:12px;">
                <tr style="background-color:{DARK_BG}; color:white;">
                    <th style="border:1px solid #e2e8f0;">Metric</th>
                    <th style="border:1px solid #e2e8f0; text-align:center;">Current</th>
                    <th style="border:1px solid #e2e8f0; text-align:center;">Projected</th>
                    <th style="border:1px solid #e2e8f0; text-align:center;">Delta</th>
                </tr>
                <tr>
                    <td style="border:1px solid #e2e8f0; padding:5px;">Land Suitability Score</td>
                    <td style="border:1px solid #e2e8f0; text-align:center;">{avg_suit:.1f}%</td>
                    <td style="border:1px solid #e2e8f0; text-align:center; color:{GREEN}; font-weight:bold;">{target_suit:.1f}%</td>
                    <td style="border:1px solid #e2e8f0; text-align:center; color:{BRAND_COLOR};">+{target_suit - avg_suit:.1f}%</td>
                </tr>
                <tr>
                    <td style="border:1px solid #e2e8f0; padding:5px;">Estimated Yield (ton/ha)</td>
                    <td style="border:1px solid #e2e8f0; text-align:center;">{current_yield:.2f}</td>
                    <td style="border:1px solid #e2e8f0; text-align:center; font-weight:bold;">{improved_yield:.2f}</td>
                    <td style="border:1px solid #e2e8f0; text-align:center; color:{GREEN};">+{improved_yield - current_yield:.2f}</td>
                </tr>
                <tr>
                    <td style="border:1px solid #e2e8f0; padding:5px;">Gross Revenue (USD/ha)</td>
                    <td style="border:1px solid #e2e8f0; text-align:center;">{curr_rev:,.2f}</td>
                    <td style="border:1px solid #e2e8f0; text-align:center; font-weight:bold;">{impr_rev:,.2f}</td>
                    <td style="border:1px solid #e2e8f0; text-align:center; color:{GREEN};">+{rev_increase:,.2f}</td>
                </tr>
                <tr style="background:#f8fafc;">
                    <td style="border:1px solid #e2e8f0; padding:5px;"><b>Reference Price</b></td>
                    <td colspan="3" style="border:1px solid #e2e8f0; text-align:center;">
                        {price_ton:,.0f} USD/ton &nbsp;|&nbsp; Optimal yield potential: {opt_yield:.1f} ton/ha</td>
                </tr>
            </table>

            <h4 style="color:{TEXT_MAIN}; font-size:10pt; margin:10px 0 5px 0;">6.2 Correction Cost Breakdown</h4>
            <table width="100%" cellspacing="0" cellpadding="5"
                   style="font-size:9.5pt; border-collapse:collapse; border:1px solid #e2e8f0; margin-bottom:10px;">
                <tr style="background-color:{DARK_BG}; color:white;">
                    <th style="border:1px solid #e2e8f0;">Corrective Action</th>
                    <th style="border:1px solid #e2e8f0;">Quantity</th>
                    <th style="border:1px solid #e2e8f0;">Cost/Ha</th>
                </tr>
                {cost_rows}
                <tr style="background:#f1f5f9; font-weight:bold;">
                    <td colspan="2" style="border:1px solid #e2e8f0; padding:6px; text-align:right;">Total Correction Cost:</td>
                    <td style="border:1px solid #e2e8f0; padding:6px; text-align:right; color:{RED};">{total_corr:,.2f} USD/ha</td>
                </tr>
            </table>

            <div style="background:#f8fafc; border:2px solid {roi_color}; border-radius:6px;
                        padding:12px; text-align:center; margin-top:8px;">
                <span style="font-size:10pt; color:{TEXT_MUTED};">Net Benefit per Hectare</span><br>
                <span style="font-size:18pt; font-weight:bold; color:{roi_color};">{net_benefit:,.2f} USD</span><br>
                <span style="font-size:13pt; color:{roi_color}; font-weight:bold;">ROI: {roi_display}</span>
            </div>
            <p style="font-size:8pt; color:{TEXT_LIGHT}; text-align:center; margin-top:6px;">
                Yield and price data sourced from {data_src}. Editable via <code>crop_yields.json</code>.
            </p>
        </div>
        {_page_footer(fn, 5, total_pages)}"""

    # =================================================================
    # FINAL PAGE: Disclaimer & Data Sources
    # =================================================================
    disclaimer_page_num = 6 if has_roi else 5

    page_disclaimer = f"""
    <div style='page-break-before:always; font-family:Arial, Helvetica, sans-serif;
                color:{TEXT_MAIN}; line-height:1.55; font-size:10pt;'>
        {_page_header("Disclaimer", disclaimer_page_num, total_pages)}

        {_section_title(6 if not has_roi else 7, "Disclaimer & Limitations", RED)}
        <div style="background:#fef2f2; border:1px solid #fecaca; border-radius:4px;
                    padding:12px; font-size:9.5pt; text-align:justify;">
            <p style="margin:0 0 8px 0;">
                <b>IMPORTANT:</b> This report is generated by an automated decision support system
                and is intended for <b>informational and advisory purposes only</b>. The analyses,
                predictions, and recommendations contained herein should not be treated as definitive
                agronomic prescriptions.
            </p>
            <p style="margin:0 0 8px 0;">
                <b>Model Limitations:</b> The Random Forest classifier was trained on the Kaggle
                "Crop Recommendation Dataset" which may not fully represent local soil and climatic
                conditions specific to your region. Prediction accuracy in field conditions may
                differ from laboratory-validated results.
            </p>
            <p style="margin:0 0 8px 0;">
                <b>Financial Estimates:</b> ROI calculations and cost estimations are based on
                reference commodity prices and standardized yield data from FAO/BPS publications.
                Actual costs may vary depending on local market conditions, supplier pricing,
                application methods, labor costs, and seasonal factors.
            </p>
            <p style="margin:0;">
                <b>Recommendation:</b> Users are strongly advised to validate these findings with
                a certified agronomist or soil scientist before implementing any corrective actions.
                Soil laboratory testing is recommended to confirm field sensor readings.
            </p>
        </div>

        {_section_title(7 if not has_roi else 8, "Data Sources & References")}
        <table width="100%" cellspacing="0" cellpadding="6"
               style="font-size:9pt; border-collapse:collapse; border:1px solid #e2e8f0;">
            <tr style="background-color:{DARK_BG}; color:white;">
                <th style="border:1px solid #e2e8f0; width:30%;">Component</th>
                <th style="border:1px solid #e2e8f0;">Source / Reference</th>
            </tr>
            <tr>
                <td style="border:1px solid #e2e8f0; padding:5px;">ML Training Data</td>
                <td style="border:1px solid #e2e8f0; padding:5px;">Kaggle — Crop Recommendation Dataset (2,200 samples, 22 crops)</td>
            </tr>
            <tr>
                <td style="border:1px solid #e2e8f0; padding:5px;">Rainfall Data</td>
                <td style="border:1px solid #e2e8f0; padding:5px;">Open-Meteo Historical Weather API (archive-api.open-meteo.com)</td>
            </tr>
            <tr>
                <td style="border:1px solid #e2e8f0; padding:5px;">Crop Yield Estimates</td>
                <td style="border:1px solid #e2e8f0; padding:5px;">FAO Statistical Database / BPS Indonesia (2023)</td>
            </tr>
            <tr>
                <td style="border:1px solid #e2e8f0; padding:5px;">Explainability Framework</td>
                <td style="border:1px solid #e2e8f0; padding:5px;">Lundberg & Lee (2017). "A Unified Approach to Interpreting Model Predictions." NeurIPS.</td>
            </tr>
            <tr>
                <td style="border:1px solid #e2e8f0; padding:5px;">Suitability Scoring</td>
                <td style="border:1px solid #e2e8f0; padding:5px;">Weighted parametric model with non-linear deviation penalty (TERRA-CORE v2.0)</td>
            </tr>
        </table>

        <div style="margin-top:20px; text-align:center; padding:15px; background:#f8fafc;
                    border:1px solid #e2e8f0; border-radius:4px;">
            <span style="font-size:10pt; color:{TEXT_MUTED};">
                <b>TERRA-CORE</b> — Technical Environmental Resource & Terrain Analysis for Crop Optimization and Recommendation Engine
            </span><br>
            <span style="font-size:9pt; color:{TEXT_LIGHT};">
                Developed by R2C Team — Faculty of Electronics &amp; Computer Engineering<br>
                Satya Wacana Christian University, Salatiga, Indonesia
            </span>
        </div>
    </div>
    {_page_footer(fn, disclaimer_page_num, total_pages)}"""

    # =================================================================
    # Combine
    # =================================================================
    full_html = f"""
    <html><head>
        <style>
            @media print {{
                body {{ margin:0; padding:0; }}
            }}
            code {{ background:#f1f5f9; padding:1px 4px; border-radius:3px; font-size:8.5pt; color:#334155; }}
        </style>
    </head><body style="font-family: Arial, Helvetica, sans-serif;">
        {page1}
        {page2}
        {page3}
        {page4}
        {page5}
        {page_disclaimer}
    </body></html>
    """
    return full_html
