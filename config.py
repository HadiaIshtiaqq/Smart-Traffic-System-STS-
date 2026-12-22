"""
Central configuration for the Smart Traffic Management System (STMS).

Every duration in this file is in *simulated* seconds. The simulation clock
can run faster or slower than real time (see SIM_SPEEDS) and freezes while
the simulation is paused.
"""

# --------------------------------------------------------------------------
# Directions
# --------------------------------------------------------------------------
# A vehicle's "direction" is the approach it arrives from.
DIRECTIONS = ("N", "S", "E", "W")
DIRECTION_NAMES = {"N": "North", "S": "South", "E": "East", "W": "West"}

# Movement conflict matrix (which approaches may never be green together).
# Opposite approaches (N/S, E/W) do not cross each other; perpendicular ones do.
CONFLICTS = {
    "N": frozenset({"E", "W"}),
    "S": frozenset({"E", "W"}),
    "E": frozenset({"N", "S"}),
    "W": frozenset({"N", "S"}),
}

# --------------------------------------------------------------------------
# Traffic generation (TRD 2.5)
# --------------------------------------------------------------------------
# Base Poisson arrival rates (vehicles / second). These are the illustrative
# values from the TRD. ARRIVAL_SCALE multiplies all of them so the load can
# be tuned at runtime from the dashboard.
BASE_ARRIVAL_RATES = {"N": 0.7, "S": 0.5, "E": 0.9, "W": 0.4}
ARRIVAL_SCALE = 0.22
ARRIVAL_SCALE_MIN = 0.0   # 0 = no random arrivals; raising it resumes traffic
ARRIVAL_SCALE_MAX = 1.5
ARRIVAL_SCALE_STEP = 0.05

# Probability that a randomly generated vehicle is an emergency vehicle.
EMERGENCY_PROBABILITY = 0.012

# Vehicle type -> (scheduling priority, generation weight among normal types)
VEHICLE_TYPES = {
    "car":        {"priority": 1, "weight": 0.62},
    "motorcycle": {"priority": 1, "weight": 0.22},
    "bus":        {"priority": 1, "weight": 0.16},
    "ambulance":  {"priority": 3, "weight": 0.0},
    "fire_truck": {"priority": 3, "weight": 0.0},
}
# How often a vehicle turns at the intersection.
TURN_WEIGHTS = {"left": 0.2, "straight": 0.62, "right": 0.18}

EMERGENCY_TYPES = ("ambulance", "fire_truck")

# Maximum vehicles a lane can hold. Enforced with a counting semaphore
# (bounded-buffer producer/consumer between generator and controller).
LANE_CAPACITY = 9

# --------------------------------------------------------------------------
# Signal timing (TRD 2.7):  G = min(Gmax, max(Gmin, N * Tv + Ts))
# --------------------------------------------------------------------------
G_MIN = 4.0           # minimum green
G_MAX = 16.0          # maximum green
TV = 1.0              # average vehicle crossing headway (one release per TV)
TS = 2.0              # startup allowance
YELLOW_TIME = 2.0
ALL_RED_TIME = 1.0
CROSS_TIME = 1.4      # time a released vehicle occupies the conflict zone
EMERGENCY_MAX_GREEN = 20.0

# Round Robin: fixed green time and circular order (alternates the two roads).
RR_QUANTUM = 6.0
RR_ORDER = ("N", "E", "S", "W")

# SJF: a lane whose front vehicle waited longer than this is served first.
STARVATION_LIMIT = 45.0
# Priority: each second of waiting is worth this many queued vehicles (aging).
AGING_RATE = 0.15

# --------------------------------------------------------------------------
# Synchronization
# --------------------------------------------------------------------------
# Counting semaphore capacity for the central conflict zone. Two movements
# may be inside at once, which lets opposite approaches (N+S or E+W) share a
# green. The conflict guard in IntersectionManager still refuses any pair of
# movements that cross.
INTERSECTION_CAPACITY = 2

# Banker's Algorithm resource model.
# The box is split into four quadrant zones, one instance each. Traffic keeps
# left, so a through movement crosses two quadrants: it enters one, then
# moves into the next. Opposite movements use disjoint quadrants;
# perpendicular movements share one, which is why they conflict.
#
#              N approach (southbound, east half)
#        +-----------+-----------+
#        |  zone_NW  |  zone_NE  |   W: NW -> NE      N: NE -> SE
#        +-----------+-----------+
#        |  zone_SW  |  zone_SE  |   S: SW -> NW      E: SE -> SW
#        +-----------+-----------+
#
# Zones are claimed one step at a time (entry, then exit). If four movements
# each held their entry zone and waited for the next one, the intersection
# would gridlock (circular wait). Banker's Algorithm refuses any step that
# could lead to that state.
RESOURCE_NAMES = ("zone_NE", "zone_NW", "zone_SE", "zone_SW")
RESOURCE_TOTALS = (1, 1, 1, 1)
MOVEMENT_PATHS = {
    "N": ("zone_NE", "zone_SE"),
    "S": ("zone_SW", "zone_NW"),
    "E": ("zone_SE", "zone_SW"),
    "W": ("zone_NW", "zone_NE"),
}


def zone_vector(*zones) -> tuple:
    """Resource vector (ordered like RESOURCE_NAMES) holding one of each zone given."""
    return tuple(1 if name in zones else 0 for name in RESOURCE_NAMES)


# Request vectors for each step of a movement: (entry zone, exit zone).
MOVEMENT_STEPS = {d: (zone_vector(path[0]), zone_vector(path[1]))
                  for d, path in MOVEMENT_PATHS.items()}
MOVEMENT_MAX_CLAIMS = {d: zone_vector(*path) for d, path in MOVEMENT_PATHS.items()}

# Turning (traffic keeps left). A left turn leaves after the entry zone. A
# right turn cuts across the oncoming lane, so it needs a third zone, and that
# zone is the entry zone of the opposite approach. Two opposite right turns
# therefore need each other's zones: they would deadlock if both were let in.
TURN_ZONES = {"N": "zone_SW", "S": "zone_NE", "E": "zone_NW", "W": "zone_SE"}
TURN_REQUESTS = {d: zone_vector(z) for d, z in TURN_ZONES.items()}
TURN_MAX_CLAIMS = {d: zone_vector(*MOVEMENT_PATHS[d], TURN_ZONES[d]) for d in DIRECTIONS}
VEHICLE_PATHS = {d: {"left": MOVEMENT_PATHS[d][:1],
                     "straight": MOVEMENT_PATHS[d],
                     "right": MOVEMENT_PATHS[d] + (TURN_ZONES[d],)} for d in DIRECTIONS}

# --------------------------------------------------------------------------
# Scheduling algorithms available at runtime
# --------------------------------------------------------------------------
ALGORITHMS = ("FCFS", "SJF", "RR", "PRIORITY")
DEFAULT_ALGORITHM = "FCFS"

# --------------------------------------------------------------------------
# GUI (SDD 3.6 / 3.7)
# --------------------------------------------------------------------------
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
FPS = 60
SIM_SPEEDS = (0.5, 1.0, 2.0, 4.0)
DEFAULT_SPEED = 1.0

COLORS = {
    "background": (16, 24, 39),       # #101827
    "sidebar": (23, 35, 55),          # #172337
    "card": (30, 45, 67),             # #1E2D43
    "card_border": (44, 62, 90),
    "accent": (59, 130, 246),         # #3B82F6
    "green": (34, 197, 94),           # #22C55E
    "yellow": (250, 204, 21),         # #FACC15
    "red": (239, 68, 68),             # #EF4444
    "emergency": (249, 115, 22),      # #F97316
    "text": (248, 250, 252),          # #F8FAFC
    "text_dim": (148, 163, 184),      # #94A3B8
    "road": (42, 52, 68),
    "road_edge": (70, 84, 104),
    "grass": (19, 31, 47),
    "lane_mark": (120, 135, 155),
    "signal_off": (40, 44, 52),
}
