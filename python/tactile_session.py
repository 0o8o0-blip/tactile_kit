#!/usr/bin/env python3
"""
Tactile Kit — Session Recorder

Connects to a Teensy 4.1 streaming dual TMAG5273 data, produces:
  - raw.csv        : teensy_us, wall_time, lx, ly, lz, rx, ry, rz
  - processed.csv  : wall_time, ln, rn, lsx, lsy, rsx, rsy,
                       contact, captured, closed_empty,
                      contact, captured, closed_empty,
                      grip_score, baseline_quality, state
  - session.json   : metadata, calibration events, drift warnings

Time sync: On every sample we check if the serial buffer is empty. When it is,
the next readline() has minimal USB latency, giving a tight (teensy_us, wall_time)
sync point.  A running linear regression over all sync points maps teensy_us →
wall_time for every row, correcting for USB jitter and clock drift.

Usage:
    python tactile_session.py [--port /dev/ttyACM0] [--session-dir sessions/]
"""

import argparse
import csv
import json
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

import serial


# =============================================================================
# Constants
# =============================================================================

BAUD = 1_000_000
SIGMA_CONTACT = 5        # n-sigma for contact detection (on normal axis)
CONTACT_CONFIRM = 10     # consecutive samples to confirm contact
CAPTURE_CONFIRM = 5      # consecutive samples of both-contact to confirm captured

RELEASE_DECAY_TAU_S = 10.0        # exponential decay time constant for post-release baseline
RELEASE_DECAY_RATE = 400          # approx sample rate for computing per-sample decay

RECAL_IDLE_MIN = 800              # consecutive idle samples before auto-recal starts (~2s at 400Hz)
RECAL_TAU_S = 30.0                # EMA time constant for auto-recal (slow blend)
RECAL_RATE = 400                  # approx sample rate for auto-recal alpha

CALIBRATION_WINDOW = 500          # samples for initial calibration
CALIBRATION_MAX_STD = 50          # max std to accept calibration (reject if noisy)
DRIFT_WARN_FACTOR = 3.0           # warn if baseline shifts by this * initial noise


# =============================================================================
# Data types
# =============================================================================

class State(Enum):
    IDLE = "IDLE"
    CONTACT = "CONTACT"
    CAPTURED = "CAPTURED"


@dataclass
class Baseline:
    lx: float = 0.0
    ly: float = 0.0
    lz: float = 0.0
    rx: float = 0.0
    ry: float = 0.0
    rz: float = 0.0
    noise_ln: float = 1.0   # std of left normal during calibration
    noise_rn: float = 1.0   # std of right normal during calibration
    noise_shear: float = 1.0  # max std across shear channels
    sample_count: int = 0
    timestamp: float = 0.0

    @property
    def contact_thresh(self):
        return SIGMA_CONTACT * max(self.noise_ln, self.noise_rn)


@dataclass
class SessionMeta:
    start_time: str = ""
    port: str = ""
    boot_message: str = ""
    calibrations: list = field(default_factory=list)
    drift_warnings: list = field(default_factory=list)
    total_samples: int = 0
    duration_s: float = 0.0


# =============================================================================
# Clock sync — linear regression over (teensy_us, wall_time) sync points
# =============================================================================

class ClockSync:
    """Incrementally fits wall_time = a * teensy_us + b using sync points."""

    def __init__(self):
        self._n = 0
        self._sx = 0.0   # sum of teensy_us
        self._sy = 0.0   # sum of wall_time
        self._sxx = 0.0  # sum of teensy_us^2
        self._sxy = 0.0  # sum of teensy_us * wall_time
        self._a = 1e-6   # initial guess: 1 us = 1e-6 s
        self._b = 0.0

    def add_point(self, teensy_us: int, wall_time: float):
        x = float(teensy_us)
        y = wall_time
        self._n += 1
        self._sx += x
        self._sy += y
        self._sxx += x * x
        self._sxy += x * y

        if self._n == 1:
            # First point: set offset, keep slope guess
            self._b = y - self._a * x
        elif self._n >= 2:
            denom = self._n * self._sxx - self._sx * self._sx
            if abs(denom) > 1e-10:
                self._a = (self._n * self._sxy - self._sx * self._sy) / denom
                self._b = (self._sy - self._a * self._sx) / self._n

    def convert(self, teensy_us: int) -> float:
        return self._a * float(teensy_us) + self._b

    @property
    def count(self) -> int:
        return self._n


# =============================================================================
# Calibration
# =============================================================================

def compute_baseline(samples: list[tuple]) -> Baseline:
    """Compute baseline from a list of raw sample tuples."""
    import statistics

    n = len(samples)
    if n < 10:
        raise ValueError(f"Need at least 10 samples for calibration, got {n}")

    # Indices 1-6 are lx, ly, lz, rx, ry, rz
    indices = {R_LX: "lx", R_LY: "ly", R_LZ: "lz", R_RX: "rx", R_RY: "ry", R_RZ: "rz"}
    means = {i: statistics.mean(s[i] for s in samples) for i in indices}
    stds = {i: statistics.stdev(s[i] for s in samples) for i in indices}

    return Baseline(
        lx=means[R_LX], ly=means[R_LY], lz=means[R_LZ],
        rx=means[R_RX], ry=means[R_RY], rz=means[R_RZ],
        noise_ln=stds[R_LZ],
        noise_rn=stds[R_RZ],
        noise_shear=max(stds[R_LX], stds[R_LY], stds[R_RX], stds[R_RY]),
        sample_count=n,
        timestamp=time.time(),
    )


def validate_calibration(samples: list[tuple]) -> tuple[bool, str]:
    """Check if calibration samples look quiescent."""
    import statistics

    idx_names = [(R_LX, "lx"), (R_LY, "ly"), (R_LZ, "lz"),
                 (R_RX, "rx"), (R_RY, "ry"), (R_RZ, "rz")]
    for idx, name in idx_names:
        std = statistics.stdev(s[idx] for s in samples)
        if std > CALIBRATION_MAX_STD:
            return False, f"Channel {name} too noisy (std={std:.1f} > {CALIBRATION_MAX_STD})"

    return True, "ok"


# =============================================================================
# Flag computation
# =============================================================================

@dataclass
class FlagState:
    """Mutable state for flag computation across samples."""
    state: State = State.IDLE
    capture_count: int = 0
    contact_count: int = 0       # debounce counter for contact
    contact_debounced: bool = False
    # Post-release baseline bump: offsets that decay exponentially
    release_offset_ln: float = 0.0
    release_offset_rn: float = 0.0
    # Auto-recalibration: idle tracking
    idle_count: int = 0          # consecutive idle samples
    recal_active: bool = False   # true once idle_count >= RECAL_IDLE_MIN
    recal_updates: int = 0       # total auto-recal updates applied
    _decay_alpha: float = field(default=0.0, init=False)
    _recal_alpha: float = field(default=0.0, init=False)

    def __post_init__(self):
        import math
        self._decay_alpha = 1.0 - math.exp(-1.0 / (RELEASE_DECAY_TAU_S * RELEASE_DECAY_RATE))
        self._recal_alpha = 1.0 - math.exp(-1.0 / (RECAL_TAU_S * RECAL_RATE))


def compute_flags(raw: tuple, baseline: Baseline, fs: FlagState) -> dict:
    """Compute calibrated values and flags for one sample.

    Contact: requires POSITIVE normal force (compression into pad).
    Captured: both sides in contact, sustained for CAPTURE_CONFIRM samples.
    Closed-empty: both normals significantly negative (no object).
    """
    # Calibrated values (baseline-subtracted)
    ln = raw[R_LZ] - baseline.lz
    rn = raw[R_RZ] - baseline.rz
    lsx = raw[R_LX] - baseline.lx
    lsy = raw[R_LY] - baseline.ly
    rsx = raw[R_RX] - baseline.rx
    rsy = raw[R_RY] - baseline.ry

    ct = baseline.contact_thresh

    # --- Decay post-release offsets ---
    fs.release_offset_ln *= (1.0 - fs._decay_alpha)
    fs.release_offset_rn *= (1.0 - fs._decay_alpha)

    # --- Effective normals for contact detection (offset-corrected) ---
    ln_eff = ln - fs.release_offset_ln
    rn_eff = rn - fs.release_offset_rn

    # --- Raw contact detection (pre-debounce) ---
    contact_left_raw = ln_eff > ct
    contact_right_raw = rn_eff > ct
    contact_raw = contact_left_raw or contact_right_raw

    # --- Debounce contact ---
    if contact_raw:
        fs.contact_count = min(fs.contact_count + 1, CONTACT_CONFIRM)
        if fs.contact_count >= CONTACT_CONFIRM:
            fs.contact_debounced = True
    else:
        fs.contact_count = max(fs.contact_count - 1, 0)
        if fs.contact_count == 0:
            fs.contact_debounced = False

    contact = fs.contact_debounced

    # --- Closed empty: both normals negative beyond threshold ---
    closed_empty = (ln < -ct) and (rn < -ct)

    # --- Grip score: average positive normal force, normalized to threshold ---
    pos_ln = max(ln, 0)
    pos_rn = max(rn, 0)
    grip_score = (pos_ln + pos_rn) / (2.0 * ct) if ct > 0 else 0.0

    # --- State machine ---
    captured = (fs.state == State.CAPTURED)

    if fs.state == State.IDLE:
        if contact:
            fs.state = State.CONTACT
            fs.capture_count = 0

    elif fs.state == State.CONTACT:
        if not contact:
            fs.state = State.IDLE
            # Bump baseline to current residual (positive only)
            fs.release_offset_ln = max(ln, 0.0)
            fs.release_offset_rn = max(rn, 0.0)
        elif contact_left_raw and contact_right_raw:
            fs.capture_count += 1
            if fs.capture_count >= CAPTURE_CONFIRM:
                fs.state = State.CAPTURED
                captured = True
        else:
            fs.capture_count = 0

    elif fs.state == State.CAPTURED:
        if not contact_left_raw and not contact_right_raw:
            fs.state = State.IDLE
            fs.capture_count = 0
            # Bump baseline to current residual (positive only)
            fs.release_offset_ln = max(ln, 0.0)
            fs.release_offset_rn = max(rn, 0.0)
        elif not contact_left_raw or not contact_right_raw:
            fs.state = State.CONTACT
            captured = False
            fs.capture_count = 0

    # --- Auto-recalibration during sustained idle ---
    is_idle = (not contact and not closed_empty and fs.state == State.IDLE)

    if is_idle:
        fs.idle_count += 1
        if fs.idle_count >= RECAL_IDLE_MIN:
            if not fs.recal_active:
                fs.recal_active = True
            # EMA blend: move baseline toward current raw readings
            a = fs._recal_alpha
            baseline.lx += a * (raw[R_LX] - baseline.lx)
            baseline.ly += a * (raw[R_LY] - baseline.ly)
            baseline.lz += a * (raw[R_LZ] - baseline.lz)
            baseline.rx += a * (raw[R_RX] - baseline.rx)
            baseline.ry += a * (raw[R_RY] - baseline.ry)
            baseline.rz += a * (raw[R_RZ] - baseline.rz)
            # Clear release offsets — baseline itself is tracking now
            fs.release_offset_ln = 0.0
            fs.release_offset_rn = 0.0
            fs.recal_updates += 1
    else:
        fs.idle_count = 0
        fs.recal_active = False

    # --- Baseline quality: ratio of initial noise to current deviation ---
    # 1.0 = fresh calibration, decays as baseline ages without recal
    baseline_quality = 1.0

    return {
        "ln": ln, "rn": rn,
        "lsx": lsx, "lsy": lsy, "rsx": rsx, "rsy": rsy,
        "contact": int(contact),
        "captured": int(captured),
        "closed_empty": int(closed_empty),
        "grip_score": round(grip_score, 3),
        "baseline_quality": round(baseline_quality, 3),
        "state": fs.state.value,
    }


# =============================================================================
# Serial parsing
# =============================================================================

# Raw sample tuple indices
R_TEENSY_US, R_LX, R_LY, R_LZ, R_RX, R_RY, R_RZ = range(7)


def parse_line(line: str) -> tuple | None:
    """Parse a CSV line from the Teensy: teensy_us,lx,ly,lz,rx,ry,rz
    Returns a tuple (teensy_us, lx, ly, lz, rx, ry, rz) or None."""
    parts = line.strip().split(",")
    if len(parts) != 7:
        return None
    try:
        return (
            int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]),
            int(parts[4]), int(parts[5]), int(parts[6]),
        )
    except ValueError:
        return None


# =============================================================================
# Main session loop
# =============================================================================

def run_session(port: str, session_dir: str):
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    session_path = Path(session_dir) / ts
    session_path.mkdir(parents=True, exist_ok=True)

    meta = SessionMeta(start_time=ts, port=port)

    print(f"Session: {session_path}")
    print(f"Connecting to {port} at {BAUD} baud...")

    ser = serial.Serial(port, BAUD, timeout=1)
    clock = ClockSync()

    # Wait for boot message — the Teensy may have already booted before we
    # connected, so if we see data lines instead, assume boot already happened.
    boot_wait_start = time.time()
    data_lines_seen = 0
    while True:
        line = ser.readline().decode("ascii", errors="replace").strip()
        if line.startswith("TACTILE_KIT:BOOT:"):
            meta.boot_message = line
            print(f"  {line}")
            break
        elif parse_line(line) is not None:
            data_lines_seen += 1
            if data_lines_seen >= 5:
                # Already streaming data — boot message was missed
                meta.boot_message = "(missed — already streaming)"
                print("  Teensy already running (boot message missed)")
                break
        elif line:
            pass  # ignore non-data, non-boot lines silently

    # --- Phase 1: Explicit calibration ---
    while True:
        print(f"\n>>> Hold sensors still, then press Enter to calibrate...")
        input()

        # Drain any buffered data
        ser.reset_input_buffer()

        print(f"  Collecting {CALIBRATION_WINDOW} samples...")
        cal_samples = []
        while len(cal_samples) < CALIBRATION_WINDOW:
            # Check if buffer is empty — if so, next read is a sync point
            buffer_empty = ser.in_waiting == 0
            line = ser.readline().decode("ascii", errors="replace").strip()
            raw = parse_line(line)
            if raw:
                if buffer_empty:
                    clock.add_point(raw[R_TEENSY_US], time.time())
                cal_samples.append(raw)

        ok, reason = validate_calibration(cal_samples)
        if ok:
            break
        print(f"  Calibration REJECTED: {reason}")
        print(f"  Make sure sensors are stationary and not in contact with anything.")

    baseline = compute_baseline(cal_samples)
    meta.calibrations.append({
        "type": "initial",
        "time": time.time(),
        "contact_thresh": round(baseline.contact_thresh, 2),
        "noise_ln": round(baseline.noise_ln, 2),
        "noise_rn": round(baseline.noise_rn, 2),
        "noise_shear": round(baseline.noise_shear, 2),
    })
    print(f"  Calibration OK ({clock.count} sync points)")
    print(f"  Contact threshold: {baseline.contact_thresh:.1f}")
    print(f"  Noise (L/R normal): {baseline.noise_ln:.1f} / {baseline.noise_rn:.1f}")

    # --- Phase 2: Streaming ---
    print("\nStreaming. Ctrl+C to stop.\n")

    raw_csv_path = session_path / "raw.csv"
    proc_csv_path = session_path / "processed.csv"

    # Line-buffered so external tools (tailers, capture scripts) see data
    # immediately without waiting for large flush intervals.
    raw_file = open(raw_csv_path, "w", newline="", buffering=1)
    proc_file = open(proc_csv_path, "w", newline="", buffering=1)

    raw_writer = csv.writer(raw_file)
    proc_writer = csv.writer(proc_file)

    raw_writer.writerow(["teensy_us", "wall_time", "lx", "ly", "lz", "rx", "ry", "rz"])
    proc_writer.writerow([
        "wall_time", "ln", "rn", "lsx", "lsy", "rsx", "rsy",
        "contact", "captured", "closed_empty",
        "grip_score", "baseline_quality", "state",
    ])

    # Write calibration samples to raw CSV (with sync-corrected wall_time)
    for s in cal_samples:
        wt = clock.convert(s[R_TEENSY_US])
        raw_writer.writerow([
            s[R_TEENSY_US], f"{wt:.6f}",
            s[R_LX], s[R_LY], s[R_LZ], s[R_RX], s[R_RY], s[R_RZ],
        ])
    cal_count = len(cal_samples)
    del cal_samples  # free calibration samples

    fs = FlagState()
    sample_count = cal_count
    start_time = time.time()
    prev_flags = {"contact": 0, "captured": 0, "closed_empty": 0, "state": "IDLE"}

    try:
        while True:
            # Check if buffer is empty before reading — sync point opportunity
            buffer_empty = ser.in_waiting == 0

            line = ser.readline().decode("ascii", errors="replace").strip()
            if not line:
                continue

            raw = parse_line(line)
            if not raw:
                continue

            # Time sync: if buffer was empty, this read has minimal latency
            if buffer_empty:
                clock.add_point(raw[R_TEENSY_US], time.time())

            wall = clock.convert(raw[R_TEENSY_US])
            sample_count += 1

            # Write raw
            raw_writer.writerow([
                raw[R_TEENSY_US], f"{wall:.6f}",
                raw[R_LX], raw[R_LY], raw[R_LZ],
                raw[R_RX], raw[R_RY], raw[R_RZ],
            ])

            # Compute flags
            flags = compute_flags(raw, baseline, fs)

            # Write processed
            proc_writer.writerow([
                f"{wall:.6f}",
                flags["ln"], flags["rn"],
                flags["lsx"], flags["lsy"], flags["rsx"], flags["rsy"],
                flags["contact"],
                flags["captured"], flags["closed_empty"],
                flags["grip_score"], flags["baseline_quality"],
                flags["state"],
            ])

            # Log flag transitions
            for fkey in ("contact", "captured", "closed_empty", "state"):
                if flags[fkey] != prev_flags[fkey]:
                    elapsed = time.time() - start_time
                    offset_info = ""
                    if fs.release_offset_ln > 0.5 or fs.release_offset_rn > 0.5:
                        offset_info = f"  [offset ln={fs.release_offset_ln:+.0f} rn={fs.release_offset_rn:+.0f}]"
                    recal_info = "  [recal active]" if fs.recal_active else ""
                    print(
                        f"  [{elapsed:7.2f}s] {fkey}: {prev_flags[fkey]} -> {flags[fkey]}"
                        f"  (ln={flags['ln']:+.0f} rn={flags['rn']:+.0f} grip={flags['grip_score']:.2f})"
                        f"{offset_info}{recal_info}"
                    )
                    prev_flags[fkey] = flags[fkey]

            # Periodic status
            if sample_count % 2000 == 0:
                elapsed = time.time() - start_time
                rate = sample_count / elapsed if elapsed > 0 else 0
                recal_info = f" | recal={fs.recal_updates}" if fs.recal_updates > 0 else ""
                print(
                    f"  [{sample_count:>8}] {rate:.0f} Hz | "
                    f"state={fs.state.value:>8} | "
                    f"grip={flags['grip_score']:.2f} | "
                    f"sync={clock.count}"
                    f"{recal_info}",
                    end="\r",
                )

    except KeyboardInterrupt:
        print(f"\n\nStopping...")
    finally:
        ser.close()
        raw_file.close()
        proc_file.close()

        meta.total_samples = sample_count
        meta.duration_s = round(time.time() - start_time, 2)
        if fs.recal_updates > 0:
            meta.calibrations.append({
                "type": "auto_recal_summary",
                "time": time.time(),
                "updates": fs.recal_updates,
                "final_baseline_lz": round(baseline.lz, 2),
                "final_baseline_rz": round(baseline.rz, 2),
            })

        json_path = session_path / "session.json"
        with open(json_path, "w") as f:
            json.dump(asdict(meta), f, indent=2, default=str)

        print(f"Session saved to {session_path}")
        print(f"  {sample_count} samples in {meta.duration_s}s")
        print(f"  {clock.count} sync points collected")
        print(f"  {len(meta.calibrations)} calibrations, {len(meta.drift_warnings)} drift warnings")


# =============================================================================
# CLI
# =============================================================================

def find_teensy_port() -> str | None:
    """Try to auto-detect Teensy serial port."""
    import serial.tools.list_ports
    for p in serial.tools.list_ports.comports():
        if "teensy" in p.description.lower() or "usb serial" in p.description.lower():
            return p.device
        if p.vid == 0x16C0 and p.pid == 0x0483:  # Teensy USB vendor/product
            return p.device
    return None


def main():
    parser = argparse.ArgumentParser(description="Tactile Kit Session Recorder")
    parser.add_argument("--port", "-p", help="Serial port (auto-detect if omitted)")
    parser.add_argument("--session-dir", "-d", default="sessions", help="Output directory")
    args = parser.parse_args()

    port = args.port
    if not port:
        port = find_teensy_port()
        if not port:
            print("ERROR: No Teensy found. Specify --port manually.")
            sys.exit(1)
        print(f"Auto-detected Teensy at {port}")

    run_session(port, args.session_dir)


if __name__ == "__main__":
    main()
