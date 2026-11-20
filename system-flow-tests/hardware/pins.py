"""BCM pin assignments from AquaFeedPro Wiring Revision B handoff."""

# Dispensing DRV8871s: IN2 is hard-wired to GND; these are IN1 only.
NOZZLE_1_IN1 = 18
NOZZLE_2_IN1 = 17

# Swing DRV8871 uses both inputs.
SWING_IN1 = 22
SWING_IN2 = 23

# Blower relay module input.
BLOWER_RELAY_IN = 24

# HX711. DT is output to Pi; SCK is output from Pi.
HX711_DOUT = 5
HX711_SCK = 6

