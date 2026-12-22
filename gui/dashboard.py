"""
TrafficDashboard (H-11): the Pygame main loop.

Runs on the MAIN thread only. Each frame it takes one immutable snapshot
from the SimulationManager, renders it, and turns user input into manager
method calls. Worker threads never call any Pygame function.
"""

import pygame

from config import COLORS as C, DIRECTIONS, FPS, SIM_SPEEDS, WINDOW_HEIGHT, WINDOW_WIDTH
from gui.analytics_view import draw_log_card, draw_stats_card, draw_sync_card
from gui.control_panel import ControlPanel
from gui.intersection_view import IntersectionView
from gui.overlays import ComparisonOverlay, DeadlockOverlay
from gui.theme import Fonts, pill, text
from utils.helpers import fmt_time

HEADER_H = 56
VIEW_W = 720
SIDE_X = VIEW_W + 12
SIDE_W = WINDOW_WIDTH - VIEW_W - 24

ALGO_KEYS = {pygame.K_1: "FCFS", pygame.K_2: "SJF", pygame.K_3: "RR", pygame.K_4: "PRIORITY"}
DIR_KEYS = {pygame.K_n: "N", pygame.K_s: "S", pygame.K_e: "E", pygame.K_w: "W"}


class TrafficDashboard:
    def __init__(self, manager):
        pygame.init()
        pygame.display.set_caption("STMS - Smart Traffic Management System")
        self.screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
        self.clock = pygame.time.Clock()
        self.fonts = Fonts()
        self.manager = manager
        self.speed = manager.clock.speed
        self.snapshot = manager.snapshot()

        self.view = IntersectionView((0, HEADER_H, VIEW_W, WINDOW_HEIGHT - HEADER_H))
        self.controls_rect = pygame.Rect(SIDE_X, 68, SIDE_W, 100)
        self.algo_rect = pygame.Rect(SIDE_X, 176, SIDE_W, 68)
        half = (SIDE_W - 8) // 2
        self.stats_rect = pygame.Rect(SIDE_X, 252, half, 170)
        self.sync_rect = pygame.Rect(SIDE_X + half + 8, 252, SIDE_W - half - 8, 170)
        self.emergency_rect = pygame.Rect(SIDE_X, 430, SIDE_W, 70)
        self.log_rect = pygame.Rect(SIDE_X, 508, SIDE_W, WINDOW_HEIGHT - 508 - 12)
        self.overlays = {"compare": ComparisonOverlay(manager), "deadlock": DeadlockOverlay()}
        self.overlay = None                 # name of the open overlay
        self.panel = ControlPanel(self, self.controls_rect, self.algo_rect, self.emergency_rect)

    # -- actions used by the control panel ---------------------------------
    def reset(self):
        self.manager.reset()
        self.manager.set_speed(self.speed)

    def set_speed(self, speed):
        self.speed = speed
        self.manager.set_speed(speed)

    def toggle_overlay(self, name):
        self.overlay = None if self.overlay == name else name
        if self.overlay:
            self.overlays[name].open()

    def _step_speed(self, step):
        i = SIM_SPEEDS.index(self.speed) if self.speed in SIM_SPEEDS else 1
        self.set_speed(SIM_SPEEDS[max(0, min(len(SIM_SPEEDS) - 1, i + step))])

    # -- main loop --------------------------------------------------------
    def run(self):
        running = True
        try:
            while running:
                dt = self.clock.tick(FPS) / 1000.0
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False
                    elif event.type == pygame.KEYDOWN:
                        running = self._on_key(event)
                    elif self.overlay is None:
                        self.panel.handle(event)
                self.snapshot = self.manager.snapshot()
                self._draw(dt)
                pygame.display.flip()
        finally:
            self.overlays["compare"].close()
            self.manager.stop()
            pygame.quit()

    def _on_key(self, event) -> bool:
        if event.key == pygame.K_ESCAPE:
            if self.overlay is None:
                return False
            self.overlay = None
        elif event.key == pygame.K_c:
            self.toggle_overlay("compare")
        elif event.key == pygame.K_g:
            self.toggle_overlay("deadlock")
        elif event.key == pygame.K_SPACE:
            self.manager.toggle_pause()
        elif event.key == pygame.K_r:
            self.reset()
        elif event.key in ALGO_KEYS:
            self.manager.set_algorithm(ALGO_KEYS[event.key])
        elif event.key in DIR_KEYS:
            kind = "fire_truck" if event.mod & pygame.KMOD_SHIFT else "ambulance"
            self.manager.spawn_vehicle(DIR_KEYS[event.key], kind)
        elif event.key == pygame.K_LEFTBRACKET:
            self._step_speed(-1)
        elif event.key == pygame.K_RIGHTBRACKET:
            self._step_speed(1)
        elif event.key in (pygame.K_UP, pygame.K_EQUALS, pygame.K_PLUS):
            self.manager.adjust_traffic(0.05)
        elif event.key in (pygame.K_DOWN, pygame.K_MINUS):
            self.manager.adjust_traffic(-0.05)
        return True

    # -- drawing ----------------------------------------------------------
    def _draw(self, dt):
        snap = self.snapshot
        self.screen.fill(C["background"])
        pygame.draw.rect(self.screen, C["sidebar"], (VIEW_W, HEADER_H, WINDOW_WIDTH - VIEW_W, WINDOW_HEIGHT))
        self.view.draw(self.screen, self.fonts, snap, dt)
        self._draw_header(snap)
        mouse = pygame.mouse.get_pos()
        self.panel.draw(self.screen, self.fonts, snap, mouse)
        draw_stats_card(self.screen, self.fonts, self.stats_rect, snap)
        draw_sync_card(self.screen, self.fonts, self.sync_rect, snap)
        draw_log_card(self.screen, self.fonts, self.log_rect, snap)
        if self.overlay:
            self.overlays[self.overlay].draw(self.screen, self.fonts, snap)

    def _draw_header(self, snap):
        pygame.draw.rect(self.screen, (12, 18, 30), (0, 0, WINDOW_WIDTH, HEADER_H))
        pygame.draw.line(self.screen, C["card_border"], (0, HEADER_H - 1), (WINDOW_WIDTH, HEADER_H - 1))
        # traffic-light logo
        for i, col in enumerate((C["red"], C["yellow"], C["green"])):
            pygame.draw.circle(self.screen, col, (24, 15 + i * 13), 5)
        text(self.screen, self.fonts.title, "STMS", (42, 9))
        text(self.screen, self.fonts.small, "Smart Traffic Management System  ·  OS Lab",
             (42, 34), C["text_dim"])

        state_colors = {"RUNNING": C["green"], "PAUSED": C["yellow"], "STOPPED": C["text_dim"]}
        x = 470
        box = pill(self.screen, self.fonts.small_bold, snap.state, (x, HEADER_H // 2),
                   state_colors[snap.state])
        x = box.right + 22
        for label, value in (("ALGORITHM", snap.algorithm), ("SIM TIME", fmt_time(snap.sim_time)),
                             ("SPEED", f"{snap.speed:g}x"), ("LANES", " ".join(DIRECTIONS))):
            text(self.screen, self.fonts.small, label, (x, 10), C["text_dim"])
            r = text(self.screen, self.fonts.big, value, (x, 24))
            x = max(r.right, x + 70) + 26
        if snap.emergency_direction:
            pill(self.screen, self.fonts.small_bold, f"EMERGENCY · {snap.emergency_direction}",
                 (WINDOW_WIDTH - 170, HEADER_H // 2), C["emergency"])
