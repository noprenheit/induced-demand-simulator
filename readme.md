# Induced Demand Simulator

<img width="400" height="400" alt="image" src="https://github.com/user-attachments/assets/e5e81a95-c01d-4123-82c9-2a9cced4789c" />

## Setup

```bash
git clone
cd learning-systems
python3 -m venv .venv
source .venv/bin/activate
python3 induced_demand.py
```

## Controls

- **Space**: Widen all roads
- **q/a**: North +/-
- **w/s**: East +/-
- **e/d**: South +/-
- **r/f**: West +/-

## Quick Configuration Guide

Adjust these values in `induced_demand.py` to customize the simulation:

- **CAR_CAP**: Maximum number of cars allowed (default: 400)
- **BASE_ARRIVAL_RATE**: Base spawn rate of cars (default: 0.2)
- **MAX_ARRIVAL_RATE**: Max extra spawn rate from demand (default: 3.5)
- **MAX_SPEED**: Maximum speed in m/s (default: 30.0, ~108 km/h)
- **CORNER_SPEED_LIMIT**: Speed limit in corners (default: 15.0)
- **ACCEL**: Acceleration rate (default: 2.0)
- **BRAKING**: Braking comfort factor (default: 3.0)
- **SAFE_GAP**: Time headway in seconds (default: 1.5)
- **BOTTLENECK_MAX_LANES**: Max lanes on bottleneck side (default: 2)
- **DEMAND_ELASTICITY**: Sensitivity of demand to capacity (default: 2.5)
