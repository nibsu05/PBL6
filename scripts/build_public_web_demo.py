"""Build the public map using only source assets and the approved ward snapshot."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "demo/station_map"
DATA_ORIGIN = "https://pbl6-mua-danang-demo.iaht3205.chatgpt.site"
EXPECTED_PERIODS = [f"h{n}" for n in range(1, 7)] + [f"d{n}" for n in range(1, 4)]
SITE_ASSETS = (
    "map.css", "portal.css", "explore.css", "areas.css",
    "published-forecast.js", "areas.js", "timeline.js", "map.js",
)


def download_public_assets():
    assets = {}
    for name in ("pbl6-forecast.json", "wards.json", "outline.json"):
        with urlopen(f"{DATA_ORIGIN}/{name}", timeout=30) as response:
            assets[name] = json.load(response)
    snapshot = assets["pbl6-forecast.json"]
    wards = assets["wards.json"]
    outline = assets["outline.json"]
    if snapshot.get("product") != "pbl6_ward_forecast" or snapshot.get("schema_version") != 1:
        raise ValueError("Unexpected public PBL6 snapshot format")
    if [window["key"] for window in snapshot["periods"]] != EXPECTED_PERIODS:
        raise ValueError("Expected all nine public forecast periods")
    if wards.get("type") != "FeatureCollection" or outline.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("Expected publicly served ward geometries")
    codes = {str(feature["properties"]["code"]) for feature in wards["features"]}
    if len(codes) != len(wards["features"]) or len(codes) != snapshot["total_areas"]:
        raise ValueError("Ward coverage does not match the forecast snapshot")
    for window in snapshot["periods"] + snapshot["observed_days"]:
        for row in window["rows"]:
            if set(row) != {"code", "rainfall_mm", "available", "expected"} or str(row["code"]) not in codes:
                raise ValueError("Expected aggregated ward rows")
    return assets


def public_html():
    html = (SOURCE / "index.html").read_text(encoding="utf-8")
    original = '<script defer src="/portal.js"></script>'
    if html.count(original) != 1:
        raise ValueError("Expected one portal script in the shared map template")
    html = html.replace(original, '<script defer src="/published-forecast.js"></script>')
    html = re.sub(r'((?:src|href)=")/(?!/)', r'\1./', html)
    return html


def build():
    output = ROOT / "_site"
    data = download_public_assets()
    html = public_html()
    output.mkdir(exist_ok=True)
    if any(p.name not in (*SITE_ASSETS, *data, "index.html", "deploy-version.json") for p in output.iterdir()):
        raise ValueError("Build output contains unexpected files")
    (output / "index.html").write_text(html, encoding="utf-8")
    for name in SITE_ASSETS:
        shutil.copyfile(SOURCE / name, output / name)
    for name, payload in data.items():
        (output / name).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":"),
                                              allow_nan=False), encoding="utf-8")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    (output / "deploy-version.json").write_text(json.dumps({"commit": revision}), encoding="utf-8")
    print(f"Built {len(SITE_ASSETS) + len(data) + 2} public files in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    build()
