#!/bin/bash
set -e

cd /home/ardupilot/ardupilot

exec python3 Tools/autotest/sim_vehicle.py \
  -v ArduCopter \
  -f quad \
  --no-rebuild \
  --no-mavproxy \
  -l 56.9460,24.1059,0,0 \
  --out=tcpin:0.0.0.0:5760 \
  --out=tcpin:0.0.0.0:5761 \
  --out=udp:0.0.0.0:14550