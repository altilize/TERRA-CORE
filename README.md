# TERRA-CORE: AgriWand Spatial Soil Dashboard

PyQt5 desktop dashboard that turns GPS-tagged AgriWand soil samples into interactive field heatmaps and recommends crops with a Random Forest model.

<!-- TODO: add demo GIF/screenshot of the map view and a sample PDF report -->

## Overview

TERRA-CORE is the analysis side of the [AgriWand](https://github.com/altilize/AW-GOES-TO-JAPAN) handheld soil probe. It loads AgriWand session files (`dataset/*.json`), interpolates each soil parameter across the surveyed area and overlays the result on a Folium map embedded in the app. A Random Forest classifier trained on the public Crop Recommendation dataset (2,200 samples, 22 crops) suggests the best-matching crops for the field, and the selected crop's typical ranges are then used to score land suitability point by point.

## Features

- **Field heatmaps** for soil moisture, temperature, pH, EC, N, P, K and an overall land suitability score
- **Two rendering styles:** linear interpolation (`scipy.griddata`) or banded isolines, with distance-based fade-out (KD-tree) and a convex-hull field boundary
- **Base maps:** dark canvas or satellite tiles
- **Session comparison:** pick a primary and a comparison dataset to see the change in the parameter average
- **AI crop recommendation:** top-3 crops with class probabilities from the Random Forest
- **Crop-specific optimisation:** choosing a crop sets optimal ranges to the 10th-90th percentile of that crop in the training data and recomputes suitability (0-100 %)
- **Automatic insights:** deficiency / excess messages and red or green alert styling per parameter
- **PDF report export** with summary statistics per parameter

## Architecture

```mermaid
flowchart LR
    AW[AgriWand device] -- session JSON --> DS[(dataset/*.json)]
    DS --> APP[TERRA_dashboard.py]
    CSV[(Crop_recommendation.csv)] --> APP
    RF[(rf_crop_model.joblib<br/>label_encoder.joblib)] --> APP
    APP -- "griddata + matplotlib overlay" --> MAP[Folium map in QWebEngineView]
    APP --> PDF[report/*.pdf]
```

Model input features: `N, P, K, temperature, humidity, ph, rainfall`. The dashboard averages the session's soil readings and uses a fixed rainfall value of 200 mm because the probe has no rainfall sensor.

### Dataset format

Files in `dataset/` are named `DD-MM-YY.json` (or `DD-MM-YYYY.json`) and contain a list of points:

```json
[
  {
    "timestamp": "2026-02-23 02:19:23",
    "soil": {"temp": 22.6, "hum": 41.2, "ph": 6.6, "ec": 18, "n": 0, "p": 1, "k": 2},
    "location": {"lat": -7.33, "lng": 110.50, "valid": true}
  }
]
```

At least three points with valid coordinates are needed to draw a map.

## Tech stack

- **Language:** Python 3
- **UI:** PyQt5, PyQtWebEngine
- **Geospatial / plotting:** Folium, branca, matplotlib, SciPy (griddata, cKDTree, ConvexHull)
- **ML:** scikit-learn 1.6.1 RandomForestClassifier, joblib, pandas, NumPy

## Repository structure

```
TERRA_dashboard.py              Main application
dataset/                        AgriWand session files (sample: 25-02-26.json)
model/
  Crop_recommendation.csv       Training data (N, P, K, temperature, humidity, ph, rainfall, label)
  rf_crop_model.joblib          Trained Random Forest classifier
  label_encoder.joblib          Label encoder for crop names
requirements.txt
```

The training script is not included; the model was trained on `model/Crop_recommendation.csv`.

## Setup

```bash
git clone https://github.com/altilize/TERRA-CORE.git
cd TERRA-CORE
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 TERRA_dashboard.py
```

Run from the repository root so the relative `model/` and `dataset/` paths resolve. Keep scikit-learn at 1.6.1 to load the pickled model without version warnings. To add university and team logos to the PDF report, place `logo/uksw-logo.png` and `logo/r2c-logo.png` in the repository root (PNG files are git-ignored).

## My role

Moses Jaguar Ersaptiarso (R2C UKSW) developed this dashboard, the spatial interpolation pipeline and the crop recommendation integration.
