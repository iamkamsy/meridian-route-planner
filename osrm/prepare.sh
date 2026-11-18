#!/usr/bin/env bash
# Builds the Houston routing graph into /data. Runs inside the OSRM image (debian, as root).
# BBBike has no Houston city extract, so this takes the doc's fallback:
# Geofabrik's Texas extract (~730 MB), cut to a Houston box with osmium.
set -euo pipefail
cd /data

if [ -f houston.osrm.mldgr ]; then
  echo "Houston graph already built, skipping."
  exit 0
fi

TEXAS_URL="https://download.geofabrik.de/north-america/us/texas-latest.osm.pbf"
HOUSTON_BBOX="-95.72,29.46,-95.02,30.06"  # min lng, min lat, max lng, max lat (~30 km around downtown)

# The OSRM image ships without a downloader or osmium.
apt-get update -qq
apt-get install -y -qq --no-install-recommends ca-certificates curl osmium-tool

curl -fL -o texas.osm.pbf "$TEXAS_URL"
osmium extract --bbox "$HOUSTON_BBOX" --overwrite -o houston.osm.pbf texas.osm.pbf
rm texas.osm.pbf

osrm-extract -p /opt/car.lua houston.osm.pbf
osrm-partition houston.osrm
osrm-customize houston.osrm
rm houston.osm.pbf
echo "Houston graph ready."
