"""
Full-window panels opened from the dashboard:

* ComparisonOverlay (key C): runs the algorithm comparison in the background
  and shows the Matplotlib chart.
* DeadlockOverlay (key G): live Banker's tables and Resource Allocation Graph,
  next to the four-way gridlock that Banker's Algorithm avoids.
"""

import os
import tempfile
import threading

import pygame

from analytics.comparison import COMPARE_SPEED, compare_algorithms, save_chart
from config import DIRECTIONS, RESOURCE_NAMES, WINDOW_HEIGHT, WINDOW_WIDTH, zone_vector
from gui.theme import C, DIRECTION_COLORS, draw_card, text
from synchronization.deadlock_demo import gridlock_with_bankers, gridlock_without_avoidance
from synchronization.resource_graph import ResourceAllocationGraph

PANEL = pygame.Rect(50, 30, WINDOW_WIDTH - 100, WINDOW_HEIGHT - 60)
COMPARE_SECONDS, COMPARE_SEEDS = 120.0, (1, 2)


def _open_panel(surface, fonts, title):
    shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    shade.fill((8, 12, 20, 200))
    surface.blit(shade, (0, 0))
    draw_card(surface, fonts, PANEL, title, "press the same key or Esc to close")


class ComparisonOverlay:
    def __init__(self, manager):
        self._manager = manager
        self._cancel = threading.Event()
        self._thread = None
        self._progress = (0, 1)
        self._chart_path = None
        self._error = None
        self._scale = 0.0
        self._image = None

    def open(self):
        """Start a comparison at the current traffic intensity."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._scale = self._manager.arrival_scale
        self._progress, self._chart_path, self._error, self._image = (0, 1), None, None, None
        self._thread = threading.Thread(target=self._work, name="Comparison", daemon=True)
        self._thread.start()

    def close(self):
        """Called when the dashboard quits."""
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(3)

    def _work(self):
        try:
            results = compare_algorithms(duration=COMPARE_SECONDS, seeds=COMPARE_SEEDS,
                                         arrival_scale=self._scale, cancel=self._cancel,
                                         progress=lambda done, total: setattr(self, "_progress", (done, total)))
            if results:
                path = os.path.join(tempfile.mkdtemp(prefix="stms-"), "comparison.png")
                save_chart(results, path, dark=True)
                self._chart_path = path
        except Exception as exc:            # shown in the panel instead of killing the thread silently
            self._error = f"Comparison failed: {exc!r}"

    def draw(self, surface, fonts, snap):
        _open_panel(surface, fonts, "Algorithm comparison")
        text(surface, fonts.body, f"Each algorithm runs {len(COMPARE_SEEDS)} x {COMPARE_SECONDS:.0f} simulated seconds "
             f"with the same random seeds, traffic intensity x{self._scale:.2f}",
             (PANEL.x + 24, PANEL.y + 34), C["text_dim"])
        if self._error:
            text(surface, fonts.body_bold, self._error, PANEL.center, C["red"], anchor="center")
        elif self._chart_path:
            if self._image is None:         # Pygame calls stay on the main thread
                self._image = pygame.image.load(self._chart_path).convert()
            surface.blit(self._image, self._image.get_rect(center=(PANEL.centerx, PANEL.centery + 24)))
        else:
            done, total = self._progress
            bar = pygame.Rect(0, 0, 420, 14)
            bar.center = PANEL.center
            pygame.draw.rect(surface, (39, 56, 82), bar, border_radius=7)
            if done:
                pygame.draw.rect(surface, C["accent"], (bar.x, bar.y, bar.w * done // total, bar.h),
                                 border_radius=7)
            text(surface, fonts.h2, f"Running simulations...  {done}/{total} finished" if done
                 else "Running simulations...", (PANEL.centerx, bar.y - 24), anchor="center")
            text(surface, fonts.small, f"about {2 * COMPARE_SECONDS / COMPARE_SPEED:.0f} seconds; "
                 "you can close this panel and come back", (PANEL.centerx, bar.bottom + 18),
                 C["text_dim"], anchor="center")


class DeadlockOverlay:
    def __init__(self):
        self._gridlock = gridlock_without_avoidance()
        self._avoided, self._log, _ = gridlock_with_bankers()

    def open(self):
        pass

    def draw(self, surface, fonts, snap):
        _open_panel(surface, fonts, "Deadlock management: Banker's Algorithm and Resource Allocation Graph")
        x, y = PANEL.x + 24, PANEL.y + 40
        bank = snap.intersection["bankers"]
        if bank is not None:
            text(surface, fonts.h2, "LIVE: intersection zones now", (x, y))
            self._tables(surface, fonts, x, y + 28, bank)
            waiting = snap.intersection["waiting_requests"]
            live = ResourceAllocationGraph(RESOURCE_NAMES).build(
                bank["allocation"], {d: waiting.get(d, zone_vector()) for d in DIRECTIONS})
            self._graph(surface, fonts, (x + 250, y + 440), live)
        rx = PANEL.x + 620
        pygame.draw.line(surface, C["card_border"], (rx - 24, PANEL.y + 40), (rx - 24, PANEL.bottom - 24))
        text(surface, fonts.h2, "EXAMPLE: N, E, S, W all take their entry zone", (rx, y))
        text(surface, fonts.body_bold, "Without avoidance", (rx + 130, y + 30), C["red"], anchor="midtop")
        text(surface, fonts.body_bold, "With Banker's Algorithm", (rx + 400, y + 30), C["green"], anchor="midtop")
        self._graph(surface, fonts, (rx + 130, y + 190), self._gridlock)
        self._graph(surface, fonts, (rx + 400, y + 190), self._avoided)
        for i, line in enumerate(self._log):
            text(surface, fonts.small, line, (rx, y + 362 + i * 20),
                 C["yellow"] if "DENIED" in line else C["text"])
        ly = y + 362 + len(self._log) * 20 + 16
        self._arrow(surface, (rx, ly + 8), (rx + 40, ly + 8), C["green"])
        text(surface, fonts.small, "zone is held by the movement", (rx + 50, ly), C["text_dim"])
        self._arrow(surface, (rx + 240, ly + 8), (rx + 280, ly + 8), C["yellow"])
        text(surface, fonts.small, "movement waits for the zone", (rx + 290, ly), C["text_dim"])

    def _tables(self, surface, fonts, x, y, bank):
        names = [n.replace("zone_", "") for n in bank["resources"]]
        groups = (("Allocation", bank["allocation"]), ("Max claim", bank["max"]), ("Need", bank["need"]))
        for g, (title, table) in enumerate(groups):
            gx = x + 40 + g * 166
            text(surface, fonts.small_bold, title, (gx, y), C["text_dim"])
            for i, n in enumerate(names):
                text(surface, fonts.small, n, (gx + 14 + i * 34, y + 18), C["text_dim"], anchor="midtop")
            for r, d in enumerate(DIRECTIONS):
                for i, value in enumerate(table[d]):
                    text(surface, fonts.body_bold, value, (gx + 14 + i * 34, y + 38 + r * 20),
                         C["text"] if value else (84, 100, 124), anchor="midtop")
        for r, d in enumerate(DIRECTIONS):
            text(surface, fonts.body_bold, d, (x + 6, y + 38 + r * 20), DIRECTION_COLORS[d])
        yy = y + 128
        free = "  ".join(f"{n}={v}" for n, v in zip(names, bank["available"]))
        text(surface, fonts.body, f"Available:  {free}", (x, yy))
        text(surface, fonts.body, f"Safe sequence:  {' -> '.join(bank['safe_sequence'])}", (x, yy + 20),
             C["green"] if bank["safe"] else C["red"])
        text(surface, fonts.body, f"Requests granted {bank['granted']}, denied {bank['denied']}", (x, yy + 40),
             C["text_dim"])

    def _graph(self, surface, fonts, center, graph):
        """Zones at the corners, movements on the sides, as in the intersection."""
        cx, cy = center
        half = 96
        cycle = graph.find_cycle()
        pos = {"zone_NW": (-half, -half), "zone_NE": (half, -half),
               "zone_SW": (-half, half), "zone_SE": (half, half),
               "N": (half, 0), "E": (0, half), "S": (-half, 0), "W": (0, -half)}
        # N sits between NE and SE, the zones of its path, and so on.
        pos = {k: (cx + px, cy + py) for k, (px, py) in pos.items()}
        for a, b in graph.edges:
            color = C["red"] if a in cycle and b in cycle else \
                C["green"] if (a, b) in graph.assignments else C["yellow"]
            self._arrow(surface, pos[a], pos[b], color, margin=24)
        for name in RESOURCE_NAMES:
            box = pygame.Rect(0, 0, 40, 30)
            box.center = pos[name]
            pygame.draw.rect(surface, (39, 56, 82), box, border_radius=4)
            pygame.draw.rect(surface, C["text_dim"], box, 1, border_radius=4)
            text(surface, fonts.small_bold, name.replace("zone_", ""), box.center, anchor="center")
        for d in DIRECTIONS:
            pygame.draw.circle(surface, DIRECTION_COLORS[d], pos[d], 17)
            text(surface, fonts.body_bold, d, pos[d], (15, 23, 42), anchor="center")
        label, color = (("Cycle: DEADLOCK", C["red"]) if cycle else ("No cycle: no deadlock", C["green"]))
        text(surface, fonts.body_bold, label, (cx, cy + half + 34), color, anchor="center")

    @staticmethod
    def _arrow(surface, a, b, color, margin=0):
        start, end = pygame.Vector2(a), pygame.Vector2(b)
        step = (end - start).normalize()
        start, end = start + step * margin, end - step * margin
        side = pygame.Vector2(-step.y, step.x)
        pygame.draw.line(surface, color, start, end, 3)
        pygame.draw.polygon(surface, color, [end + step * 3, end - step * 8 + side * 6, end - step * 8 - side * 6])
