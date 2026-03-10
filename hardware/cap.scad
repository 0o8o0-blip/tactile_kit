// Cap - Magnet holder
// Material: PA12 Nylon (MJF)
// Slides over flexure platform, magnet drops in
// ============================================
// PARAMETERS
// ============================================
// Magnet: N35 5mm diameter x 1mm thick disc
magnet_dia = 5.0;
magnet_length = 1.0;
magnet_clearance = 0.15;
// Cap geometry
cap_dia = 9;            // 5mm magnet + 2mm wall each side
cap_height = 4;
cap_top_thickness = 1.5;
// Boss socket (slides over flexure platform)
boss_dia = 6;           // Must match flexure platform_dia
boss_socket_clearance = 0.3;
boss_socket_dia = boss_dia + boss_socket_clearance;
boss_socket_depth = 2.5;
// ============================================
// CALCULATED
// ============================================
magnet_pocket_dia = magnet_dia + magnet_clearance;
magnet_pocket_depth = magnet_length + 0.2;
// ============================================
// CAP MODULE
// ============================================
difference() {
    union() {
        // Main cap body
        cylinder(d=cap_dia, h=cap_height, $fn=32);
    }
    // Boss socket (bottom) - slides over flexure platform
    translate([0, 0, -0.1])
        cylinder(d=boss_socket_dia, h=boss_socket_depth + 0.1, $fn=32);
    // Magnet pocket (top, inside boss socket area)
    translate([0, 0, cap_height - magnet_pocket_depth])
        cylinder(d=magnet_pocket_dia, h=magnet_pocket_depth + 0.1, $fn=32);
}
echo(str("Cap: ", cap_dia, "mm dia x ", cap_height, "mm height"));
echo(str("Boss socket: ", boss_socket_dia, "mm dia x ", boss_socket_depth, "mm deep"));
echo(str("Magnet pocket: ", magnet_pocket_dia, "mm dia x ", magnet_pocket_depth, "mm deep"));