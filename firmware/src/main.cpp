/**
 * Tactile Kit Firmware  —  Teensy 4.1
 *
 * Reads dual TMAG5273 Hall-effect sensors at ~400 Hz and streams raw data
 * over USB serial. No commands, no state — just boot and stream.
 *
 * Output format (CSV, newline-terminated):
 *   teensy_us,lx,ly,lz,rx,ry,rz
 *
 * Sensors:
 *   Left  = Wire  (I2C0), address 0x22
 *   Right = Wire1 (I2C1), address 0x22
 */

#include <Arduino.h>
#include <Wire.h>

// ============================================================================
// Constants
// ============================================================================

#define TMAG5273_ADDR   0x22
#define TMAG_REG_X_MSB  0x12

// ============================================================================
// Sensor I2C
// ============================================================================

static bool sensor_init(TwoWire& w) {
    w.begin();
    w.setClock(1000000);
    w.beginTransmission(TMAG5273_ADDR);
    if (w.endTransmission() != 0) return false;

    auto wreg = [&](uint8_t reg, uint8_t val) {
        w.beginTransmission(TMAG5273_ADDR);
        w.write(reg); w.write(val);
        w.endTransmission();
    };
    wreg(0x00, 0x14);  // DEVICE_CONFIG_1: 32x averaging (CONV_AVG=101), ~400 Hz
    wreg(0x01, 0x02);  // DEVICE_CONFIG_2: continuous conversion
    wreg(0x02, 0x70);  // SENSOR_CONFIG_1: XYZ enabled
    wreg(0x03, 0x00);  // SENSOR_CONFIG_2: default gain
    delay(10);
    return true;
}

static bool sensor_read(TwoWire& w, int16_t* x, int16_t* y, int16_t* z) {
    w.beginTransmission(TMAG5273_ADDR);
    w.write(TMAG_REG_X_MSB);
    if (w.endTransmission(false) != 0) return false;
    if (w.requestFrom(TMAG5273_ADDR, 6) != 6) return false;
    int16_t xm = w.read(), xl = w.read();
    int16_t ym = w.read(), yl = w.read();
    int16_t zm = w.read(), zl = w.read();
    *x = (xm << 8) | xl;
    *y = (ym << 8) | yl;
    *z = (zm << 8) | zl;
    return true;
}

// ============================================================================
// Main
// ============================================================================

static bool left_ok  = false;
static bool right_ok = false;

void setup() {
    Serial.begin(1000000);
    while (!Serial) {}

    left_ok  = sensor_init(Wire);
    right_ok = sensor_init(Wire1);

    // Report sensor status
    Serial.print("TACTILE_KIT:BOOT:left=");
    Serial.print(left_ok ? "ok" : "fail");
    Serial.print(",right=");
    Serial.println(right_ok ? "ok" : "fail");
}

static int16_t prev_lz = 0, prev_rz = 0;

void loop() {
    int16_t lx = 0, ly = 0, lz = 0;
    int16_t rx = 0, ry = 0, rz = 0;

    bool l_read = left_ok  && sensor_read(Wire, &lx, &ly, &lz);
    bool r_read = right_ok && sensor_read(Wire1, &rx, &ry, &rz);

    if (!l_read && !r_read) return;

    // Only emit when data has actually changed (fresh read)
    if (lz == prev_lz && rz == prev_rz) return;
    prev_lz = lz;
    prev_rz = rz;

    uint32_t t = micros();
    Serial.print(t);
    Serial.print(','); Serial.print(lx);
    Serial.print(','); Serial.print(ly);
    Serial.print(','); Serial.print(lz);
    Serial.print(','); Serial.print(rx);
    Serial.print(','); Serial.print(ry);
    Serial.print(','); Serial.println(rz);
}
