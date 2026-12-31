"""Settings in one place. Echo heights are % of full screen height (FSH); maths is done in decibels."""
import math

RECORD_PCT = 20.0      # default B-scan recording level (RDSO double rail tester spec, 2017)
ACTION_PCT = 60.0      # notional action level used in this prototype; NOT a USFD Manual limit
RECORD_DB = 20 * math.log10(RECORD_PCT)
ACTION_DB = 20 * math.log10(ACTION_PCT)

LANDMARK_WINDOW_M = 12.0   # how far a weld may appear to move between runs before lining up
MATCH_WINDOW_M = 0.6       # how far an echo may sit from its earlier position after lining up
MATCH_DEPTH_MM = 10.0

# What the scoring assumes about the world. Kept separate from the simulator's true
# values on purpose, so the accuracy test is not marking its own homework.
NOISE_DB = 3.5             # reading-to-reading scatter
TYPICAL_DOUBLING_GMT = 24.0
STEADY_PER_CRACK = 5.0     # harmless repeating marks for every growing crack
ONEOFF_PER_CRACK = 20.0    # stray echoes for every growing crack

PROBES = ("0", "70C-F", "70C-B", "70G-F", "70G-B")   # normal; 70 deg centre and gauge, forward/backward
RAILS = ("LH", "RH")
