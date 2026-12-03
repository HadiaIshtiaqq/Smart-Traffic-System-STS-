"""
Live statistics and synchronization panels for the dashboard.

Traffic statistics come from the simulation. Waiting time, turnaround,
throughput and utilization come from MetricsCalculator and show "pending"
until that module is implemented.
"""

import pygame

from config import DIRECTIONS
from gui.theme import C, CATEGORY_COLORS, DIRECTION_COLORS, draw_card, fit_text, text


def _row(surface, fonts, x, y, w, label, value, color=None):
    text(surface, fonts.small, label, (x, y), C["text_dim"])
    text(surface, fonts.body_bold, value, (x + w, y - 1), color or C["text"], anchor="topright")


def draw_stats_card(surface, fonts, rect, snap):
    body = draw_card(surface, fonts, rect, "Traffic statistics")
    x, y, w = body.x, body.y, body.w
    _row(surface, fonts, x, y, w, "Vehicles generated", str(snap.total_generated))
    _row(surface, fonts, x, y + 19, w, "Vehicles waiting", str(snap.waiting_count))
    _row(surface, fonts, x, y + 38, w, "Vehicles completed", str(snap.total_completed))
    _row(surface, fonts, x, y + 57, w, "Scheduling decisions", str(snap.decisions))

    m = snap.metrics
    if m:
        _row(surface, fonts, x, y + 76, w, "Avg waiting time", f"{m.get('avg_waiting_time', 0):.1f} s")
        _row(surface, fonts, x, y + 95, w, "Throughput", f"{m.get('throughput_per_min', 0):.1f} /min")
    else:
        _row(surface, fonts, x, y + 76, w, "Avg wait / throughput", "pending", C["text_dim"])
        text(surface, fonts.small, "metrics module not implemented", (x, y + 95), C["text_dim"])


def draw_sync_card(surface, fonts, rect, snap):
    inter = snap.intersection
    body = draw_card(surface, fonts, rect, "Synchronization")
    x, y, w = body.x, body.y, body.w

    occ = ", ".join(inter["occupants"]) or "free"
    _row(surface, fonts, x, y, w, "Intersection", f"{occ}  ({inter['in_box']} inside)",
         DIRECTION_COLORS.get(inter["occupants"][0]) if inter["occupants"] else C["text_dim"])
    sem = f"{inter['semaphore_available']}/{inter['semaphore_capacity']} free"
    _row(surface, fonts, x, y + 19, w, "Semaphore (zone)", sem,
         C["green"] if inter["semaphore_available"] else C["yellow"])
    _row(surface, fonts, x, y + 38, w, "Mutex acq / waits",
         f"{snap.mutex['acquisitions']} / {snap.mutex['contentions']}")
    v = inter["violations"]
    _row(surface, fonts, x, y + 57, w, "Conflict violations", str(v), C["green"] if v == 0 else C["red"])

    # lane slot semaphores (bounded buffers)
    text(surface, fonts.small, "Lane slot semaphores (free)", (x, y + 78), C["text_dim"])
    cw = (w - 3 * 6) // 4
    for i, d in enumerate(DIRECTIONS):
        free = snap.lane_free_slots[d]
        cell = pygame.Rect(x + i * (cw + 6), y + 96, cw, 18)
        pygame.draw.rect(surface, (39, 56, 82), cell, border_radius=4)
        text(surface, fonts.small_bold, f"{d}  {free}", cell.center,
             DIRECTION_COLORS[d] if free else C["red"], anchor="center")

    alive = sum(1 for _, a in snap.threads if a)
    text(surface, fonts.small, f"Worker threads alive: {alive}/{len(snap.threads)}",
         (x + w, rect.y + 9), C["green"] if alive == len(snap.threads) else C["text_dim"],
         anchor="topright")


def draw_log_card(surface, fonts, rect, snap):
    body = draw_card(surface, fonts, rect, "Event log", "scheduling · signals · mutex · semaphore · emergency")
    line_h = 15
    max_lines = body.h // line_h
    logs = snap.logs[-max_lines:]
    for i, e in enumerate(logs):
        y = body.y + i * line_h
        text(surface, fonts.mono, f"{e.sim_time:6.1f}s", (body.x, y), C["text_dim"])
        color = CATEGORY_COLORS.get(e.category, C["text"])
        text(surface, fonts.mono, e.category[:9], (body.x + 58, y), color)
        msg = fit_text(fonts.mono, e.message, body.w - 132)
        text(surface, fonts.mono, msg, (body.x + 132, y), C["text"])
