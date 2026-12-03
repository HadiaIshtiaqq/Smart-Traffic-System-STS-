"""Shared fonts, colours and drawing helpers for the dashboard."""

import pygame

from config import COLORS

C = COLORS

CATEGORY_COLORS = {
    "SCHED": (96, 165, 250),
    "SIGNAL": (74, 222, 128),
    "MUTEX": (192, 132, 252),
    "SEM": (45, 212, 191),
    "INTERSECT": (226, 232, 240),
    "EMERGENCY": C["emergency"],
    "BANKER": (244, 114, 182),
    "GEN": C["text_dim"],
    "SYSTEM": C["text_dim"],
}

DIRECTION_COLORS = {
    "N": (96, 165, 250),
    "S": (167, 139, 250),
    "E": (52, 211, 153),
    "W": (251, 191, 36),
}


class Fonts:
    def __init__(self):
        ui = "segoeui,helveticaneue,arial"
        mono = "consolas,menlo,dejavusansmono,couriernew"
        self.title = pygame.font.SysFont(ui, 22, bold=True)
        self.h2 = pygame.font.SysFont(ui, 15, bold=True)
        self.body = pygame.font.SysFont(ui, 14)
        self.body_bold = pygame.font.SysFont(ui, 14, bold=True)
        self.small = pygame.font.SysFont(ui, 12)
        self.small_bold = pygame.font.SysFont(ui, 12, bold=True)
        self.big = pygame.font.SysFont(ui, 20, bold=True)
        self.huge = pygame.font.SysFont(ui, 40, bold=True)
        self.mono = pygame.font.SysFont(mono, 12)


def text(surface, font, value, pos, color=None, anchor="topleft"):
    img = font.render(str(value), True, color or C["text"])
    rect = img.get_rect(**{anchor: pos})
    surface.blit(img, rect)
    return rect


def draw_card(surface, fonts, rect, title, right_text=None, right_color=None):
    """Draw a dashboard card and return the content rect below its title."""
    pygame.draw.rect(surface, C["card"], rect, border_radius=10)
    pygame.draw.rect(surface, C["card_border"], rect, width=1, border_radius=10)
    text(surface, fonts.small_bold, title.upper(), (rect.x + 12, rect.y + 9), C["text_dim"])
    if right_text:
        text(surface, fonts.small, right_text, (rect.right - 12, rect.y + 9),
             right_color or C["text_dim"], anchor="topright")
    return pygame.Rect(rect.x + 12, rect.y + 28, rect.w - 24, rect.h - 36)


def fit_text(font, value, max_width):
    if font.size(value)[0] <= max_width:
        return value
    while value and font.size(value + "...")[0] > max_width:
        value = value[:-1]
    return value + "..."


def pill(surface, font, label, center_left, bg, fg=None):
    img = font.render(label, True, fg or (15, 23, 42))
    rect = img.get_rect()
    box = pygame.Rect(0, 0, rect.w + 16, rect.h + 6)
    box.midleft = center_left
    pygame.draw.rect(surface, bg, box, border_radius=box.h // 2)
    surface.blit(img, img.get_rect(center=box.center))
    return box
