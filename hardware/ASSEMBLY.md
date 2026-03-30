# Hardware Assembly

## Bill of Materials

| Qty | Part | Specification | Notes |
|-----|------|---------------|-------|
| 1 | Teensy 4.1 or Raspberry Pi Pico | With headers soldered | Main controller, dual I2C buses |
| 2 | TMAG5273 breakout board | I2C address 0x22 | [SparkFun SEN-23880](https://www.sparkfun.com/products/23880) — no custom PCB needed |
| 2 | Disc magnet | N35, 5mm dia x 1mm thick | Embedded in TPU dome |
| 2 | Flexure dome | TPU (Ultrasint TPU01), MJF printed | `flexture_dome_1mm.scad` |
| 2 | Magnet cap | PA12 nylon, MJF printed | `cap.scad` |
| - | Hookup wire | 4 conductors per sensor (SDA, SCL, 3.3V, GND) | Keep short to minimize I2C noise |
| - | Cyanoacrylate glue | Thin, for magnet retention | Optional — press fit may suffice |

## Printing

### Flexure dome (TPU)

- **Material**: Ultrasint TPU01 (MJF) or 95A TPU (FDM)
- **File**: `flexture_dome_1mm.scad` — render to STL in OpenSCAD
- **Dimensions**: ~18.5 x 31.2 mm base, 14mm dome diameter, 1mm wall thickness
- **MJF**: No supports needed. Order from JLCPCB, Shapeways, or Xometry with "Ultrasint TPU01"
- **FDM fallback**: Print with 95A TPU, 0.2mm layer height, slow speed (20mm/s). Orient dome-up. The 1mm wall is challenging on FDM — expect lower sensitivity than MJF

The dome has a 3-sided wrap (left, right, back walls extending 2.5mm below the top plate) that slides onto the gripper finger pad from the open (+Y) end. A center platform with a snap post protrudes from the dome interior — the magnet cap attaches here.

### Magnet cap (PA12 nylon)

- **Material**: PA12 nylon (MJF) or any rigid filament (FDM)
- **File**: `cap.scad` — render to STL in OpenSCAD
- **Dimensions**: 9mm dia x 4mm height
- **MJF**: No supports needed
- **FDM**: PLA or PETG, 0.15mm layer height, any orientation

The cap is a simple cylinder with a boss socket on the bottom (6.3mm dia, 2.5mm deep) that slides over the dome's center platform, and a magnet pocket on top (5.15mm dia, 1.2mm deep) that holds the disc magnet.

## Assembly

### 1. Prepare magnets

Drop a 5mm disc magnet into each cap's magnet pocket. The magnet should sit flush or slightly recessed. Optionally apply a drop of thin CA glue to secure it.

**Important**: Both magnets must be oriented the same way (same pole facing the sensor). The absolute polarity doesn't matter, but they must match so both sensors see the same sign of deflection. Mark one face of each magnet before inserting.

### 2. Attach caps to domes

Press-fit each cap onto the dome's center platform. The snap post provides retention. The cap should sit firmly — if it's loose, a small drop of CA glue on the platform will fix it.

### 3. Mount sensors

Each TMAG5273 breakout board mounts to the gripper finger, directly below where the dome's center platform sits. The sensor IC should face the magnet (upward, toward the dome). The exact mounting method depends on your gripper — double-sided tape, screws, or a custom bracket all work.

**Placement**: Center the sensor under the magnet. The closer the sensor is to the magnet, the stronger the signal. 2-4mm air gap between sensor IC and magnet is typical.

### 4. Wire sensors to your board

Each sensor is on its own I2C bus (Wire and Wire1). This avoids address conflicts since both TMAG5273 boards ship with the same default address (0x22).

**Teensy 4.1:**

| Signal | Left sensor | Right sensor |
|--------|-------------|--------------|
| SDA | Pin 18 | Pin 17 |
| SCL | Pin 19 | Pin 16 |
| 3.3V | 3.3V | 3.3V |
| GND | GND | GND |

**Raspberry Pi Pico:**

| Signal | Left sensor | Right sensor |
|--------|-------------|--------------|
| SDA | GP4 (pin 6) | GP6 (pin 9) |
| SCL | GP5 (pin 7) | GP7 (pin 10) |
| 3.3V | GP2 (pin 4) | GP3 (pin 5) |
| GND | GND (pin 3) | GND (pin 8) |

Each sensor is powered from its own GPIO pin (GP2, GP3). The firmware sets these HIGH at boot with a staggered delay to avoid inrush current. Do not use the 3V3(OUT) pin — using separate GPIOs allows one Dupont wire per connection without splicing.

**Qwiic wire colors:** Black = GND, Red = 3.3V, Blue = SDA, Yellow = SCL.

No pull-up resistors needed — the TMAG5273 breakout boards include them.

### 5. Mount domes on gripper

Tape each dome onto the gripper finger pad. The dome is not gripper-specific — it attaches with double-sided tape or adhesive to any flat finger surface.

### 6. Verify

1. Connect the board via USB
2. Open a serial monitor at 1 Mbaud
3. You should see CSV data streaming: `teensy_us,lx,ly,lz,rx,ry,rz`
4. Press on each dome — the Z values (lz, rz) should change significantly (50+ counts)
5. Both sensors should respond independently

If a sensor reads all zeros or doesn't respond, check wiring and I2C connections.
