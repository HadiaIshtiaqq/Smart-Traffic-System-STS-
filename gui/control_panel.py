"""
Control panel (H-13): start / pause / resume / reset, speed, traffic
intensity, runtime algorithm switching and manual emergency vehicles.

Every button only calls a SimulationManager method - the GUI never mutates
simulation state directly.
"""

import pygame

from config import ALGORITHMS, ARRIVAL_SCALE_STEP, DIRECTIONS, SIM_SPEEDS
from gui.theme import C, draw_card, text


class Button:
    def __init__(self, rect, label, on_click, is_active=None, accent=None, small=False):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.on_click = on_click
        self.is_active = is_active or (lambda: False)
        self.accent = accent or C["accent"]
        self.small = small

    def draw(self, surface, fonts, mouse):
        label = self.label() if callable(self.label) else self.label
        active = self.is_active()
        hover = self.rect.collidepoint(mouse)
        if active:
            bg = self.accent
        elif hover:
            bg = (52, 71, 101)
        else:
            bg = (39, 56, 82)
        pygame.draw.rect(surface, bg, self.rect, border_radius=7)
        if not active:
            pygame.draw.rect(surface, C["card_border"], self.rect, width=1, border_radius=7)
        font = fonts.small_bold if self.small else fonts.body_bold
        fg = (15, 23, 42) if active and self.accent in (C["yellow"], C["green"]) else C["text"]
        text(surface, font, label, self.rect.center, fg, anchor="center")

    def handle(self, event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.rect.collidepoint(event.pos):
            self.on_click()
            return True
        return False


class ControlPanel:
    def __init__(self, dashboard, controls_rect, algo_rect, emergency_rect):
        self.dash = dashboard
        self.controls_rect = pygame.Rect(controls_rect)
        self.algo_rect = pygame.Rect(algo_rect)
        self.emergency_rect = pygame.Rect(emergency_rect)
        self.buttons: list[Button] = []
        self._build()

    @property
    def manager(self):
        return self.dash.manager

    def _build(self):
        x, y = self.controls_rect.x + 12, self.controls_rect.y + 30
        state = lambda: self.dash.snapshot.state if self.dash.snapshot else "STOPPED"

        def start_label():
            s = state()
            return "Pause" if s == "RUNNING" else ("Resume" if s == "PAUSED" else "Start")

        self.buttons += [
            Button((x, y, 92, 30), start_label, self.manager_toggle,
                   is_active=lambda: state() != "RUNNING", accent=C["green"]),
            Button((x + 100, y, 80, 30), "Reset", self.dash.reset),
        ]
        # speed buttons (row 1, right)
        self._speed_label_pos = (x + 198, y + 15)
        sx = x + 250
        for i, sp in enumerate(SIM_SPEEDS):
            self.buttons.append(Button((sx + i * 46, y, 42, 30), f"{sp:g}x",
                                       lambda sp=sp: self.dash.set_speed(sp),
                                       is_active=lambda sp=sp: self.dash.speed == sp, small=True))
        # traffic intensity (row 2)
        ty = y + 36
        tx = x + 130
        self.buttons += [
            Button((tx, ty, 30, 24), "-", lambda: self.manager.adjust_traffic(-ARRIVAL_SCALE_STEP),
                   small=True),
            Button((tx + 92, ty, 30, 24), "+", lambda: self.manager.adjust_traffic(ARRIVAL_SCALE_STEP),
                   small=True),
        ]
        self.buttons += [
            Button((x + 262, ty, 116, 24), "Compare (C)", lambda: self.dash.toggle_overlay("compare"), small=True),
            Button((x + 386, ty, 126, 24), "Banker's / RAG (G)", lambda: self.dash.toggle_overlay("deadlock"),
                   small=True),
        ]
        self._traffic_label_pos = (tx + 61, ty + 12)
        self._traffic_title_pos = (x, ty + 12)

        # algorithm buttons
        ax, ay = self.algo_rect.x + 12, self.algo_rect.y + 30
        w = (self.algo_rect.w - 24 - 3 * 8) // 4
        for i, name in enumerate(ALGORITHMS):
            label = "Round Robin" if name == "RR" else name.title() if name == "PRIORITY" else name
            self.buttons.append(Button((ax + i * (w + 8), ay, w, 30), f"{i + 1}  {label}",
                                       lambda n=name: self.manager.set_algorithm(n),
                                       is_active=lambda n=name: self.manager.algorithm == n))

        # emergency buttons
        ex, ey = self.emergency_rect.x + 12, self.emergency_rect.y + 30
        for i, d in enumerate(DIRECTIONS):
            self.buttons.append(Button((ex + i * 58, ey, 52, 30), d,
                                       lambda d=d: self.manager.spawn_vehicle(d, "ambulance"),
                                       accent=C["emergency"]))
        self._emergency_status_pos = (ex + 4 * 58 + 10, ey)

    def manager_toggle(self):
        self.manager.toggle_pause()

    def handle(self, event) -> bool:
        return any(b.handle(event) for b in self.buttons)

    def draw(self, surface, fonts, snap, mouse):
        draw_card(surface, fonts, self.controls_rect, "Simulation controls",
                  "SPACE start/pause  ·  R reset  ·  [ ] speed")
        fallback = "*fallback" in (snap.phase_reason or "")
        draw_card(surface, fonts, self.algo_rect, "Scheduling algorithm",
                  "scheduler failed - fallback rotation" if fallback else "keys 1-4",
                  C["yellow"] if fallback else None)
        draw_card(surface, fonts, self.emergency_rect, "Emergency vehicles",
                  "N/S/E/W key = ambulance  ·  Shift = fire truck")

        text(surface, fonts.small, "Speed", self._speed_label_pos, C["text_dim"], anchor="midleft")
        text(surface, fonts.small, "Traffic intensity", self._traffic_title_pos, C["text_dim"],
             anchor="midleft")
        text(surface, fonts.body_bold, f"x{snap.arrival_scale:.2f}", self._traffic_label_pos, anchor="center")

        for b in self.buttons:
            b.draw(surface, fonts, mouse)

        # emergency status
        x, y = self._emergency_status_pos
        if snap.emergency_direction:
            status, color = f"PREEMPTING - corridor to {snap.emergency_direction}", C["emergency"]
        elif snap.emergency_pending:
            status, color = f"Pending: {', '.join(snap.emergency_pending)}", C["yellow"]
        else:
            status, color = "No active emergency", C["text_dim"]
        text(surface, fonts.body_bold, status, (x, y), color)
        text(surface, fonts.small, f"Detected {snap.emergencies_detected}  ·  Preemptions {snap.preemptions}",
             (x, y + 18), C["text_dim"])
