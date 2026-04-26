"""
TERRA-CORE Map Renderer
Handles Folium map generation, heatmap overlay, per-point markers, and boundary rendering.
"""

import logging
import base64

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
from scipy.interpolate import griddata
from scipy.spatial import cKDTree, ConvexHull
import folium

from config import (
    TEMP_HTML, TEMP_OVERLAY, LOGO_FILE,
    GRID_RESOLUTION, FADE_RADIUS_DEGREES, MAX_OVERLAY_OPACITY, MAP_MARGIN_DEGREES,
    MAP_DEFAULT_ZOOM, MAP_MAX_ZOOM,
)

logger = logging.getLogger(__name__)


def _build_popup_html(data_point, suitability_score):
    """Build an HTML popup for a single sampling point."""
    soil = data_point['soil']
    lat = data_point['location']['lat']
    lng = data_point['location']['lng']

    def _status_color(val, opt_min, opt_max):
        if opt_min <= val <= opt_max:
            return "#10b981"
        return "#f59e0b" if abs(val - opt_min) < abs(val - opt_max) else "#ef4444"

    rows = ""
    params = [
        ("N",    soil.get('n', 0),    "mg/kg", 40, 255),
        ("P",    soil.get('p', 0),    "mg/kg", 20, 255),
        ("K",    soil.get('k', 0),    "mg/kg", 30, 255),
        ("Temp", soil.get('temp', 0), "°C",    20, 32),
        ("Hum",  soil.get('hum', 0),  "%",     40, 80),
        ("pH",   soil.get('ph', 0),   "",      6.0, 7.5),
        ("EC",   soil.get('ec', 0),   "uS/cm", 200, 1500),
    ]

    for name, val, unit, opt_min, opt_max in params:
        color = _status_color(val, opt_min, opt_max)
        rows += (
            f"<tr>"
            f"<td style='padding:3px 8px; color:#475569;'>{name}</td>"
            f"<td style='padding:3px 8px; text-align:right; font-weight:bold; color:{color};'>"
            f"{val:.1f}</td>"
            f"<td style='padding:3px 8px; color:#94a3b8; font-size:10px;'>{unit}</td>"
            f"</tr>"
        )

    score_color = "#10b981" if suitability_score >= 80 else "#f59e0b" if suitability_score >= 60 else "#ef4444"

    return f"""
    <div style="font-family: Arial, sans-serif; min-width: 180px; padding: 5px;">
        <div style="font-weight: bold; color: #0ea5e9; font-size: 13px; margin-bottom: 6px;
                    border-bottom: 2px solid #0ea5e9; padding-bottom: 4px;">
            Sample Point
        </div>
        <div style="font-size: 10px; color: #64748b; margin-bottom: 6px;">
            {lat:.6f}, {lng:.6f}
        </div>
        <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
            {rows}
        </table>
        <div style="margin-top: 8px; padding: 5px; background: #f1f5f9; border-radius: 4px;
                    text-align: center; font-weight: bold; color: {score_color}; font-size: 13px;">
            Suitability: {suitability_score:.1f}%
        </div>
    </div>
    """


def render_map(raw_data, param_config, current_param_key, suitability_fn,
               use_dark_style=False):
    """Render the Folium map with heatmap overlay, markers, and field boundary.

    Args:
        raw_data:           List of data point dicts.
        param_config:       Current parameter configuration.
        current_param_key:  Selected parameter key.
        suitability_fn:     Callable(data_point) → float suitability score.
        use_dark_style:     If True, uses dark (inverted) map tiles.

    Returns:
        tuple: (html_file_path, avg_value) or (None, None) on failure.
    """
    if len(raw_data) < 3:
        logger.warning("Need at least 3 data points, got %d", len(raw_data))
        return None, None

    try:
        conf = param_config[current_param_key]

        lats = np.array([d['location']['lat'] for d in raw_data])
        lngs = np.array([d['location']['lng'] for d in raw_data])
        vals = np.array([
            suitability_fn(d) if current_param_key == 'suit'
            else d['soil'][current_param_key]
            for d in raw_data
        ])

        avg_val = float(np.mean(vals))

        # ---- Interpolation grid ----
        min_lat, max_lat = min(lats) - MAP_MARGIN_DEGREES, max(lats) + MAP_MARGIN_DEGREES
        min_lng, max_lng = min(lngs) - MAP_MARGIN_DEGREES, max(lngs) + MAP_MARGIN_DEGREES

        grid_x, grid_y = np.meshgrid(
            np.linspace(min_lng, max_lng, GRID_RESOLUTION),
            np.linspace(max_lat, min_lat, GRID_RESOLUTION),
        )
        points = np.column_stack((lngs, lats))
        grid_z = griddata(points, vals, (grid_x, grid_y), method='linear')

        # ---- Fade mask ----
        dist_matrix, _ = cKDTree(points).query(
            np.column_stack((grid_x.ravel(), grid_y.ravel()))
        )
        fade_matrix = (
            np.clip(1.0 - (dist_matrix.reshape(GRID_RESOLUTION, GRID_RESOLUTION)
                           / FADE_RADIUS_DEGREES), 0, 1)
            * MAX_OVERLAY_OPACITY
        )

        # ---- Colormap ----
        cmap = mcolors.LinearSegmentedColormap.from_list("custom", conf['warna'])
        if current_param_key == 'suit':
            norm = mcolors.Normalize(vmin=0, vmax=100)
        elif len(conf['warna']) > 3:
            norm = mcolors.Normalize(vmin=conf['min'], vmax=conf['max'])
        else:
            vmax = conf['opt_max'] if conf['opt_max'] < conf['max'] else conf['max']
            norm = mcolors.Normalize(vmin=conf['min'], vmax=vmax)

        img_rgba = cmap(norm(grid_z))
        img_rgba[np.isnan(grid_z), 3] = 0.0
        img_rgba[..., 3] *= fade_matrix
        plt.imsave(TEMP_OVERLAY, img_rgba)

        # ---- Folium map ----
        center_lat, center_lng = float(np.mean(lats)), float(np.mean(lngs))
        fmap = folium.Map(
            location=[center_lat, center_lng],
            zoom_start=MAP_DEFAULT_ZOOM, max_zoom=MAP_MAX_ZOOM,
            tiles=None, control_scale=True,
        )

        if use_dark_style:
            folium.TileLayer(
                tiles='http://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}',
                attr='Google', max_zoom=MAP_MAX_ZOOM, max_native_zoom=20,
            ).add_to(fmap)
        else:
            folium.TileLayer(
                tiles='http://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}',
                attr='Google Hybrid', max_zoom=MAP_MAX_ZOOM, max_native_zoom=20,
            ).add_to(fmap)

        # ---- Heatmap overlay ----
        folium.raster_layers.ImageOverlay(
            image=TEMP_OVERLAY,
            bounds=[[min_lat, min_lng], [max_lat, max_lng]],
            zindex=1,
        ).add_to(fmap)

        # ---- Per-Point Detail Markers ----
        for d in raw_data:
            score = suitability_fn(d)
            marker_color = '#10b981' if score >= 80 else '#f59e0b' if score >= 60 else '#ef4444'

            popup_html = _build_popup_html(d, score)

            folium.CircleMarker(
                location=[d['location']['lat'], d['location']['lng']],
                radius=7,
                color='white',
                weight=2,
                fill=True,
                fill_color=marker_color,
                fill_opacity=0.9,
                popup=folium.Popup(popup_html, max_width=260),
            ).add_to(fmap)

        # ---- Field boundary (ConvexHull) ----
        try:
            hull = ConvexHull(points)
            hull_points = np.vstack((points[hull.vertices], points[hull.vertices][0]))
            folium.PolyLine(
                locations=[[lat, lon] for lon, lat in hull_points],
                color='#0ea5e9', weight=3, dash_array='5, 5',
            ).add_to(fmap)
        except Exception as e:
            logger.warning("Could not draw ConvexHull boundary: %s", e)

        fmap.save(TEMP_HTML)

        # ---- Inject logo ----
        _inject_logo(TEMP_HTML)

        # ---- Dark mode filter ----
        if use_dark_style:
            with open(TEMP_HTML, 'a') as f:
                f.write(
                    "<style>.leaflet-layer { "
                    "filter: invert(100%) hue-rotate(180deg) brightness(95%) contrast(90%); "
                    "}</style>"
                )

        return TEMP_HTML, avg_val

    except Exception as e:
        logger.exception("Map rendering failed: %s", e)
        return None, None


def render_empty_map():
    """Render a minimal default map centered on Indonesia."""
    fmap = folium.Map(location=[-7.33, 110.5], zoom_start=6, tiles='CartoDB dark_matter')
    fmap.save(TEMP_HTML)
    return TEMP_HTML


def _inject_logo(html_path):
    """Inject the UKSW logo watermark into the map HTML."""
    try:
        import os
        if not os.path.exists(LOGO_FILE):
            return

        with open(LOGO_FILE, 'rb') as img_file:
            logo_b64 = base64.b64encode(img_file.read()).decode('utf-8')

        logo_html = f"""
        <style>
            .logo-container {{
                position: fixed; top: 15px; right: 15px; z-index: 1000;
                padding: 0;
            }}
            .logo-img {{
                width: 75px; height: auto; opacity: 0.7;
                transition: opacity 0.3s ease;
            }}
            .logo-img:hover {{ opacity: 1.0; }}
        </style>
        <div class="logo-container">
            <img src="data:image/png;base64,{logo_b64}" class="logo-img"
                 alt="UKSW Logo" title="Satya Wacana Christian University">
        </div>
        """

        with open(html_path, 'r', encoding='utf-8') as f:
            content = f.read()
        content = content.replace('</body>', logo_html + '</body>')
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(content)

    except Exception as e:
        logger.warning("Failed to inject logo: %s", e)
