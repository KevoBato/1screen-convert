# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Interface « Lanceur » (fork) : 1Screen Convert dans le style d'un lanceur de jeux, scene de coucher de soleil.

Meme logique que les autres fenetres : le `Controller` existant (verifications, fil de travail, annulation) et le
service partage ; cette vue n'ajoute aucune regle de conversion et n'en desactive aucune. Elle affiche
`romconvert_model.build()` (textes anglais, 16 controles reels) et, en plus de gui3, laisse choisir la sortie parmi
celles que le catalogue propose (`Controller.select_output`).

Tout est dessine sur un seul Canvas : la scene (ciel, soleil, montagne, lac) n'est redessinee qu'au redimensionnement,
l'interface (onglets, boutons, listes, pastilles, cartes) a chaque rafraichissement. Tk n'a pas de transparence : les
cartes « translucides » melangent leur couleur a celle de la scene a leur hauteur.

Titre : lettrage jaune cerne de bleu, en arc, a la maniere du logo Pokemon. Aucune police n'est livree : si une police
(.ttf / .otf) est deposee dans `donnees-locales/polices/`, elle est chargee pour ce seul processus (Windows,
AddFontResourceEx FR_PRIVATE, rien n'est installe) et utilisee si c'est « Pokemon Solid » ; sinon Arial Black.

Clavier : Ctrl+O choisir une ROM · Ctrl+Entree convertir · Echap annuler (ou fermer une fenetre) · F1 aide.
Glisser-deposer d'un fichier .nds (Windows).
"""

from __future__ import annotations

import math
import pathlib
import sys

from . import APP_VERSION
from .controller import Controller
from .dnd_windows import DropTarget
from .gui3 import _work_area, blend, can_open_paths, open_path, rounded
from .presenter import abreger_milieu
from .romconvert_model import APP_TITLE, build, size_text

POLL_MS = 100
MIN_W, MIN_H = 1040, 700          # surface logique minimale (px a 100 %)
START_W, START_H = 1260, 800
LOGO_FAMILIES = ("Pokemon Solid", "Pokémon Solid", "Pokemon Solid Normal")
LOGO_FALLBACK = ("Arial Black", "Segoe UI Black", "Arial")
FONT_FOLDER = "polices"
FR_PRIVATE = 0x10

COL = {
    "ink": "#fff4ee", "ink2": "#f3d9d2", "ink3": "#d7b4b4", "nav": "#e6e9ff", "chip_ink": "#cfe3ff",
    "yellow": "#f2d64b", "yellow_hi": "#ffe46a", "yellow_ink": "#3b2f12",
    "orange": "#c96b45", "orange_hi": "#dc7c55", "pill": "#b5644a", "pill_hi": "#c87358",
    "off": "#7d5a5e", "off_ink": "#c9a9a6", "tint": "#3a2030", "accent": "#f5c84a",
    "ok": "#7fe0b0", "run": "#f5c84a", "err": "#ff8f8f", "idle": "#bfa3a8",
    "logo_fill": "#ffcb05", "logo_line": "#3c5aa6", "logo_shadow": "#1d2a66",
}
# Degrades de la scene (position relative, couleur) : ciel jusqu'a l'horizon, lac en dessous.
SKY = ((0.0, "#2a2040"), (0.35, "#663f74"), (0.72, "#c8707f"), (1.0, "#f4a66a"))
WATER = ((0.0, "#e2976f"), (0.25, "#9a5b6c"), (1.0, "#2a1c2e"))
HORIZON = 0.64
BADGE = {"ok": "ok", "warn": "run", "run": "run", "err": "err", "idle": "idle"}
REGIONS_EN = {"Allemagne": "Germany", "Etats-Unis": "USA", "Italie": "Italy", "Japon": "Japan", "Coree": "Korea",
              "Espagne": "Spain", "inconnue": "unknown region"}
TIPS = ("melonDS: View → Screen sizing → Top only.",
        "Map L+R to one easy button: it swaps the screens.",
        "Copy your .sav next to the new file, with the same name.")


def gradient(stops, t: float) -> str:
    t = max(0.0, min(1.0, t))
    for (t1, c1), (t2, c2) in zip(stops, stops[1:]):
        if t <= t2:
            return blend(c1, c2, (t - t1) / (t2 - t1) if t2 > t1 else 0.0)
    return stops[-1][1]


def scene_color(y: float, h: float) -> str:
    """Couleur de la scene a la hauteur y (sans soleil ni montagne) : sert aux cartes « translucides »."""
    horizon = h * HORIZON
    if y < horizon:
        return gradient(SKY, y / horizon)
    return gradient(WATER, (y - horizon) / max(1.0, h - horizon))


def fit_scale(dpi_scale: float, work_w: int, work_h: int) -> float:
    """Echelle de Windows, reduite si la surface minimale ne tient pas dans la zone utile (jamais sous 75 %)."""
    fit = min((work_w - 16) / MIN_W, (work_h - 40) / MIN_H)
    return max(0.75, min(dpi_scale, fit))


def load_private_fonts(folder: pathlib.Path) -> list[str]:
    """Charge les polices deposees par l'utilisateur pour ce seul processus (Windows) ; rien n'est installe."""
    loaded = []
    if sys.platform != "win32":
        return loaded
    try:
        import ctypes
        files = sorted(p for p in pathlib.Path(folder).iterdir() if p.suffix.lower() in (".ttf", ".otf"))
    except (OSError, ImportError):
        return loaded
    for path in files[:8]:
        try:
            if ctypes.windll.gdi32.AddFontResourceExW(str(path), FR_PRIVATE, 0):
                loaded.append(path.name)
        except Exception:
            pass
    return loaded


def arc_sizes(count: int, size: int, low: float = 0.8) -> list[int]:
    """Taille de chaque lettre du titre : plus grande au milieu, d'ou l'arc du haut (bas des lettres aligne)."""
    if count <= 1:
        return [size] * count
    return [round(size * (low + (1 - low) * math.sin(math.pi * i / (count - 1)))) for i in range(count)]


def fit_label(font, text: str, width: int, middle: bool = False) -> str:
    """Texte raccourci (…) pour tenir dans `width` px ; au milieu pour un chemin (debut et fin restent lisibles)."""
    if font.measure(text) <= width:
        return text
    if middle:
        for limit in range(len(text) - 1, 4, -1):
            short = abreger_milieu(text, limit)
            if font.measure(short) <= width:
                return short
    while text and font.measure(text + "…") > width:
        text = text[:-1]
    return text + "…"


class LauncherView:
    def __init__(self, root, tk, filedialog, controller: Controller | None = None, simpledialog=None,
                 fonts_loaded=()):
        import tkinter.font as tkfont
        self.root, self.tk, self.filedialog, self.simpledialog, self.tkfont = root, tk, filedialog, simpledialog, tkfont
        self.controller = controller or Controller()
        self.controller.view = self
        self.fonts_loaded = list(fonts_loaded)
        self.drop = DropTarget()
        self._after = self._redraw_job = None
        self._size = (0, 0)
        self.model = None
        self.help_window = self.tips_window = self.notes_window = self.report_window = None
        work_w, work_h = _work_area(root)
        self.scale = fit_scale(max(1.0, root.winfo_fpixels("1i") / 96.0), work_w, work_h)
        w = min(self.px(START_W), work_w - self.px(16))
        h = min(self.px(START_H), work_h - self.px(40))
        root.title(f"{APP_TITLE} {APP_VERSION}")
        root.configure(bg=SKY[0][1])
        root.geometry(f"{w}x{h}")
        root.minsize(min(w, self.px(MIN_W)), min(h, self.px(MIN_H)))
        self._fonts()
        self.cv = tk.Canvas(root, bg=SKY[0][1], highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Configure>", self._on_configure)
        self.drop.enable(root, self.on_drop)
        self._bind_keys()
        self.refresh()
        self._after = root.after(POLL_MS, self._tick)

    # ------------------------------------------------------------------ fondations
    def px(self, v) -> int:
        return int(round(v * self.scale))

    def _family(self, names, fallback=()):
        have = {f.lower(): f for f in self.tkfont.families(self.root)}
        for n in (*names, *fallback):
            if n.lower() in have:
                return have[n.lower()]
        return (fallback or names)[-1]

    def _fonts(self):
        F = self.tkfont.Font
        text = self._family(("Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", "Arial"))
        semi = self._family(("Segoe UI Variable Display Semib", "Segoe UI Semibold", "Segoe UI", "Arial"))
        self.logo_family = self._family(LOGO_FAMILIES, LOGO_FALLBACK)
        self.logo_is_pokemon = self.logo_family.lower() in {n.lower() for n in LOGO_FAMILIES}

        def f(family, size, weight="normal"):
            return F(self.root, family=family, size=-self.px(size), weight=weight)
        self.f = {"nav": f(semi, 15, "bold"), "h2": f(semi, 22, "bold"), "body": f(text, 15), "body_b": f(semi, 15, "bold"),
                  "small": f(text, 13), "small_b": f(semi, 13, "bold"), "btn": f(semi, 22, "bold"),
                  "btn2": f(semi, 18, "bold"), "pill": f(semi, 15, "bold"), "chip": f(semi, 13, "bold"),
                  "card_h": f(semi, 17, "bold"), "tiny": f(text, 12), "check": f(text, 12)}
        self._logo_fonts = {}

    def _logo_font(self, size):
        if size not in self._logo_fonts:
            weight = "normal" if self.logo_is_pokemon or self.logo_family == "Segoe UI Black" else "bold"
            self._logo_fonts[size] = self.tkfont.Font(self.root, family=self.logo_family, size=-size, weight=weight)
        return self._logo_fonts[size]

    def _bind_keys(self):
        r = self.root
        r.bind("<Control-o>", lambda _e: self.on_choose_rom())
        r.bind("<Control-Return>", lambda _e: self.on_start())
        r.bind("<Escape>", self._on_escape)
        r.bind("<F1>", lambda _e: self.show_help())

    def _on_configure(self, event):
        if (event.width, event.height) == self._size:
            return
        self._size = (event.width, event.height)
        if self._redraw_job is not None:
            self.root.after_cancel(self._redraw_job)
        self._redraw_job = self.root.after(30, self._redraw_all)

    def _redraw_all(self):
        self._redraw_job = None
        self._draw_scene()
        self._draw_logo()
        self._draw_ui()

    # ------------------------------------------------------------------ scene (au redimensionnement)
    def _draw_scene(self):
        cv, px = self.cv, self.px
        w, h = self._size
        cv.delete("scene")
        horizon = int(h * HORIZON)
        step = max(1, px(2))
        for y in range(0, horizon, step):
            cv.create_rectangle(0, y, w, y + step, fill=scene_color(y, h), outline="", tags="scene")
        # soleil a demi couche : halo puis disque, recouverts plus bas par le lac
        sx, sy = w * 0.60, horizon + px(6)
        for i in range(14, 0, -1):
            r = px(18 + i * 9)
            cv.create_oval(sx - r, sy - r, sx + r, sy + r, outline="", tags="scene",
                           fill=blend(scene_color(sy - r * 0.6, h), "#fff0c4", (1 - i / 14) ** 2 * 0.9))
        cv.create_oval(sx - px(34), sy - px(34), sx + px(34), sy + px(34), fill="#fff6dc", outline="", tags="scene")
        # montagne et colline
        mx = w * 0.80
        main = (w * 0.52, horizon, w * 0.66, horizon - h * 0.12, mx - w * 0.04, h * 0.30, mx, h * 0.27,
                mx + w * 0.035, h * 0.30, w * 0.93, horizon - h * 0.15, w * 1.06, horizon)
        cv.create_polygon(main, smooth=True, fill="#9a6585", outline="", tags="scene")
        cv.create_polygon(mx, h * 0.27, mx + w * 0.035, h * 0.30, w * 0.93, horizon - h * 0.15, w * 1.06, horizon,
                          mx + w * 0.02, horizon, smooth=True, fill="#7d4c6e", outline="", tags="scene")
        cv.create_polygon(mx - w * 0.004, h * 0.272, mx - w * 0.045, h * 0.30, w * 0.69, horizon - h * 0.16,
                          w * 0.72, horizon - h * 0.17, mx - w * 0.02, h * 0.33, smooth=True,
                          fill="#b47a92", outline="", tags="scene")          # versant eclaire par le soleil
        cv.create_polygon(w * 0.64, horizon, w * 0.74, horizon - h * 0.07, w * 0.79, horizon - h * 0.085,
                          w * 0.86, horizon - h * 0.05, w * 0.95, horizon, smooth=True, fill="#5e3a58", outline="",
                          tags="scene")
        for i, (fx, fy) in enumerate(((0.74, 0.055), (0.765, 0.07), (0.79, 0.06), (0.81, 0.045), (0.835, 0.04))):
            r = px(2.5 if i % 2 else 3.5)
            cv.create_oval(w * fx - r, horizon - h * fy - r, w * fx + r, horizon - h * fy + r, fill="#ffd27a",
                           outline="", tags="scene")
        # lac, reflets du soleil, rangee d'arbres
        for y in range(horizon, h, step):
            cv.create_rectangle(0, y, w, y + step, fill=scene_color(y, h), outline="", tags="scene")
        for i in range(9):
            y = horizon + px(8 + i * 11)
            half = px(70 - i * 6)
            cv.create_line(sx - half, y, sx + half, y, fill=blend(scene_color(y, h), "#ffe2b0", 0.55 - i * 0.05),
                           width=max(1, px(3)), capstyle="round", tags="scene")
        x = w * 0.55
        k = 0
        while x < w + px(30):
            r = px(14 + (k * 7) % 13)
            cv.create_oval(x - r, horizon - r * 1.3, x + r, horizon + px(4), fill="#2f1f2f", outline="", tags="scene")
            x += r * 1.25
            k += 1
        cv.tag_lower("scene")

    def _draw_logo(self):
        """Titre en arc : ombre bleu nuit, contour bleu, remplissage jaune (lettre par lettre)."""
        cv, px = self.cv, self.px
        cv.delete("logo")
        x, base = px(54), px(180 if self.logo_is_pokemon else 162)      # Pokemon Solid : lettres plus hautes
        text = APP_TITLE
        sizes = arc_sizes(len(text), px(56))
        glyphs = []
        for ch, size in zip(text, sizes):
            font = self._logo_font(size)
            glyphs.append((x, ch, font))
            x += font.measure(ch) - px(1)
        stroke, shadow = px(4), px(5)
        rings = [(stroke * math.cos(a), stroke * math.sin(a)) for a in (i * math.pi / 8 for i in range(16))]
        for dx, dy, color in ([(ox + shadow * 0.5, oy + shadow, COL["logo_shadow"]) for ox, oy in rings]
                              + [(ox, oy, COL["logo_line"]) for ox, oy in rings]
                              + [(0, 0, COL["logo_fill"])]):
            for gx, ch, font in glyphs:
                if ch != " ":
                    cv.create_text(gx + dx, base + dy, text=ch, font=font, fill=color, anchor="sw", tags="logo")
        self.logo_right = x
        cv.tag_raise("logo", "scene")

    # ------------------------------------------------------------------ elements de l'interface
    def _bind(self, tag, command, hover=None, base=None):
        cv = self.cv
        if command is None:
            for seq in ("<Button-1>", "<Enter>", "<Leave>"):
                cv.tag_bind(tag, seq, "")
            return
        cv.tag_bind(tag, "<Button-1>", lambda _e: command())

        def enter(_e):
            cv.configure(cursor="hand2")
            if hover:
                cv.itemconfigure(tag + ".bg", fill=hover)

        def leave(_e):
            cv.configure(cursor="")
            if base:
                cv.itemconfigure(tag + ".bg", fill=base)
        cv.tag_bind(tag, "<Enter>", enter)
        cv.tag_bind(tag, "<Leave>", leave)

    def _button(self, tag, x, y, w, h, text, kind, command, enabled=True, font="btn", icon=None):
        cv, px = self.cv, self.px
        fill, hover, ink = {"yellow": (COL["yellow"], COL["yellow_hi"], COL["yellow_ink"]),
                            "orange": (COL["orange"], COL["orange_hi"], COL["ink"]),
                            "pill": (COL["pill"], COL["pill_hi"], COL["ink"])}[kind]
        if not enabled:
            fill, hover, ink = COL["off"], None, COL["off_ink"]
        r = px(12 if h > px(50) else 10)
        rounded(cv, x + px(2), y + px(4), x + w + px(2), y + h + px(4), r, fill=blend(fill, "#000000", 0.45),
                outline="", tags=("ui",))
        rounded(cv, x, y, x + w, y + h, r, fill=fill, outline="", tags=("ui", tag, tag + ".bg"))
        label = f"{icon}  {text}" if icon else text
        cv.create_text(x + w / 2, y + h / 2, text=fit_label(self.f[font], label, w - px(20)), fill=ink,
                       font=self.f[font], tags=("ui", tag))
        self._bind(tag, command if enabled else None, hover, fill)

    def _pill(self, tag, x, y, w, h, text, command, enabled=True, arrow="⌄", middle=False):
        cv, px = self.cv, self.px
        fill = COL["pill"] if enabled else blend(COL["pill"], scene_color(y, self._size[1]), 0.55)
        ink = COL["ink"] if enabled else COL["ink3"]
        rounded(cv, x, y, x + w, y + h, px(10), fill=fill, outline="", tags=("ui", tag, tag + ".bg"))
        cv.create_text(x + px(16), y + h / 2, text=fit_label(self.f["pill"], text, w - px(52), middle), anchor="w",
                       fill=ink, font=self.f["pill"], tags=("ui", tag))
        if arrow:
            cv.create_text(x + w - px(20), y + h / 2 - px(3), text=arrow, fill=ink, font=self.f["pill"],
                           tags=("ui", tag))
        self._bind(tag, command if enabled else None, COL["pill_hi"], fill)

    def _chip(self, x, y, text, kind=None) -> int:
        cv, px = self.cv, self.px
        h = px(32)
        dot = px(14) if kind else 0
        w = self.f["chip"].measure(text) + px(28) + dot
        rounded(cv, x, y, x + w, y + h, h / 2, fill=blend(scene_color(y + h / 2, self._size[1]), COL["tint"], 0.6),
                outline="", tags="ui")
        tx = x + px(14)
        if kind:
            cv.create_oval(tx, y + h / 2 - px(4), tx + px(8), y + h / 2 + px(4), fill=COL[BADGE.get(kind, "idle")],
                           outline="", tags="ui")
            tx += dot
        cv.create_text(tx, y + h / 2, text=text, anchor="w", fill=COL["chip_ink"], font=self.f["chip"], tags="ui")
        return w

    def _card(self, x1, y1, x2, y2, title, badge=None):
        cv, px = self.cv, self.px
        mid = scene_color((y1 + y2) / 2, self._size[1])
        fill = blend(mid, COL["tint"], 0.55)
        rounded(cv, x1, y1, x2, y2, px(18), fill=fill, outline=blend(fill, "#ffffff", 0.22), width=max(1, px(1.5)),
                tags="ui")
        cv.create_text(x1 + px(20), y1 + px(22), text=title, anchor="w", fill=COL["ink"], font=self.f["card_h"],
                       tags="ui")
        if badge is not None:
            kind, text = badge
            bw = self.f["chip"].measure(text) + px(22)
            bx = x2 - px(18) - bw
            rounded(cv, bx, y1 + px(10), bx + bw, y1 + px(34), px(12), outline="", tags="ui",
                    fill=blend(fill, COL[BADGE.get(kind, "idle")], 0.25))
            cv.create_text(bx + bw / 2, y1 + px(22), text=text, fill=COL[BADGE.get(kind, "idle")],
                           font=self.f["chip"], tags="ui")
        return fill

    def _text(self, x, y, text, font="small", fill="ink2", width=None, anchor="nw") -> int:
        """Texte (renvoye a la ligne si `width`) ; rend la hauteur occupee."""
        item = self.cv.create_text(x, y, text=text, anchor=anchor, fill=COL.get(fill, fill), font=self.f[font],
                                   width=width or 0, tags="ui")
        box = self.cv.bbox(item)
        return (box[3] - box[1]) if box else 0

    def _link(self, tag, x, y, text, command, anchor="nw"):
        item = self.cv.create_text(x, y, text=text, anchor=anchor, fill=COL["accent"], font=self.f["small_b"],
                                   tags=("ui", tag))
        self._bind(tag, command)
        box = self.cv.bbox(item)
        return (box[2] - box[0]) if box else 0

    # ------------------------------------------------------------------ interface (a chaque rafraichissement)
    def _draw_ui(self):
        if self.model is None or self._size[0] < 10:
            return
        cv, px, m, c = self.cv, self.px, self.model, self.controller
        w, h = self._size
        cv.delete("ui")
        left = px(56)
        # onglets
        x = left
        for tag, label, command, active in (("nav.convert", "Convert", None, True),
                                            ("nav.tips", "Tips", self.show_tips, False),
                                            ("nav.reports", "Reports", self.on_reports, False),
                                            ("nav.community", "Report compatibility", self.show_report, False),
                                            ("nav.help", "Help", self.show_help, False)):
            cv.create_text(x, px(34), text=label, anchor="w", font=self.f["nav"], tags=("ui", tag),
                           fill="#ffffff" if active else COL["nav"])
            tw = self.f["nav"].measure(label)
            if active:
                rounded(cv, x, px(48), x + tw, px(52), px(2), fill=COL["accent"], outline="", tags="ui")
            self._bind(tag, command)
            x += tw + px(34)
        cv.create_text(w - px(24), px(34), text=f"v{APP_VERSION}", anchor="e", font=self.f["tiny"], fill=COL["ink3"],
                       tags="ui")
        # titre d'etat sous le logo
        cv.create_text(left, px(194), text=m.title, anchor="w", font=self.f["h2"], fill=COL["ink"], tags="ui")
        cv.create_text(left, px(222), text=m.subtitle, anchor="w", font=self.f["body"], fill=COL["ink2"], tags="ui")
        # grands boutons
        y = px(248)
        if m.screen in ("home", "refused"):
            primary = ("Choose ROM", "choose", True, "open")
            secondary = None
        else:
            primary, secondary = m.primary, m.secondary
        icons = {"play": "▶", "folder": "📂", "open": "＋"}
        self._button("b.primary", left, y, px(270), px(64), primary[0].upper(), "yellow",
                     self._action(primary[1]), primary[2], icon=icons.get(primary[3]))
        if secondary is not None:
            icon = "■" if secondary[1] == "cancel" else "↺"
            self._button("b.secondary", left + px(286), y, px(230), px(64), secondary[0], "orange",
                         self._action(secondary[1]), secondary[2], font="btn2", icon=icon)
        # listes : sortie, dossier, nom
        y = px(328)
        i = c.inspection
        editable = m.output_editable and i is not None and i.supported
        choice = c.choice.name if c.choice is not None else "—"
        self._pill("p.output", left, y, px(300), px(46), f"Output: {choice}", self.on_pick_output,
                   editable and len(i.outputs) > 1 if i is not None else False)
        folder = m.folder or "Same folder as the ROM"
        self._pill("p.folder", left + px(312), y, px(300), px(46), "📁 " + folder, self.on_choose_dir, editable,
                   middle=True)
        self._pill("p.name", left + px(624), y, px(340), px(46), m.filename or "File name: —", self.on_rename,
                   editable, arrow="✎", middle=True)
        # pastilles
        y, x = px(390), left
        chips = [(m.compat_badge[1], m.compat_badge[0])]
        if i is not None:
            chips += [(f"{i.game_code} · {REGIONS_EN.get(i.region, i.region)}", None), (size_text(i.size), None),
                      (f"SHA-256 {i.sha256[:10]}…", None)]
        if m.support is not None:
            chips.append((m.support[1], m.support[0]))
        if not self.drop.enabled:
            chips.append(("Ctrl+O to choose a ROM", None))
        else:
            chips.append(("Drop a .nds anywhere", None))
        for text, kind in chips:
            if x + self.f["chip"].measure(text) + px(60) > w - px(24):
                break
            x += self._chip(x, y, text, kind) + px(10)
        # confirmation experimentale et probleme
        y = px(438)
        if m.needs_confirm and m.screen == "ready":
            box = px(22)
            rounded(cv, left, y, left + box, y + box, px(5), outline=COL["accent"], width=max(1, px(2)),
                    fill=COL["accent"] if m.confirmed else blend(scene_color(y, h), COL["tint"], 0.5),
                    tags=("ui", "confirm"))
            if m.confirmed:
                cv.create_line(left + px(5), y + px(11), left + px(9.5), y + px(16), left + px(17), y + px(6),
                               fill=COL["yellow_ink"], width=max(1, px(2.6)), capstyle="round", tags=("ui", "confirm"))
            cv.create_text(left + box + px(10), y + box / 2, anchor="w", fill=COL["ink"], font=self.f["body_b"],
                           text="Experimental output: I keep a copy of my saves", tags=("ui", "confirm"))
            self._bind("confirm", self.on_confirm)
            y += px(30)
        if m.problem:
            self._text(left, y, m.problem, "small_b", "err", width=w - 2 * left)
        self._draw_cards(max(px(482), y + px(34)), h - px(24))

    def _draw_cards(self, top, bottom):
        px, w = self.px, self._size[0]
        bottom = max(bottom, top + px(190))
        gap, margin = px(18), px(40)
        avail = w - 2 * margin - 2 * gap
        widths = (avail * 0.31, avail * 0.38, avail * 0.31)
        x = margin
        boxes = []
        for cw in widths:
            boxes.append((x, top, x + cw, bottom))
            x += cw + gap
        self._card_rom(*boxes[0])
        self._card_checks(*boxes[1])
        self._card_result(*boxes[2])

    def _card_rom(self, x1, y1, x2, y2):
        px, m = self.px, self.model
        self._card(x1, y1, x2, y2, "Your ROM")
        inner = x2 - x1 - px(40)
        y = y1 + px(46)
        name, sub, kind = m.game
        self._text(x1 + px(20), y, fit_label(self.f["body_b"], name, inner), "body_b", "ink")
        y += px(22)
        y += self._text(x1 + px(20), y, sub, "tiny", "ink3", width=inner) + px(8)
        for key, value in m.rom_rows:
            if y + px(18) > y2 - px(14):
                return
            self._text(x1 + px(20), y, key, "tiny", "ink3")
            self._text(x2 - px(20), y, fit_label(self.f["tiny"], value, inner - px(90)), "tiny", "ink", anchor="ne")
            y += px(19)
        y += px(6)
        for kind, text in m.features:
            if y + px(18) > y2 - px(30):
                break
            color = {"ok": "ok", "warn": "run", "err": "err"}.get(kind, "idle")
            self.cv.create_oval(x1 + px(20), y + px(4), x1 + px(28), y + px(12), fill=COL[color], outline="",
                                tags="ui")
            y += self._text(x1 + px(36), y, text, "tiny", "ink2", width=inner - px(16)) + px(5)
        if m.notes_available:
            self._link("l.notes", x2 - px(20), y2 - px(14), "Full test notes", self.show_notes, anchor="se")

    def _card_checks(self, x1, y1, x2, y2):
        cv, px, m = self.cv, self.px, self.model
        fill = self._card(x1, y1, x2, y2, f"Checks · {m.done} / 16", m.check_badge)
        bx1, bx2, by = x1 + px(20), x2 - px(20), y1 + px(46)
        rounded(cv, bx1, by, bx2, by + px(8), px(4), fill=blend(fill, "#000000", 0.35), outline="", tags="ui")
        if m.arrow_progress > 0:
            done_x = bx1 + max(px(8), (bx2 - bx1) * m.arrow_progress)
            color = COL["err"] if m.check_badge[0] == "err" else COL["accent"]
            rounded(cv, bx1, by, done_x, by + px(8), px(4), fill=color, outline="", tags="ui")
        top = by + px(20)
        line_h = self._text(x1 + px(20), top, m.check_line, "tiny", "ink2", width=x2 - x1 - px(40))
        top += line_h + px(10)
        rows = (y2 - px(12) - top) // 8
        row_h = max(px(14), min(px(22), rows))
        col_w = (x2 - x1 - px(40)) / 2
        for k in m.checks:
            col, row = divmod(k.index, 8)
            cx, cy = x1 + px(20) + col * col_w, top + row * row_h
            if cy + row_h > y2 - px(6):
                continue
            self._check_mark(cx, cy + row_h / 2, k.state, fill)
            cv.create_text(cx + px(20), cy + row_h / 2, anchor="w", font=self.f["check"], tags="ui",
                           text=fit_label(self.f["check"], k.label, col_w - px(26)),
                           fill=COL["ink"] if k.state in ("ok", "en_cours") else COL["ink3"])

    def _check_mark(self, x, y, state, bg):
        cv, px = self.cv, self.px
        r = px(7)
        if state == "ok":
            cv.create_oval(x, y - r, x + 2 * r, y + r, fill=COL["ok"], outline="", tags="ui")
            cv.create_line(x + px(3.5), y, x + px(6), y + px(3), x + px(10.5), y - px(3), fill="#123a2a",
                           width=max(1, px(2)), capstyle="round", tags="ui")
        elif state == "echec":
            cv.create_oval(x, y - r, x + 2 * r, y + r, fill=COL["err"], outline="", tags="ui")
            for a, b in ((-1, 1), (1, -1)):
                cv.create_line(x + r - px(3) * a, y - px(3), x + r + px(3) * a, y + px(3), fill="#3a1010",
                               width=max(1, px(2)), tags="ui")
        elif state == "en_cours":
            cv.create_oval(x, y - r, x + 2 * r, y + r, outline=COL["run"], width=max(1, px(2.5)), fill=bg, tags="ui")
            cv.create_oval(x + r - px(2.5), y - px(2.5), x + r + px(2.5), y + px(2.5), fill=COL["run"], outline="",
                           tags="ui")
        else:
            cv.create_oval(x, y - r, x + 2 * r, y + r, outline=blend(bg, "#ffffff", 0.3), width=max(1, px(1.5)),
                           fill=bg, tags="ui")

    def _card_result(self, x1, y1, x2, y2):
        px, m, c = self.px, self.model, self.controller
        r = c.result
        title = {"done": "Your new ROM", "failed": "What happened", "refused": "Why it was refused"}.get(m.screen,
                                                                                                        "Output")
        self._card(x1, y1, x2, y2, title)
        inner = x2 - x1 - px(40)
        x, y = x1 + px(20), y1 + px(46)
        links = []
        if m.screen == "done" and r is not None:
            self._text(x, y, fit_label(self.f["body_b"], m.filename or "", inner), "body_b", "ink")
            y += px(22)
            y += self._text(x, y, abreger_milieu(m.folder or "", 46), "tiny", "ink3") + px(4)
            if r.output_sha256:
                y += self._text(x, y, f"SHA-256 {r.output_sha256[:24]}…", "tiny", "ink2") + px(8)
            for tip in TIPS:
                if y + px(30) > y2 - px(40):
                    break
                y += self._text(x, y, "• " + tip, "tiny", "ink2", width=inner) + px(3)
            links = [("l.open", "Open folder", self.on_open_folder), ("l.report", "View report", self.on_report)]
        elif m.screen == "failed":
            y += self._text(x, y, m.check_line, "small", "ink", width=inner) + px(8)
            code = r.code if r is not None else "UNEXPECTED_ERROR"
            y += self._text(x, y, f"Error code: {code}", "tiny", "ink3") + px(6)
            self._text(x, y, m.safe_note, "tiny", "ink2", width=inner)
            links = [("l.community", "Report compatibility", self.show_report)]
            if m.report_available:
                links.insert(0, ("l.report", "View report", self.on_report))
        elif m.screen == "refused":
            reason = m.features[0][1] if m.features else m.check_line
            y += self._text(x, y, reason, "small", "ink", width=inner) + px(8)
            self._text(x, y, m.safe_note, "tiny", "ink2", width=inner)
            links = [("l.community", "Report compatibility", self.show_report)]
        else:
            y += self._text(x, y, m.safe_note, "small", "ink", width=inner) + px(10)
            if m.screen == "converting":
                self._text(x, y, "Keep the app open. Esc cancels at the next check.", "tiny", "ink2", width=inner)
            else:
                self._text(x, y, "1. Choose or drop your own .nds dump\n2. Pick an output and a folder\n"
                                 "3. Convert: 16 checks, then a new file", "tiny", "ink2", width=inner)
        lx = x
        for tag, text, command in links:
            lx += self._link(tag, lx, y2 - px(16), text, command, anchor="sw") + px(18)

    # ------------------------------------------------------------------ actions
    def _action(self, name):
        return {"start": self.on_start, "open_folder": self.on_open_folder, "again": self.on_again,
                "fallback_swap": self.on_fallback_swap, "cancel": self.on_cancel, "choose": self.on_choose_rom,
                "new": self.on_choose_rom}.get(name, lambda: None)

    def on_choose_rom(self):
        if self.controller.state == "EN_COURS":
            return
        path = self.filedialog.askopenfilename(title="Choose a Nintendo DS ROM",
                                               filetypes=[("Nintendo DS ROM", "*.nds"), ("All files", "*.*")])
        if path:
            self._choose(path)

    def on_drop(self, paths):
        if self.controller.state == "EN_COURS" or not paths:
            return
        if len(paths) > 1:
            self.controller.log("One file at a time: the first dropped file is used.")
        self._choose(paths[0])

    def _choose(self, path):
        c = self.controller
        c.choose_rom(path)
        if c.inspection is not None and c.inspection.supported and c.directory is None:
            c.set_directory(c.inspection.path.parent)          # par defaut : le dossier de la ROM (modifiable)

    def on_pick_output(self):
        c = self.controller
        if c.state == "EN_COURS" or c.inspection is None or not c.inspection.supported:
            return
        menu = self.tk.Menu(self.root, tearoff=0, bg=COL["pill"], fg=COL["ink"], activebackground=COL["yellow"],
                            activeforeground=COL["yellow_ink"], font=self.f["small_b"], bd=0)
        for o in c.inspection.outputs:
            tags = [o.status.lower().replace("_", " ")] + (["default"] if o.default else [])
            menu.add_command(label=f"{'● ' if c.choice is not None and o.name == c.choice.name else '   '}"
                                   f"{o.name}  ·  {', '.join(tags)}",
                             command=lambda n=o.name: c.select_output(n))
        coords = self.cv.coords("p.output.bg")
        x = self.cv.winfo_rootx() + int(coords[0] if coords else 0)
        y = self.cv.winfo_rooty() + self.px(378)
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def on_choose_dir(self):
        if self.controller.state == "EN_COURS":
            return
        path = self.filedialog.askdirectory(title="Choose the destination folder", mustexist=True)
        if path:
            self.controller.set_directory(path)

    def on_rename(self):
        if self.controller.state == "EN_COURS" or self.simpledialog is None:
            return
        name = self.simpledialog.askstring("Rename", "File name (must end with .nds):",
                                           initialvalue=self.controller.filename or "", parent=self.root)
        if name:
            self.controller.set_filename(name.strip())

    def on_confirm(self):
        self.controller.set_confirmed(not self.controller.confirmed)

    def on_start(self):
        if self.controller.can_start:
            self.controller.start()
        else:
            self.refresh()

    def on_fallback_swap(self):
        self.controller.fallback_swap()
        self.refresh()

    def on_cancel(self):
        self.controller.request_cancel()

    def on_again(self):
        if self.controller.inspection is not None:
            self._choose(self.controller.inspection.path)
        else:
            self.on_choose_rom()

    def _start_file(self, target):
        if target is None:
            return
        if not can_open_paths():               # macOS, Linux : le chemin est copie, a coller dans le Finder
            self.root.clipboard_clear()
            self.root.clipboard_append(str(target))
            self.controller.log("Path copied.")
            return
        try:
            open_path(target)
        except OSError as exc:
            self.controller.log(f"Could not open ({type(exc).__name__}).")

    def on_open_folder(self):
        r = self.controller.result
        self._start_file(r.output_path.parent if r is not None and r.ok and r.output_path is not None else None)

    def on_report(self):
        self._start_file(getattr(self.controller.result, "report_path", None))

    def on_reports(self):
        root = self.controller.reports_root
        if root is not None:
            try:
                root.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        self._start_file(root)

    def _on_escape(self, _e=None):
        for attr in ("report_window", "notes_window", "tips_window", "help_window"):
            if getattr(self, attr) is not None:
                return self._close(attr)
        if self.controller.can_cancel:
            self.on_cancel()

    def _tick(self):
        try:
            self.controller.poll()
        except Exception as exc:          # une mise a jour ratee ne doit jamais figer la fenetre
            self.controller.log(f"Display error ({type(exc).__name__}): the application continues.")
        finally:
            try:
                self._after = self.root.after(POLL_MS, self._tick)
            except Exception:
                self._after = None

    def close(self):
        for job in (self._after, self._redraw_job):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        self._after = self._redraw_job = None
        try:
            self.drop.disable()
        except Exception:
            pass
        self.root.destroy()

    # ------------------------------------------------------------------ fenetres secondaires
    def _close(self, attr):
        win = getattr(self, attr)
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        setattr(self, attr, None)

    def _window(self, attr, title):
        tk, px = self.tk, self.px
        bg = blend(SKY[1][1], COL["tint"], 0.5)
        win = tk.Toplevel(self.root, bg=bg)
        win.title(title)
        win.transient(self.root)
        work_w, work_h = _work_area(self.root)
        win.geometry(f"{min(px(620), work_w - px(20))}x{min(px(560), work_h - px(70))}")
        win.protocol("WM_DELETE_WINDOW", lambda: self._close(attr))
        setattr(self, attr, win)
        return win, bg

    def _text_window(self, attr, title, sections):
        if getattr(self, attr) is not None:
            getattr(self, attr).lift()
            return
        win, bg = self._window(attr, title)
        px = self.px
        txt = self.tk.Text(win, wrap="word", font=self.f["small"], fg=COL["ink"], bg=bg, bd=0, padx=px(22),
                           pady=px(16), highlightthickness=0)
        txt.tag_configure("h", font=self.f["card_h"], foreground=COL["accent"], spacing1=px(10), spacing3=px(4))
        for head, lines in sections:
            txt.insert("end", head + "\n", "h")
            for line in lines:
                txt.insert("end", f"• {line}\n")
        txt.configure(state="disabled")
        txt.pack(fill="both", expand=True)

    def show_tips(self):
        self._text_window("tips_window", "Tips", (
            ("After converting", list(TIPS)),
            ("Emulators and handhelds", ["The output is an ordinary .nds file: melonDS, DraStic, RetroArch or any "
                                         "handheld can run it.",
                                         "Tested on melonDS 1.1 and DeSmuME 0.9.13 on PC."]),
            ("Good dumps", ["Use a clean dump of your own cartridge.",
                            "A ROM that was already patched (for example an _apfix file) may only get the basic "
                            "L+R swap."])))

    def show_notes(self):
        ch = self.controller.choice
        if ch is None:
            return
        self._text_window("notes_window", "Full test notes", (
            ("About these notes", ["They come from the engine catalogue, in French, exactly as written by the tests."]),
            ("Shown to work (démontré)", list(ch.demonstrated) or ["—"]),
            ("Limitations (limites)", list(ch.limitations) or ["—"])))

    def show_report(self):
        """Signalement prepare a partir de faits publics seulement ; l'utilisateur le copie et ouvre le formulaire."""
        from .. import community
        if self.report_window is not None:
            self.report_window.lift()
            return
        entry = community.draft_report(getattr(self.controller, "inspection", None), self.controller.result,
                                       APP_VERSION)
        try:
            text = community.issue_text(entry)
        except community.ReportError:
            text = "The report could not be prepared without private data; please fill in the form by hand."
        tk, px = self.tk, self.px
        win, bg = self._window("report_window", "Report compatibility")
        intro = ("Optional and voluntary. Nothing is sent by 1Screen Convert: copy the text below, open the public "
                 "report form in your own browser (address below) and paste it. No ROM, save, file path or personal "
                 "data is included.")
        tk.Label(win, text=intro, font=self.f["small"], fg=COL["ink2"], bg=bg, justify="left",
                 wraplength=px(580)).pack(fill="x", padx=px(20), pady=(px(16), px(8)))
        row = tk.Frame(win, bg=bg)
        row.pack(side="bottom", fill="x", padx=px(20), pady=px(14))
        # l'application n'ouvre ni navigateur ni reseau : l'adresse est copiee
        tk.Label(win, text=community.ISSUE_FORM_URL, font=self.f["small"], fg=COL["accent"], bg=bg,
                 anchor="w").pack(side="bottom", fill="x", padx=px(20))
        txt = tk.Text(win, wrap="word", font=self.f["small"], fg=COL["ink"], bg=blend(bg, "#000000", 0.25), bd=0,
                      height=8, padx=px(16), pady=px(8), highlightthickness=0)
        txt.insert("end", text)
        txt.configure(state="disabled")
        txt.pack(fill="both", expand=True, padx=px(20))
        copied = tk.Label(row, text="", font=self.f["small"], fg=COL["ink3"], bg=bg)

        def copy(value, note):
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            copied.configure(text=note)
        flat = dict(font=self.f["small_b"], relief="flat", bd=0, bg=COL["yellow"], fg=COL["yellow_ink"],
                    activebackground=COL["yellow_hi"], activeforeground=COL["yellow_ink"], highlightthickness=0,
                    padx=px(14), pady=px(6), cursor="hand2")
        tk.Button(row, text="Copy text", command=lambda: copy(text, "Text copied."), **flat).pack(side="left")
        tk.Button(row, text="Copy form link", command=lambda: copy(community.ISSUE_FORM_URL, "Link copied."),
                  **flat).pack(side="left", padx=px(10))
        tk.Button(row, text="Close", command=lambda: self._close("report_window"),
                  **{**flat, "bg": COL["orange"], "fg": COL["ink"], "activebackground": COL["orange_hi"]}).pack(
            side="right")
        copied.pack(side="left", padx=px(10))

    def show_help(self):
        from . import version_line
        title_font = ("Title lettering: Pokémon Solid (your own font file)." if self.logo_is_pokemon else
                      "Title lettering: put a 'Pokemon Solid' .ttf in donnees-locales/polices/ to use it; "
                      "Arial Black is used meanwhile.")
        self._text_window("help_window", f"Help · {APP_TITLE}", (
            (APP_TITLE, [f"Version {APP_VERSION} · launcher-style window (fork). GPL-3.0-or-later.", version_line()]),
            ("How it works", ["Choose or drop the .nds dump of your own cartridge.",
                              "Pick an output, a destination folder and a file name ending in .nds.",
                              "The engine runs 16 checks; nothing is written until the last one.",
                              "A new file is created; the original ROM is never modified and no file is overwritten.",
                              "Keyboard: Ctrl+O choose a ROM · Ctrl+Enter convert · Esc cancel · F1 help."]),
            ("Appearance", [title_font]),
            ("Licence and credits", ["GPL-3.0-or-later (1Screen Convert, Rob.nvr).",
                                     "1ScreenHGSS (MIT licence): base of the single-screen conversion.",
                                     "ndspy 4.2.0 (GPL-3.0-or-later): reading and writing DS ROMs."]),
            ("Notice", ["Unofficial personal project, not affiliated with Nintendo, Game Freak, Creatures or "
                        "The Pokémon Company.", "No ROM is provided."])))

    # ------------------------------------------------------------------ rafraichissement
    def refresh(self):
        self.model = build(self.controller)
        self._draw_ui()


def main(controller: Controller | None = None) -> int:   # pragma: no cover - ouvre une vraie fenetre
    import tkinter
    from tkinter import filedialog, simpledialog
    from .gui2 import _dark_title_bar, _dpi_aware
    from .paths import data_dir, reports_dir
    from .prefs import Preferences
    _dpi_aware()
    fonts = load_private_fonts(data_dir() / FONT_FOLDER)
    controller = controller or Controller(prefs=Preferences(data_dir()), reports_root=reports_dir())
    root = tkinter.Tk()
    view = LauncherView(root, tkinter, filedialog, controller, simpledialog=simpledialog, fonts_loaded=fonts)
    _dark_title_bar(root)
    root.protocol("WM_DELETE_WINDOW", view.close)
    root.mainloop()
    return 0
