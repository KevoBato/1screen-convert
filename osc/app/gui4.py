# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Interface « Lanceur » (fork) : 1Screen Convert dans le style d'un lanceur de jeux, theme Team Rocket (noir, rouge,
blanc) devant un volcan en eruption.

Meme logique que les autres fenetres : le `Controller` existant (verifications, fil de travail, annulation) et le
service partage ; cette vue n'ajoute aucune regle de conversion et n'en desactive aucune. Elle affiche
`romconvert_model.build()` (textes anglais, 16 controles reels) et, en plus de gui3, laisse choisir la sortie parmi
celles que le catalogue propose (`Controller.select_output`).

Tout est dessine sur un seul Canvas : la scene (ciel, volcan, lave, mer) n'est redessinee qu'au redimensionnement,
l'interface (onglets, boutons, listes, pastilles, cartes) a chaque rafraichissement. Tk n'a pas de transparence : les
cartes « translucides » melangent leur couleur a celle de la scene a leur hauteur.

Titre : lettrage d'affiche, en Impact penche (livree avec Windows : meme rendu pour tous, aucune police embarquee) :
un « 1 » geant, « Convert » a sa suite et « SCREEN » espace au-dessus ; remplissage rouge, bande blanche, contour
noir et ombre portee noire vers le bas a gauche.

Clavier : Ctrl+O choisir une ROM · Ctrl+Entree convertir · Echap annuler (ou fermer une fenetre) · F1 aide.
Glisser-deposer d'un fichier .nds (Windows).
"""

from __future__ import annotations

import math

from . import APP_VERSION
from .controller import Controller
from .dnd_windows import DropTarget
from .gui3 import _work_area, blend, can_open_paths, open_path, rounded
from .presenter import abreger_milieu
from .romconvert_model import APP_TITLE, build, size_text

POLL_MS = 100
MIN_W, MIN_H = 1040, 730          # surface logique minimale (px a 100 %)
START_W, START_H = 1260, 830
LOGO_FAMILIES = ("Impact", "Arial Black", "Segoe UI Black", "Arial")      # livrees avec Windows
LOGO_BIG, LOGO_REST, LOGO_SMALL = "1", "Convert", "SCREEN"
DY = 30                            # decalage vertical de l'interface sous le titre (px logiques)

# Theme « Team Rocket » : noir, rouge cramoisi, blanc.
COL = {
    "ink": "#f5f1f2", "ink2": "#dccdd0", "ink3": "#ab979c", "nav": "#e8dfe1", "chip_ink": "#f0e4e6",
    "red": "#d6202f", "red_hi": "#ec3442", "red_ink": "#ffffff",
    "dark": "#1e1d23", "dark_hi": "#2d2b33", "pill": "#23222a", "pill_hi": "#33313b",
    "off": "#4a3f43", "off_ink": "#9d8c90", "tint": "#0b0a0d", "accent": "#ff4a55",
    "ok": "#7fe0b0", "run": "#ffb347", "err": "#ff6b6b", "idle": "#a8959a",
    "logo_fill": "#e3263a", "logo_band": "#a9abb3", "logo_line": "#050505",
}
# Degrades de la scene (position relative, couleur) : ciel de nuit rougi par l'eruption, mer sombre en dessous.
SKY = ((0.0, "#07060a"), (0.45, "#1b0e17"), (0.8, "#55181c"), (1.0, "#b8391c"))
WATER = ((0.0, "#7a2418"), (0.3, "#3a1414"), (1.0, "#0a0809"))
HORIZON = 0.64
BADGE = {"ok": "ok", "warn": "run", "run": "run", "err": "err", "idle": "idle"}
REGIONS_EN = {"Allemagne": "Germany", "Etats-Unis": "USA", "Italie": "Italy", "Japon": "Japan", "Coree": "Korea",
              "Espagne": "Spain", "inconnue": "unknown region"}
# Noms lisibles des sorties (docs/fr/ENGINE.md, README.md) ; le nom technique reste visible dans le menu.
OUTPUT_LABELS = {
    "1screenhgss-generic": "One screen (1ScreenHGSS)",
    "lr-swap": "L+R screen swap",
    "crossover-x7": "One screen + GBA-style menus",
    "crossover-x9": "One screen + battle bar",
    "barre-attaques": "One screen + battle bar",
    "crossover-x8": "One screen + auto Pokégear swap",
    "curseur-combat": "One screen + battle menu fix",
    "1screenhgss-historique": "One screen, original 1ScreenHGSS look",
    "1screenhgss-ss-historique": "One screen, original 1ScreenHGSS look",
    **{f"crossover-x{n}": f"Design draft {n} (work in progress)" for n in range(1, 7)},
}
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


def ring(radius: float) -> list[tuple[float, float]]:
    """Decalages pour un contour epais : 16 directions, a plusieurs rayons pour ne laisser aucun trou."""
    steps = [radius * k / 3 for k in (1, 2, 3)] if radius > 3 else [radius]
    return [(r * math.cos(a), r * math.sin(a)) for r in steps for a in (i * math.pi / 8 for i in range(16))]


def logo_layout(measure, x0: float, base: float, big: int, rest: int, small: int, kern: float) -> list[tuple]:
    """Place les lettres du titre : (x, y, lettre, taille). `measure(lettre, taille)` rend une largeur en px.

    « 1 » geant ; « Convert » a sa suite sur la meme ligne de base ; « SCREEN » espace au-dessus des minuscules de
    « Convert », de la premiere a la derniere (comme « TEAM » au-dessus de « ocket »)."""
    out = [(x0, base, LOGO_BIG, big)]
    x = x0 + measure(LOGO_BIG, big) + kern * 3        # le « 1 » est etroit : un peu d'air avant « Convert »
    lower = None
    for ch in LOGO_REST:
        if lower is None and ch.islower():
            lower = x                                # debut des minuscules : la petite ligne commence la
        out.append((x, base, ch, rest))
        x += measure(ch, rest) - kern
    widths = [measure(ch, small) for ch in LOGO_SMALL]
    sx = (lower if lower is not None else out[1][0]) + kern * 2
    gap = max(0.0, (x - sx - sum(widths)) / (len(LOGO_SMALL) - 1))
    y = base - rest * 0.98                          # au-dessus des minuscules : son contour ne les couvre pas
    for ch, width in zip(LOGO_SMALL, widths):
        out.append((sx, y, ch, small))
        sx += width + gap
    return out


def output_label(name: str) -> str:
    """Nom lisible d'une sortie ; un nom inconnu reste tel quel (rien n'est invente)."""
    return OUTPUT_LABELS.get(name, name)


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
    def __init__(self, root, tk, filedialog, controller: Controller | None = None, simpledialog=None):
        import tkinter.font as tkfont
        self.root, self.tk, self.filedialog, self.simpledialog, self.tkfont = root, tk, filedialog, simpledialog, tkfont
        self.controller = controller or Controller()
        self.controller.view = self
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
        self.logo_family = self._family(LOGO_FAMILIES)

        def f(family, size, weight="normal"):
            return F(self.root, family=family, size=-self.px(size), weight=weight)
        self.f = {"nav": f(semi, 15, "bold"), "h2": f(semi, 22, "bold"), "body": f(text, 15), "body_b": f(semi, 15, "bold"),
                  "small": f(text, 13), "small_b": f(semi, 13, "bold"), "btn": f(semi, 22, "bold"),
                  "btn2": f(semi, 18, "bold"), "pill": f(semi, 15, "bold"), "chip": f(semi, 13, "bold"),
                  "card_h": f(semi, 17, "bold"), "tiny": f(text, 12), "check": f(text, 12)}
        self._logo_fonts = {}

    def _logo_font(self, size):
        if size not in self._logo_fonts:
            weight = "bold" if self.logo_family == "Arial" else "normal"      # les autres sont deja epaisses
            self._logo_fonts[size] = self.tkfont.Font(self.root, family=self.logo_family, size=-size, weight=weight,
                                                      slant="italic")         # penche : style « affiche »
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
        mx, top = w * 0.80, h * 0.33                    # centre et hauteur du cratere
        cl, cr = mx - w * 0.035, mx + w * 0.035         # bords du cratere
        # panache de cendres : bouffees de plus en plus larges vers le haut et la droite, rougies par en dessous
        for i in range(11, -1, -1):
            t = i / 11
            cx, cy = mx + w * 0.10 * t ** 1.4, top - h * 0.06 - h * 0.26 * t
            r = px(34) + w * 0.06 * t
            for dx, dy, k in ((-0.55, 0.1, 0.9), (0.5, 0.15, 0.8), (0, 0, 1.0)):
                rr = r * k
                cv.create_oval(cx + dx * r - rr, cy + dy * r - rr * 0.8, cx + dx * r + rr, cy + dy * r + rr * 0.8,
                               outline="", tags="scene", fill=blend("#5a2420", "#211a1f", min(1.0, t * 1.6)))
        # lueur du cratere
        for i in range(24, 0, -1):
            r = px(12 + i * 4.5)
            cv.create_oval(mx - r, top - r * 0.7, mx + r, top + r * 0.7, outline="", tags="scene",
                           fill=blend(scene_color(top - r * 0.6, h), "#ff7a1a", (1 - i / 24) ** 2.2 * 0.8))
        # volcan : silhouette, versant gauche eclaire par la lave, versant droit dans l'ombre
        cone = (w * 0.50, horizon, w * 0.64, horizon - h * 0.10, w * 0.72, top + h * 0.09, cl, top, cr, top,
                w * 0.88, top + h * 0.09, w * 0.95, horizon - h * 0.13, w * 1.06, horizon)
        cv.create_polygon(cone, smooth=True, fill="#2b1d22", outline="", tags="scene")
        cv.create_polygon(mx + w * 0.01, top, cr, top, w * 0.88, top + h * 0.09, w * 0.95, horizon - h * 0.13,
                          w * 1.06, horizon, mx + w * 0.03, horizon, smooth=True, fill="#1a1215", outline="", tags="scene")
        cv.create_polygon(cl, top, cl - w * 0.02, top + h * 0.05, w * 0.67, horizon - h * 0.13,
                          w * 0.70, horizon - h * 0.14, cl + w * 0.005, top + h * 0.07, smooth=True,
                          fill="#4a2a2c", outline="", tags="scene")
        cv.create_oval(cl + px(2), top - px(6), cr - px(2), top + px(8), fill="#ffb03a", outline="", tags="scene")
        # coulees de lave
        for path in (((mx - w * 0.01, top), (mx - w * 0.03, top + h * 0.08), (w * 0.72, top + h * 0.17),
                      (w * 0.70, horizon - h * 0.02)),
                     ((mx + w * 0.012, top), (mx + w * 0.02, top + h * 0.10), (mx + w * 0.05, horizon - h * 0.09),
                      (mx + w * 0.07, horizon))):
            pts = [v for p in path for v in p]
            cv.create_line(pts, smooth=True, fill="#e2471a", width=max(2, px(6)), capstyle="round", tags="scene")
            cv.create_line(pts, smooth=True, fill="#ffc23d", width=max(1, px(2)), capstyle="round", tags="scene")
        # gerbes de lave : paraboles de gouttes, du jaune au rouge en s'eloignant
        for spread, height in ((-0.09, 0.20), (-0.05, 0.27), (-0.015, 0.31), (0.025, 0.29), (0.06, 0.23),
                               (0.10, 0.17)):
            for j in range(1, 15):
                t = j / 14
                x = mx + w * spread * t
                y = top - h * height * (2 * t - t * t) + h * 0.12 * t * t
                r = px(4.5 - 3 * t)
                cv.create_oval(x - r, y - r, x + r, y + r, outline="", tags="scene",
                               fill=blend("#ffe066", "#d2281a", t))
        # braises dans le ciel (positions fixes, pseudo-aleatoires)
        for k in range(40):
            x = mx + w * (((k * 37) % 41) / 41 - 0.5) * 0.5
            y = top - h * ((k * 53) % 47) / 47 * 0.30
            r = px(1.5 + (k % 3) * 0.7)
            cv.create_oval(x - r, y - r, x + r, y + r, outline="", tags="scene",
                           fill=blend("#ffcf5a", "#ff5a1f", (k % 5) / 4))
        # mer, reflets de la lave, rive sombre au premier plan
        for y in range(horizon, h, step):
            cv.create_rectangle(0, y, w, y + step, fill=scene_color(y, h), outline="", tags="scene")
        for i in range(10):
            y = horizon + px(7 + i * 10)
            half = px(80 - i * 6)
            x = mx - w * 0.02 + (i % 3 - 1) * px(10)
            cv.create_line(x - half, y, x + half, y, fill=blend(scene_color(y, h), "#ff8a2a", 0.6 - i * 0.05),
                           width=max(1, px(3)), capstyle="round", tags="scene")
        x, k = w * 0.50, 0
        while x < w + px(30):
            r = px(10 + (k * 7) % 11)
            cv.create_oval(x - r, horizon - r * 0.9, x + r, horizon + px(4), fill="#0c0a0c", outline="", tags="scene")
            x += r * 1.4
            k += 1
        cv.tag_lower("scene")

    def _draw_logo(self):
        """Titre d'affiche : ombre portee et contour noirs, bande blanche, remplissage rouge (lettre par lettre)."""
        cv, px = self.cv, self.px
        cv.delete("logo")
        glyphs = logo_layout(lambda ch, size: self._logo_font(size).measure(ch), px(66), px(190),
                             px(134), px(80), px(28), px(2))
        shadow = (-px(7), px(7))                                   # vers le bas a gauche, comme l'affiche
        layers = []
        for gx, gy, ch, size in glyphs:
            font = self._logo_font(size)
            y = gy + font.metrics("descent")                       # ancre « sw » : ligne de base commune
            k = 1.0 if size > px(40) else 0.5                      # contours plus fins pour la petite ligne
            layers.append((gx, y, ch, font, px(4) * k, px(9) * k))
        main, top = layers[:1 + len(LOGO_REST)], layers[1 + len(LOGO_REST):]     # la petite ligne passe par-dessus
        for group, (depth, color) in ((g, d) for g in (main, top) for d in (
                (2, COL["logo_line"]), (1, COL["logo_line"]), (0, COL["logo_band"]), (-1, COL["logo_fill"]))):
            for gx, y, ch, font, band, line in group:
                if depth == -1:
                    offsets = [(0, 0)]
                elif depth == 0:
                    offsets = ring(band)
                else:
                    offsets = ring(line)
                    if depth == 2:
                        if group is top:
                            continue                                # pas d'ombre portee sur « Convert »
                        offsets = [(dx + shadow[0], dy + shadow[1]) for dx, dy in offsets]
                for dx, dy in offsets:
                    cv.create_text(gx + dx, y + dy, text=ch, font=font, fill=color, anchor="sw", tags="logo")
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
        fill, hover, ink = {"red": (COL["red"], COL["red_hi"], COL["red_ink"]),
                            "dark": (COL["dark"], COL["dark_hi"], COL["ink"]),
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
        rounded(cv, x1, y1, x2, y2, px(18), fill=fill, outline=blend(fill, COL["accent"], 0.4), width=max(1, px(1.5)),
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
        cv.create_text(left, px(194 + DY), text=m.title, anchor="w", font=self.f["h2"], fill=COL["ink"], tags="ui")
        cv.create_text(left, px(222 + DY), text=m.subtitle, anchor="w", font=self.f["body"], fill=COL["ink2"],
                       tags="ui")
        # grands boutons
        y = px(248 + DY)
        if m.screen in ("home", "refused"):
            primary = ("Choose ROM", "choose", True, "open")
            secondary = None
        else:
            primary, secondary = m.primary, m.secondary
        icons = {"play": "▶", "folder": "📂", "open": "＋"}
        self._button("b.primary", left, y, px(270), px(64), primary[0].upper(), "red",
                     self._action(primary[1]), primary[2], icon=icons.get(primary[3]))
        if secondary is not None:
            icon = "■" if secondary[1] == "cancel" else "↺"
            self._button("b.secondary", left + px(286), y, px(230), px(64), secondary[0], "dark",
                         self._action(secondary[1]), secondary[2], font="btn2", icon=icon)
        # listes : sortie, dossier, nom
        y = px(328 + DY)
        i = c.inspection
        editable = m.output_editable and i is not None and i.supported
        choice = output_label(c.choice.name) if c.choice is not None else "Output: —"
        self._pill("p.output", left, y, px(340), px(46), choice, self.on_pick_output,
                   editable and len(i.outputs) > 1 if i is not None else False)
        folder = m.folder or "Same folder as the ROM"
        self._pill("p.folder", left + px(352), y, px(280), px(46), "📁 " + folder, self.on_choose_dir, editable,
                   middle=True)
        self._pill("p.name", left + px(644), y, px(320), px(46), m.filename or "File name: —", self.on_rename,
                   editable, arrow="✎", middle=True)
        # pastilles
        y, x = px(390 + DY), left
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
        y = px(438 + DY)
        if m.needs_confirm and m.screen == "ready":
            box = px(22)
            rounded(cv, left, y, left + box, y + box, px(5), outline=COL["accent"], width=max(1, px(2)),
                    fill=COL["accent"] if m.confirmed else blend(scene_color(y, h), COL["tint"], 0.5),
                    tags=("ui", "confirm"))
            if m.confirmed:
                cv.create_line(left + px(5), y + px(11), left + px(9.5), y + px(16), left + px(17), y + px(6),
                               fill=COL["red_ink"], width=max(1, px(2.6)), capstyle="round", tags=("ui", "confirm"))
            cv.create_text(left + box + px(10), y + box / 2, anchor="w", fill=COL["ink"], font=self.f["body_b"],
                           text="Experimental output: I keep a copy of my saves", tags=("ui", "confirm"))
            self._bind("confirm", self.on_confirm)
            y += px(30)
        if m.problem:
            self._text(left, y, m.problem, "small_b", "err", width=w - 2 * left)
        self._draw_cards(max(px(482 + DY), y + px(34)), h - px(24))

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
        menu = self.tk.Menu(self.root, tearoff=0, bg=COL["pill"], fg=COL["ink"], activebackground=COL["red"],
                            activeforeground=COL["red_ink"], font=self.f["small_b"], bd=0)
        for o in c.inspection.outputs:
            tags = [o.status.lower().replace("_", " ")] + (["recommended"] if o.default else [])
            menu.add_command(label=f"{'● ' if c.choice is not None and o.name == c.choice.name else '   '}"
                                   f"{output_label(o.name)}  ·  {', '.join(tags)}  ({o.name})",
                             command=lambda n=o.name: c.select_output(n))
        coords = self.cv.coords("p.output.bg")
        x = self.cv.winfo_rootx() + int(coords[0] if coords else 0)
        y = self.cv.winfo_rooty() + self.px(378 + DY)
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
        flat = dict(font=self.f["small_b"], relief="flat", bd=0, bg=COL["red"], fg=COL["red_ink"],
                    activebackground=COL["red_hi"], activeforeground=COL["red_ink"], highlightthickness=0,
                    padx=px(14), pady=px(6), cursor="hand2")
        tk.Button(row, text="Copy text", command=lambda: copy(text, "Text copied."), **flat).pack(side="left")
        tk.Button(row, text="Copy form link", command=lambda: copy(community.ISSUE_FORM_URL, "Link copied."),
                  **flat).pack(side="left", padx=px(10))
        tk.Button(row, text="Close", command=lambda: self._close("report_window"),
                  **{**flat, "bg": COL["dark"], "fg": COL["ink"], "activebackground": COL["dark_hi"]}).pack(
            side="right")
        copied.pack(side="left", padx=px(10))

    def show_help(self):
        from . import version_line
        self._text_window("help_window", f"Help · {APP_TITLE}", (
            (APP_TITLE, [f"Version {APP_VERSION} · launcher-style window (fork). GPL-3.0-or-later.", version_line()]),
            ("How it works", ["Choose or drop the .nds dump of your own cartridge.",
                              "Pick an output, a destination folder and a file name ending in .nds.",
                              "The engine runs 16 checks; nothing is written until the last one.",
                              "A new file is created; the original ROM is never modified and no file is overwritten.",
                              "Keyboard: Ctrl+O choose a ROM · Ctrl+Enter convert · Esc cancel · F1 help."]),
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
    controller = controller or Controller(prefs=Preferences(data_dir()), reports_root=reports_dir())
    root = tkinter.Tk()
    view = LauncherView(root, tkinter, filedialog, controller, simpledialog=simpledialog)
    _dark_title_bar(root)
    root.protocol("WM_DELETE_WINDOW", view.close)
    root.mainloop()
    return 0
