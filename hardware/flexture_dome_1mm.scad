// Flexure - Thin Dome (1.0mm wall)
// Most sensitive variant
// Material: Ultrasint TPU01 (MJF)
// 3-sided wrap attachment - slides on from +Y end

// ============================================
// PARAMETERS
// ============================================

base_width = 16.1;
base_length = 28.8;
wrap_depth = 2.5;
wrap_thickness = 1.2;
wrap_clearance = 0.3;

dome_outer_dia = 14;
dome_height = 4;
wall_thickness = 1.0;

platform_dia = 6;           // Match cap boss_socket
platform_height = 1.0;
snap_post_dia = 3;
snap_post_height = 1.5;

// ============================================
// CALCULATED
// ============================================

wrap_inner_width = base_width + wrap_clearance * 2;
wrap_inner_length = base_length + wrap_clearance * 2;
wrap_outer_width = wrap_inner_width + wrap_thickness * 2;
wrap_outer_length = wrap_inner_length + wrap_thickness * 2;
top_thickness = 1.5;
dome_inner_dia = dome_outer_dia - wall_thickness * 2;
dome_scale = dome_height / (dome_outer_dia/2);
inner_z_radius = (dome_inner_dia/2) * dome_scale;

// ============================================
// SINGLE UNIFIED FLEXURE
// ============================================

difference() {
    union() {
        // Top plate - full solid, sitting on z=0
        translate([0, 0, top_thickness/2])
            cube([wrap_outer_width, wrap_outer_length, top_thickness], center=true);

        // Left wrap wall (-X) - extends DOWN from plate
        translate([-(wrap_inner_width/2 + wrap_thickness/2), 0, -wrap_depth/2 + top_thickness/2])
            cube([wrap_thickness, wrap_outer_length, wrap_depth + top_thickness], center=true);

        // Right wrap wall (+X) - extends DOWN from plate
        translate([(wrap_inner_width/2 + wrap_thickness/2), 0, -wrap_depth/2 + top_thickness/2])
            cube([wrap_thickness, wrap_outer_length, wrap_depth + top_thickness], center=true);

        // Back wrap wall (-Y) - extends DOWN from plate
        translate([0, -(wrap_inner_length/2 + wrap_thickness/2), -wrap_depth/2 + top_thickness/2])
            cube([wrap_inner_width, wrap_thickness, wrap_depth + top_thickness], center=true);

        // Dome outer - hemisphere (top half only), flat bottom at plate top
        intersection() {
            translate([0, 0, top_thickness])
                scale([1, 1, dome_scale])
                    sphere(d=dome_outer_dia, $fn=64);
            // Keep only top half (z >= top_thickness)
            translate([0, 0, top_thickness + 50])
                cube([100, 100, 100], center=true);
        }

        // Center platform (extends into dome for solid connection)
        translate([0, 0, top_thickness + dome_height - 1.5]) {
            cylinder(d=platform_dia, h=platform_height + 1.5, $fn=32);
            translate([0, 0, platform_height + wall_thickness])
                cylinder(d=snap_post_dia, h=snap_post_height, $fn=24);
            translate([0, 0, platform_height + wall_thickness + snap_post_height - 0.3])
                cylinder(d=snap_post_dia + 0.6, h=0.3, $fn=24);
        }
    }

    // Dome interior void - hemisphere, flat bottom at plate top
    intersection() {
        translate([0, 0, top_thickness])
            scale([1, 1, dome_scale])
                sphere(d=dome_inner_dia, $fn=64);
        // Keep only top half (z >= top_thickness)
        translate([0, 0, top_thickness + 50])
            cube([100, 100, 100], center=true);
    }
}

echo(str("Flexure: ", wrap_outer_width, " x ", wrap_outer_length, " mm"));
echo(str("Dome: ", dome_outer_dia, "mm dia, ", wall_thickness, "mm wall"));
echo(str("Wrap depth: ", wrap_depth, "mm below plate"));