"""
Intersection view (H-12): animated four-way intersection.

Rendering is driven purely by SimulationSnapshot. Vehicle positions are
derived from each vehicle's stage (waiting index / crossing progress /
exiting progress) and smoothed per frame so queues slide forward naturally.

Traffic keeps to the LEFT (as in Pakistan). A vehicle's direction is the
approach it comes from; it drives straight across or follows an arc when it
turns. Turning vehicles blink an indicator on the side they turn to.
"""

import math

import pygame

from gui.theme import C, DIRECTION_COLORS, pill, text

ROAD_HALF = 62          # half the road width
STOP_GAP = 20           # distance from the box edge to the stop line
GAP = 7                 # gap between queued vehicles
EXIT_DISTANCE = 360

# Unit vector of travel for vehicles from each approach.
TRAVEL = {"N": (0, 1), "S": (0, -1), "E": (-1, 0), "W": (1, 0)}

# (length, width)
SIZES = {
    "car": (24, 14),
    "motorcycle": (14, 8),
    "bus": (38, 16),
    "ambulance": (28, 15),
    "fire_truck": (34, 16),
}
CAR_COLORS = [(96, 165, 250), (167, 139, 250), (52, 211, 153), (244, 114, 182),
              (226, 232, 240), (125, 211, 252)]


class IntersectionView:
    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.cx = self.rect.centerx
        self.cy = self.rect.centery + 10
        self._positions: dict[int, list] = {}
        self._clock_s = 0.0
        self._static = self._render_static()

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------
    def stop_point(self, d):
        cx, cy, r, s = self.cx, self.cy, ROAD_HALF, STOP_GAP
        return {
            "N": (cx + r / 2, cy - r - s),
            "S": (cx - r / 2, cy + r + s),
            "E": (cx + r + s, cy + r / 2),
            "W": (cx - r - s, cy - r / 2),
        }[d]

    def _target(self, view, queue_offset):
        sx, sy = self.stop_point(view.direction)
        tx, ty = TRAVEL[view.direction]
        length = SIZES[view.vehicle_type][0]
        if view.stage != "waiting" and view.turn != "straight":
            return self._turn_target(view, length)
        if view.stage == "waiting":
            dist = -(queue_offset + length / 2)
        elif view.stage == "crossing":
            dist = view.progress * (2 * ROAD_HALF + 2 * STOP_GAP + length) - length / 2 + 4
        else:
            dist = 2 * ROAD_HALF + 2 * STOP_GAP + length / 2 + 4 + view.progress * EXIT_DISTANCE
        return [sx + tx * dist, sy + ty * dist]

    def _turn_target(self, view, length):
        """Position on: straight to the box edge, quarter circle, straight out."""
        sx, sy = self.stop_point(view.direction)
        tx, ty = TRAVEL[view.direction]
        right = (-ty, tx)                           # unit vector to the driver's right (y points down)
        side = 1 if view.turn == "right" else -1
        nx, ny = right[0] * side, right[1] * side   # direction of travel after the turn
        radius = ROAD_HALF * (1.5 if view.turn == "right" else 0.5)
        arc = radius * math.pi / 2
        inside = STOP_GAP + arc + STOP_GAP          # stop line to the far edge of the box
        if view.stage == "crossing":
            dist = view.progress * (inside + length) - length / 2 + 4
        else:
            dist = inside + length / 2 + 4 + view.progress * EXIT_DISTANCE
        if dist <= STOP_GAP:
            return [sx + tx * dist, sy + ty * dist]
        ex, ey = sx + tx * STOP_GAP, sy + ty * STOP_GAP     # where the arc starts
        angle = min(1.0, (dist - STOP_GAP) / arc) * math.pi / 2
        ahead, across = radius * math.sin(angle), radius * (1 - math.cos(angle))
        across += max(0.0, dist - STOP_GAP - arc)
        return [ex + tx * ahead + nx * across, ey + ty * ahead + ny * across]

    def _spawn_point(self, d):
        sx, sy = self.stop_point(d)
        tx, ty = TRAVEL[d]
        return [sx - tx * 420, sy - ty * 420]

    # ------------------------------------------------------------------
    # Static background (roads, markings) rendered once
    # ------------------------------------------------------------------
    def _render_static(self):
        surf = pygame.Surface(self.rect.size)
        surf.fill(C["grass"])
        ox, oy = self.rect.topleft
        cx, cy, r = self.cx - ox, self.cy - oy, ROAD_HALF
        w, h = self.rect.size

        # faint grid
        for gx in range(0, w, 40):
            pygame.draw.line(surf, (22, 35, 52), (gx, 0), (gx, h))
        for gy in range(0, h, 40):
            pygame.draw.line(surf, (22, 35, 52), (0, gy), (w, gy))

        # roads
        pygame.draw.rect(surf, C["road"], (cx - r, 0, 2 * r, h))
        pygame.draw.rect(surf, C["road"], (0, cy - r, w, 2 * r))
        pygame.draw.rect(surf, (48, 59, 77), (cx - r, cy - r, 2 * r, 2 * r))
        for x in (cx - r, cx + r):
            pygame.draw.line(surf, C["road_edge"], (x, 0), (x, cy - r), 2)
            pygame.draw.line(surf, C["road_edge"], (x, cy + r), (x, h), 2)
        for y in (cy - r, cy + r):
            pygame.draw.line(surf, C["road_edge"], (0, y), (cx - r, y), 2)
            pygame.draw.line(surf, C["road_edge"], (cx + r, y), (w, y), 2)

        # centre dashed lines
        dash = 14
        for y in range(0, cy - r - STOP_GAP, dash * 2):
            pygame.draw.line(surf, C["lane_mark"], (cx, y), (cx, min(y + dash, cy - r - STOP_GAP)), 2)
        for y in range(cy + r + STOP_GAP, h, dash * 2):
            pygame.draw.line(surf, C["lane_mark"], (cx, y), (cx, y + dash), 2)
        for x in range(0, cx - r - STOP_GAP, dash * 2):
            pygame.draw.line(surf, C["lane_mark"], (x, cy), (min(x + dash, cx - r - STOP_GAP), cy), 2)
        for x in range(cx + r + STOP_GAP, w, dash * 2):
            pygame.draw.line(surf, C["lane_mark"], (x, cy), (x + dash, cy), 2)

        # crosswalks
        stripe = (90, 104, 124)
        for i in range(-r + 4, r - 4, 10):
            pygame.draw.rect(surf, stripe, (cx + i, cy - r - 15, 5, 12))
            pygame.draw.rect(surf, stripe, (cx + i, cy + r + 3, 5, 12))
            pygame.draw.rect(surf, stripe, (cx - r - 15, cy + i, 12, 5))
            pygame.draw.rect(surf, stripe, (cx + r + 3, cy + i, 12, 5))

        # stop lines (on each approach lane only)
        white = (226, 232, 240)
        pygame.draw.line(surf, white, (cx, cy - r - STOP_GAP), (cx + r, cy - r - STOP_GAP), 3)
        pygame.draw.line(surf, white, (cx - r, cy + r + STOP_GAP), (cx, cy + r + STOP_GAP), 3)
        pygame.draw.line(surf, white, (cx + r + STOP_GAP, cy), (cx + r + STOP_GAP, cy + r), 3)
        pygame.draw.line(surf, white, (cx - r - STOP_GAP, cy - r), (cx - r - STOP_GAP, cy), 3)
        return surf

    # ------------------------------------------------------------------
    # Frame
    # ------------------------------------------------------------------
    def draw(self, surface, fonts, snap, dt):
        self._clock_s += dt
        surface.blit(self._static, self.rect.topleft)
        prev_clip = surface.get_clip()
        surface.set_clip(self.rect)

        self._draw_box(surface, snap)
        self._draw_vehicles(surface, snap, dt)
        self._draw_signals(surface, snap)
        self._draw_lane_labels(surface, fonts, snap)
        self._draw_phase_banner(surface, fonts, snap)
        if snap.state != "RUNNING":
            self._draw_overlay(surface, fonts, snap)

        surface.set_clip(prev_clip)

    def _draw_box(self, surface, snap):
        occupants = snap.intersection["occupants"]
        if not occupants:
            return
        color = C["emergency"] if snap.emergency_direction else DIRECTION_COLORS[occupants[0]]
        box = pygame.Surface((2 * ROAD_HALF, 2 * ROAD_HALF), pygame.SRCALPHA)
        box.fill((*color, 38))
        surface.blit(box, (self.cx - ROAD_HALF, self.cy - ROAD_HALF))
        pygame.draw.rect(surface, color, (self.cx - ROAD_HALF, self.cy - ROAD_HALF,
                                          2 * ROAD_HALF, 2 * ROAD_HALF), 2, border_radius=3)

    # -- vehicles ---------------------------------------------------------
    def _draw_vehicles(self, surface, snap, dt):
        seen = set()
        targets = []
        for d, queue in snap.queues.items():
            offset = 0.0
            for view in queue:
                targets.append((view, self._target(view, offset)))
                offset += SIZES[view.vehicle_type][0] + GAP
        for view in snap.moving:
            targets.append((view, self._target(view, 0)))

        k = min(1.0, dt * 9.0)
        for view, target in targets:
            seen.add(view.vehicle_id)
            pos = self._positions.get(view.vehicle_id)
            if pos is None:
                pos = self._spawn_point(view.direction) if view.stage == "waiting" else list(target)
                self._positions[view.vehicle_id] = pos
            if view.stage == "waiting":
                pos[0] += (target[0] - pos[0]) * k
                pos[1] += (target[1] - pos[1]) * k
            else:
                pos[0] += (target[0] - pos[0]) * min(1.0, k * 2)
                pos[1] += (target[1] - pos[1]) * min(1.0, k * 2)
            self._draw_vehicle(surface, view, pos)
        for vid in list(self._positions):
            if vid not in seen:
                del self._positions[vid]

    def _heading(self, view, pos):
        """Direction the vehicle is drawn in; it switches half-way through a turn."""
        tx, ty = TRAVEL[view.direction]
        if view.stage == "waiting" or view.turn == "straight":
            return tx, ty
        sx, sy = self.stop_point(view.direction)
        side = 1 if view.turn == "right" else -1
        nx, ny = -ty * side, tx * side
        radius = ROAD_HALF * (1.5 if view.turn == "right" else 0.5)
        across = (pos[0] - sx) * nx + (pos[1] - sy) * ny
        return (nx, ny) if across > radius * 0.3 else (tx, ty)      # 45 degrees into the arc

    def _draw_vehicle(self, surface, view, pos):
        length, width = SIZES[view.vehicle_type]
        tx, ty = self._heading(view, pos)
        w, h = (width, length) if tx == 0 else (length, width)
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (round(pos[0]), round(pos[1]))

        if view.vehicle_type == "ambulance":
            body = (241, 245, 249)
        elif view.vehicle_type == "fire_truck":
            body = (220, 38, 38)
        elif view.vehicle_type == "bus":
            body = (234, 179, 8)
        elif view.vehicle_type == "motorcycle":
            body = (203, 213, 225)
        else:
            body = CAR_COLORS[view.vehicle_id % len(CAR_COLORS)]

        if view.is_emergency:
            pulse = (math.sin(self._clock_s * 10) + 1) / 2
            glow = pygame.Surface((w + 16, h + 16), pygame.SRCALPHA)
            pygame.draw.rect(glow, (*C["emergency"], int(60 + 90 * pulse)), glow.get_rect(), border_radius=8)
            surface.blit(glow, (rect.x - 8, rect.y - 8))

        pygame.draw.rect(surface, (10, 14, 22), rect.move(2, 2), border_radius=4)   # shadow
        pygame.draw.rect(surface, body, rect, border_radius=4)

        # windscreen at the front
        fx, fy = rect.centerx + tx * (length / 2 - 6), rect.centery + ty * (length / 2 - 6)
        ws = pygame.Rect(0, 0, (width - 4) if tx == 0 else 4, 4 if tx == 0 else (width - 4))
        ws.center = (round(fx), round(fy))
        pygame.draw.rect(surface, (30, 41, 59), ws, border_radius=1)

        if view.turn != "straight" and view.stage != "exiting" and int(self._clock_s * 3) % 2:
            side = 1 if view.turn == "right" else -1
            for along in (length / 2 - 3, 3 - length / 2):
                p = (rect.centerx + tx * along - ty * side * (width / 2 - 1),
                     rect.centery + ty * along + tx * side * (width / 2 - 1))
                pygame.draw.circle(surface, (255, 140, 0), (round(p[0]), round(p[1])), 3)

        if view.vehicle_type == "ambulance":
            stripe = pygame.Rect(0, 0, w, 3) if tx != 0 else pygame.Rect(0, 0, 3, h)
            stripe.center = rect.center
            pygame.draw.rect(surface, C["red"], stripe)
        if view.is_emergency:
            blink = int(self._clock_s * 6) % 2
            lc = (59, 130, 246) if blink else C["red"]
            pygame.draw.circle(surface, lc, rect.center, 3)

    # -- signals ----------------------------------------------------------
    def _draw_signals(self, surface, snap):
        cx, cy, r, s = self.cx, self.cy, ROAD_HALF, STOP_GAP
        heads = {
            "N": ((cx + r + 16, cy - r - s - 34), True),
            "S": ((cx - r - 16, cy + r + s + 34), True),
            "E": ((cx + r + s + 34, cy + r + 16), False),
            "W": ((cx - r - s - 34, cy - r - 16), False),
        }
        for d, (center, vertical) in heads.items():
            state = snap.signals.get(d, "RED")
            housing = pygame.Rect(0, 0, 20, 56) if vertical else pygame.Rect(0, 0, 56, 20)
            housing.center = center
            pygame.draw.rect(surface, (8, 12, 20), housing, border_radius=6)
            pygame.draw.rect(surface, C["card_border"], housing, 1, border_radius=6)
            order = [("RED", C["red"]), ("YELLOW", C["yellow"]), ("GREEN", C["green"])]
            for i, (name, color) in enumerate(order):
                off = (i - 1) * 17
                p = (center[0], center[1] + off) if vertical else (center[0] + off, center[1])
                on = state == name
                if on:
                    glow = pygame.Surface((30, 30), pygame.SRCALPHA)
                    pygame.draw.circle(glow, (*color, 70), (15, 15), 14)
                    surface.blit(glow, (p[0] - 15, p[1] - 15))
                pygame.draw.circle(surface, color if on else C["signal_off"], p, 6)

    # -- labels -----------------------------------------------------------
    def _draw_lane_labels(self, surface, fonts, snap):
        cx, cy, r = self.cx, self.cy, ROAD_HALF
        x0, y0, x1, y1 = self.rect.left, self.rect.top, self.rect.right, self.rect.bottom
        anchors = {
            "N": ((cx + r + 44, y0 + 92), "topleft"),
            "S": ((cx - r - 44, y1 - 14), "bottomright"),
            "E": ((x1 - 14, cy + r + 44), "topright"),
            "W": ((x0 + 14, cy - r - 44), "bottomleft"),
        }
        names = {"N": "NORTH", "S": "SOUTH", "E": "EAST", "W": "WEST"}
        for d, (pos, anchor) in anchors.items():
            n = len(snap.queues[d])
            cap = snap.lane_capacity
            box = pygame.Rect(0, 0, 140, 52)
            setattr(box, anchor, pos)
            bg = pygame.Surface(box.size, pygame.SRCALPHA)
            bg.fill((15, 23, 42, 200))
            surface.blit(bg, box)
            pygame.draw.rect(surface, DIRECTION_COLORS[d], box, 1, border_radius=6)
            text(surface, fonts.small_bold, names[d], (box.x + 8, box.y + 5), DIRECTION_COLORS[d])
            text(surface, fonts.small, f"queue {n}/{cap}", (box.right - 8, box.y + 5), C["text"],
                 anchor="topright")
            # lane-slot semaphore bar
            bar = pygame.Rect(box.x + 8, box.y + 25, box.w - 16, 7)
            pygame.draw.rect(surface, (39, 56, 82), bar, border_radius=3)
            fill = bar.copy()
            fill.w = int(bar.w * min(1.0, n / cap))   # emergency overflow can exceed cap
            col = C["red"] if n >= cap else C["yellow"] if n >= cap * 0.7 else DIRECTION_COLORS[d]
            if fill.w:
                pygame.draw.rect(surface, col, fill, border_radius=3)
            blocked = snap.blocked_producers.get(d, 0)
            if blocked:
                text(surface, fonts.small, f"producer blocked x{blocked}", (box.x + 8, box.y + 34),
                     C["text_dim"])

    def _draw_phase_banner(self, surface, fonts, snap):
        x, y = self.rect.x + 14, self.rect.y + 14
        box = pygame.Rect(x, y, 262, 66)
        bg = pygame.Surface(box.size, pygame.SRCALPHA)
        bg.fill((15, 23, 42, 215))
        surface.blit(bg, box)
        emergency = snap.emergency_direction is not None
        border = C["emergency"] if emergency else C["card_border"]
        pygame.draw.rect(surface, border, box, 2 if emergency else 1, border_radius=8)

        phase_colors = {"GREEN": C["green"], "YELLOW": C["yellow"], "ALL-RED": C["red"],
                        "IDLE": C["text_dim"]}
        text(surface, fonts.small_bold, "SIGNAL PHASE", (x + 10, y + 7), C["text_dim"])
        pill(surface, fonts.small_bold, snap.phase, (x + 10, y + 34), phase_colors.get(snap.phase, C["text_dim"]))
        if snap.active_directions:
            names = {"N": "North", "S": "South", "E": "East", "W": "West"}
            dirs = snap.active_directions
            detail = names[dirs[0]] if len(dirs) == 1 else " + ".join(dirs)   # fits the banner
            if snap.phase_remaining is not None:
                detail += f"  ·  {snap.phase_remaining:4.1f}s"
            text(surface, fonts.body_bold, detail, (x + 96, y + 34), anchor="midleft")
        reason = "EMERGENCY PREEMPTION" if emergency else (snap.phase_reason or "waiting for traffic")
        text(surface, fonts.small, reason, (x + 10, y + 50),
             C["emergency"] if emergency else C["text_dim"])

    def _draw_overlay(self, surface, fonts, snap):
        shade = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        shade.fill((8, 12, 20, 110))
        surface.blit(shade, self.rect.topleft)
        if snap.state == "PAUSED":
            title, sub = "PAUSED", "Press SPACE or Resume to continue"
        else:
            title, sub = "READY", "Press SPACE or Start to begin the simulation"
        text(surface, fonts.huge, title, (self.cx, self.cy - 14), anchor="center")
        text(surface, fonts.body, sub, (self.cx, self.cy + 22), C["text_dim"], anchor="center")
