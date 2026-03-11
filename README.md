# Tactile Kit

A robot-agnostic tactile sensor for grippers. Two TMAG5273 Hall-effect sensors on a Teensy 4.1 detect contact, grip, and empty-close events at ~400 Hz. All signal processing runs in Python — the firmware just streams raw data.

Works with most grippers — just tape it on.

![Grip cycle](grip_cycle.gif)

## How it works

Each finger pad has a small magnet embedded in a flexible TPU dome, positioned above a TMAG5273 3-axis Hall-effect sensor. When force is applied to the pad, the dome deflects and the magnetic field changes. The sensor measures this on three axes — Z (normal to the pad surface) gives normal force, while X and Y give shear.

Key discovery: **real contact with an object always produces a positive normal force**. Empty closes (fingers touching each other) produce negative normals. This single polarity check eliminates an entire class of false positives.

## Quick start

### 1. Flash the firmware

```bash
# Requires PlatformIO
cd firmware
pio run -t upload
```

The Teensy boots and immediately streams CSV over USB serial at 1 Mbaud:
```
teensy_us,lx,ly,lz,rx,ry,rz
```

### 2. Install Python dependencies

```bash
pip install pyserial matplotlib
```

### 3. Record a session

```bash
python python/tactile_session.py
```

On startup:
1. Hold the sensor pads still (no contact)
2. Press Enter to calibrate
3. The system collects 500 samples, validates they're quiescent, and computes a baseline
4. Streaming begins — touch the pads and watch flag transitions in the terminal

Press Ctrl+C to stop. Session data is saved to `sessions/<timestamp>/`.

### 4. Plot a session

```bash
python python/plot_session.py sessions/<timestamp>/
```

Four-panel plot showing normals, shear, grip score, and flags over time.

## Output files

Each session produces three files:

| File | Contents |
|------|----------|
| `raw.csv` | `teensy_us, wall_time, lx, ly, lz, rx, ry, rz` — raw sensor readings with synchronized wall-clock timestamps |
| `processed.csv` | Calibrated values and computed flags (see below) |
| `session.json` | Metadata: calibration parameters, noise levels, sync point count, duration |

## Flags

| Flag | Type | Description |
|------|------|-------------|
| `contact` | bool | Debounced. Positive normal exceeds 5-sigma threshold on either sensor |
| `captured` | bool | Both sensors in contact, sustained for 5 samples |
| `closed_empty` | bool | Both normals negative beyond threshold — gripper closed on nothing |
| `grip_score` | float | Average positive normal force, normalized to threshold. 0 = no contact, 1 = threshold, >1 = firm grip |
| `baseline_quality` | float | 1.0 = fresh calibration |
| `state` | enum | `IDLE` / `CONTACT` / `CAPTURED` |

### Baseline drift handling

The TPU dome doesn't snap back instantly after a grip — the sensor signal can stay elevated for 30-60 seconds (hysteresis). Repeated grips also cause gradual baseline drift over longer sessions. Two mechanisms handle this:

**Post-release bump**: On release, the system snapshots the residual signal and temporarily raises the detection baseline. This offset decays exponentially (tau = 10s). Handles the first few seconds after release.

**Auto-recalibration**: After 2 seconds of sustained idle (no contact or closed-empty events), the system starts blending current readings into the baseline using an exponential moving average (tau = 30s). This tracks slow drift from TPU creep and thermal changes across all 6 channels. When auto-recal is active, the post-release bump is cleared since the baseline itself is tracking. Tested stable over 500+ grip cycles (~2 hours) without manual recalibration.

## Hardware

See [hardware/ASSEMBLY.md](hardware/ASSEMBLY.md) for BOM, print settings, and assembly instructions.

### Components

- **Teensy 4.1** — dual I2C buses, one per sensor
- **2x TMAG5273** Hall-effect sensor breakout boards ([SparkFun SEN-23880](https://www.sparkfun.com/products/23880)) — no custom PCB needed
- **2x 3mm disc magnets** — embedded in TPU domes
- **TPU flexure dome** — 1mm wall thickness, MJF or FDM printed
- **PA12 nylon cap** — rigid magnet holder, MJF printed

### Wiring

- Left sensor: Teensy I2C0 (`Wire`) — pins 18 (SDA), 19 (SCL)
- Right sensor: Teensy I2C1 (`Wire1`) — pins 17 (SDA), 16 (SCL)
- Both sensors share 3.3V and GND from the Teensy

## Repo structure

```
tactile_kit/
  firmware/
    platformio.ini        Teensy 4.1 build config
    src/main.cpp          Streaming firmware (~100 lines)
  python/
    tactile_session.py    Session recorder (calibration, clock sync, flags)
    plot_session.py       Matplotlib session plotter
  test/
    test_contact.py       Gripper exercise + live flag monitor
  hardware/
    cap.scad              PA12 magnet cap (OpenSCAD source)
    flexture_dome_1mm.scad  TPU flexure dome (OpenSCAD source)
    ASSEMBLY.md           Build and assembly instructions
  sessions/              Session data (gitignored)
```

## Grip cycle

![Grip cycle](grip_cycle.gif)

10-second capture showing normal force, shear, grip score, and state flags during a grip-release cycle. Note the positive normal spike on contact versus the negative dip on empty close.

## Known limitations

- **One-sided light contact**: At 5-sigma threshold (~40 units), very light touches on one side can be missed. The lagging sensor may sit at +30-44 from hysteresis, leaving little headroom. This is accepted — the sensor reliably detects contact at useful grip forces.
- **Auto-recalibration needs idle time**: The auto-recal requires 2 seconds of continuous idle to activate. If the gripper is constantly in motion with no pauses, drift can accumulate.
- **TPU hysteresis**: The flexible dome material has inherent viscoelastic recovery. The 10-second decay constant is tuned for our specific dome geometry and may need adjustment for different designs.
- **Magnets**: Interacting with magnets or metallic objects can distort the magnetic field, making readings unreliable.

## License

- **Software and firmware**: MIT
- **Hardware** (everything in `hardware/`): [CERN-OHL-P v2](hardware/LICENSE) (permissive)
