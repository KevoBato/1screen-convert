# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Interface « 1Screen Convert » (labo ROMCONVERT) : portage tkinter de la maquette validee par l'utilisateur.

Meme logique que les autres fenetres : le `Controller` existant (verifications, fil de travail, annulation) et le
service partage ; cette vue n'ajoute aucune regle de conversion. Elle affiche `romconvert_model.build()` (textes
anglais, 16 controles reels). Une seule sortie : celle par defaut du catalogue.

Disposition : barre laterale anthracite (logo, Conversion, Reports, Help) ; titre et actions ; trois cartes
(compatibilite, avant -> apres, sortie) ; les 16 controles en 4 groupes ; barre d'etat. Les formes arrondies sont
dessinees sur des Canvas (tkinter n'a ni rayons ni ombres).

Clavier : Ctrl+O choisir une ROM · Ctrl+Entree convertir · Echap annuler (ou fermer une fenetre) · F1 aide.
Glisser-deposer d'un fichier .nds (Windows).
"""

from __future__ import annotations

import os
import sys

from . import APP_VERSION
from .controller import Controller
from .dnd_windows import DropTarget
from .presenter import abreger_milieu
from .romconvert_model import APP_TITLE, GROUPS, build

POLL_MS = 100
MIN_W, MIN_H = 1180, 700        # surface logique minimale de la maquette (px a 100 %)
MIN_H_SCROLL = 620              # hauteur logique minimale quand la zone des cartes defile (entete, controles visibles)
COL = {
    "bg": "#eef2f7", "card": "#ffffff", "line": "#e3e8ef", "sunk": "#f5f7fa", "ink1": "#1f232b", "ink2": "#4a5261",
    "ink3": "#5e6675", "side": "#1f232b", "side_hover": "#2b303a", "side_ink": "#c9ced8", "side_ink3": "#aab1bd",
    "red": "#ff2d4d", "red_btn": "#d9163a", "red_btn2": "#bf1031", "red_soft": "#ffe6ea", "red_ink": "#c0102f",
    "cyan": "#00c2ff", "cyan_ink": "#00668f", "cyan_soft": "#e0f6ff", "mint": "#34d399", "mint_ink": "#08704c",
    "mint_soft": "#ddf7ec", "mint_dark": "#0b3d2c", "gold": "#ffc94d", "gold_ink": "#845400", "gold_soft": "#fff3d1",
    "violet": "#7b61ff", "violet_soft": "#eeeaff", "disabled": "#dde2e9", "disabled_ink": "#59606c",
    "sky_top": "#e6f7ff", "screen": "#bfe9ff", "ground": "#7fd6a8", "hinge": "#c9ced8",
}
BADGE = {"ok": ("mint_ink", "mint_soft"), "warn": ("gold_ink", "gold_soft"), "err": ("red_ink", "red_soft"),
         "run": ("cyan_ink", "cyan_soft"), "idle": ("ink2", "sunk")}


def rounded(canvas, x1, y1, x2, y2, r, **kw):
    """Rectangle arrondi (polygone lisse) : tkinter n'en a pas."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
           x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


def blend(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


class RomConvertView:
    def __init__(self, root, tk, filedialog, controller: Controller | None = None, simpledialog=None):
        import tkinter.font as tkfont
        self.root, self.tk, self.filedialog, self.simpledialog, self.tkfont = root, tk, filedialog, simpledialog, tkfont
        self.controller = controller or Controller()
        self.controller.view = self
        self.drop = DropTarget()
        self._after = None
        self._keys = {}
        self.help_window = self.notes_window = self.report_window = None
        work_w, work_h = _work_area(root)
        self.dpi_scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.scale = fit_scale(self.dpi_scale, work_w, work_h)     # 1366x768 a 150 % : la maquette tient a ~100 %
        w = min(int(1440 * self.scale), work_w - int(16 * self.scale))
        h = min(int(920 * self.scale), work_h - int(40 * self.scale))
        self.compact = h / self.scale < 860
        root.title(f"{APP_TITLE} {APP_VERSION}")
        root.configure(bg=COL["bg"])
        root.geometry(f"{w}x{h}")
        root.minsize(min(w, int(1180 * self.scale)), min(h, int(700 * self.scale)))
        self._fonts()
        self.confirm_var = tk.BooleanVar(value=False)
        self._build()
        self._bind_keys()
        self.refresh()
        self._after = root.after(POLL_MS, self._tick)

    # ------------------------------------------------------------------ fondations
    def px(self, v) -> int:
        return int(round(v * self.scale))

    def _family(self, *names):
        have = {f.lower(): f for f in self.tkfont.families(self.root)}
        for n in names:
            if n.lower() in have:
                return have[n.lower()]
        return names[-1]

    def _fonts(self):
        F = self.tkfont.Font
        black = self._family("Segoe UI Black", "Avenir Next", "Helvetica Neue", "Arial")
        heavy_w = "normal" if black == "Segoe UI Black" else "bold"
        text = self._family("Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue", "Arial")
        k = 0.88 if self.compact else 1.0

        def head(size):
            return F(self.root, family=black, size=-self.px(size * k), weight=heavy_w, slant="italic")

        def body(size, weight="normal"):
            return F(self.root, family=text, size=-self.px(size), weight=weight)
        self.f = {"h1": head(34), "h2": head(17), "btn": head(15), "hero": head(56), "verdict": head(20),
                  "small_head": head(13), "pill": head(15), "unit": F(self.root, family=black, size=-self.px(20 * k),
                                                                      slant="italic"),
                  "body": body(15), "body_b": body(15, "bold"), "small": body(13), "small_b": body(13, "bold"),
                  "nav": body(15, "bold"), "mark": head(17)}

    def _label(self, parent, text="", font="body", fg="ink1", bg="card", **kw):
        kw.setdefault("anchor", "w")
        kw.setdefault("justify", "left")
        return self.tk.Label(parent, text=text, font=self.f[font], fg=COL[fg], bg=COL[bg], **kw)

    # ------------------------------------------------------------------ composants dessines
    def _card(self, parent, fit=False, pad=22, width=None):
        """Carte blanche arrondie : un Canvas qui dessine la forme et porte un Frame interieur."""
        tk, px = self.tk, self.px
        cv = tk.Canvas(parent, bg=COL["bg"], highlightthickness=0, bd=0, width=px(width or 100), height=px(100))
        body = tk.Frame(cv, bg=COL["card"])
        win = cv.create_window(px(pad), px(pad), window=body, anchor="nw")
        cv._body, cv._win, cv._fit, cv._pad = body, win, fit, px(pad)

        def redraw(_e=None):
            w, h = cv.winfo_width(), cv.winfo_height()
            if w < 4 or h < 4:
                return
            cv.delete("shape")
            rounded(cv, 1, 2, w - 1, h - 1, px(16), fill=COL["line"], outline="", tags="shape")
            rounded(cv, 1, 1, w - 1, h - 2, px(16), fill=COL["card"], outline=COL["line"], tags="shape")
            cv.tag_lower("shape")
            inner_w = max(1, w - 2 * cv._pad)
            if fit:
                cv.itemconfigure(win, width=inner_w)
            else:
                cv.itemconfigure(win, width=inner_w, height=max(1, h - 2 * cv._pad))
        cv.bind("<Configure>", redraw)
        if fit:
            def grow(_e=None):
                cv.configure(height=body.winfo_reqheight() + 2 * cv._pad)
                self._relayout_cards()                  # la zone des cartes suit (barre de defilement)
            body.bind("<Configure>", grow)
        return cv, body

    def card_need(self, cv) -> int:
        """Hauteur dont une carte a besoin pour tout montrer : corps demande + marges (pas la hauteur du Canvas)."""
        body = getattr(cv, "_body", None)
        return cv.winfo_reqheight() if body is None else body.winfo_reqheight() + 2 * cv._pad

    def _relayout_cards(self):
        if getattr(self, "_cards_layout", None) is None or getattr(self, "_relayout_pending", False):
            return
        self._relayout_pending = True

        def run():
            self._relayout_pending = False
            self._cards_layout()
        self.root.after_idle(run)

    def _badge(self, parent, bg="card"):
        cv = self.tk.Canvas(parent, bg=COL[bg], highlightthickness=0, bd=0, height=self.px(26), width=self.px(60))
        cv._state = None
        return cv

    def _set_badge(self, cv, kind, text):
        if cv._state == (kind, text):
            return
        cv._state = (kind, text)
        fg, bgc = BADGE.get(kind, BADGE["idle"])
        f = self.f["small_b"]
        w = f.measure(text) + self.px(24)
        h = self.px(26)
        cv.configure(width=w, height=h)
        cv.delete("all")
        rounded(cv, 1, 1, w - 1, h - 1, h / 2, fill=COL[bgc], outline=COL["line"] if kind == "idle" else COL[fg],
                width=max(1, self.px(1.5)))
        cv.create_text(w / 2, h / 2, text=text, font=f, fill=COL[fg])

    def _button(self, parent, command, kind="pri", bg="bg", font="btn", height=48):
        """Bouton dessine (rouge plein ou contour anthracite), clavier compris (Tab, Entree, Espace)."""
        cv = self.tk.Canvas(parent, bg=COL[bg], highlightthickness=0, bd=0, height=self.px(height), width=10,
                            takefocus=1, cursor="hand2")
        cv._kind, cv._label, cv._icon, cv._enabled, cv._hover, cv._cmd = kind, "", None, True, False, command
        cv._font, cv._h, cv._key = font, height, None

        def fire(_e=None):
            if cv._enabled:
                cv._cmd()
        cv.bind("<Button-1>", fire)
        cv.bind("<Return>", fire)
        cv.bind("<space>", fire)
        cv.bind("<Enter>", lambda e: self._hover(cv, True))
        cv.bind("<Leave>", lambda e: self._hover(cv, False))
        cv.bind("<FocusIn>", lambda e: self._draw_button(cv, force=True))
        cv.bind("<FocusOut>", lambda e: self._draw_button(cv, force=True))
        return cv

    def _hover(self, cv, value):
        cv._hover = value
        self._draw_button(cv, force=True)

    def _set_button(self, cv, label, enabled=True, icon=None, kind=None):
        cv._label, cv._enabled, cv._icon = label, enabled, icon
        if kind:
            cv._kind = kind
        cv.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
        self._draw_button(cv)

    def _draw_button(self, cv, force=False):
        focus = self.root.focus_get() is cv
        key = (cv._label, cv._enabled, cv._icon, cv._kind, cv._hover, focus)
        if key == cv._key and not force:
            return
        cv._key = key
        px, f = self.px, self.f[cv._font]
        text = cv._label.upper() if cv._font == "btn" else cv._label
        icon_w = px(22) if cv._icon else 0
        w = f.measure(text) + px(44) + icon_w
        h = px(cv._h)
        cv.configure(width=w)
        cv.delete("all")
        if not cv._enabled:
            fill, ink, outline = COL["disabled"], COL["disabled_ink"], ""
        elif cv._kind == "pri":
            fill, ink, outline = COL["red_btn2"] if cv._hover else COL["red_btn"], "#ffffff", ""
        else:
            fill, ink, outline = COL["sunk"] if cv._hover else COL["card"], COL["ink1"], COL["ink1"]
        rounded(cv, 1, 1, w - 1, h - 1, px(12), fill=fill, outline=outline, width=px(2) if outline else 0)
        if focus and cv._enabled:
            rounded(cv, px(3), px(3), w - px(3), h - px(3), px(10), fill="", outline=COL["cyan_ink"], width=px(1.5),
                    dash=(2, 2))
        x = px(22)
        if cv._icon:
            self._draw_icon(cv, cv._icon, x + px(7), h / 2, ink)
            x += icon_w
        cv.create_text(x, h / 2, text=text, font=f, fill=ink, anchor="w")

    def _draw_icon(self, cv, name, x, y, color):
        px = self.px
        if name == "play":
            cv.create_polygon(x - px(5), y - px(7), x - px(5), y + px(7), x + px(7), y, fill=color, outline="")
        elif name == "folder":
            cv.create_polygon(x - px(8), y - px(6), x - px(2), y - px(6), x, y - px(4), x + px(8), y - px(4),
                              x + px(8), y + px(6), x - px(8), y + px(6), fill="", outline=color, width=px(1.8))
        elif name == "stop":
            cv.create_rectangle(x - px(6), y - px(6), x + px(6), y + px(6), fill=color, outline="")

    # ------------------------------------------------------------------ construction
    def _build(self):
        tk, px, root = self.tk, self.px, self.root
        root.grid_columnconfigure(1, weight=1)
        root.grid_rowconfigure(0, weight=1)

        # barre laterale
        side = tk.Frame(root, bg=COL["side"], width=px(232))
        side.grid(row=0, column=0, rowspan=2, sticky="ns")
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(2, weight=1)
        self.logo_img = self._logo()
        if self.logo_img is not None:
            tk.Label(side, image=self.logo_img, bg=COL["side"], bd=0).grid(row=0, column=0, sticky="w",
                                                                         padx=(px(14), 0), pady=(px(22), px(26)))
        else:
            tk.Label(side, text=APP_TITLE, font=self.f["h1"], fg="#ffffff", bg=COL["side"]).grid(
                row=0, column=0, sticky="w", padx=px(16), pady=(px(22), px(26)))
        nav = tk.Frame(side, bg=COL["side"])
        nav.grid(row=1, column=0, sticky="ew", padx=px(16))
        nav.grid_columnconfigure(0, weight=1)
        self.nav = []
        # CLOSURE-02 : « Report compatibility » (Signaler la compatibilite) dans la barre laterale, toujours visible ;
        # signalement volontaire, rien n'est envoye par l'application
        for row, (text, command, active) in enumerate((("Conversion", lambda: None, True),
                                                       ("Reports", self.on_reports, False),
                                                       ("Help", self.show_help, False),
                                                       ("Report compatibility ↗", self.show_report, False))):
            item = self._nav_item(nav, text, command, active)
            item.grid(row=row, column=0, sticky="ew", pady=px(2))
            self.nav.append(item)
        tk.Label(side, text=f"Version {APP_VERSION}", font=self.f["small"], fg=COL["side_ink3"], bg=COL["side"],
                 anchor="w").grid(row=3, column=0, sticky="ew", padx=px(16), pady=px(16))

        # contenu
        main = tk.Frame(root, bg=COL["bg"])
        main.grid(row=0, column=1, sticky="nsew", padx=px(32), pady=(px(24 if not self.compact else 12), 0))
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        top = tk.Frame(main, bg=COL["bg"])
        top.grid(row=0, column=0, sticky="ew", pady=(0, px(18 if not self.compact else 6)))
        top.grid_columnconfigure(0, weight=1)
        self.h1 = self._label(top, font="h1", bg="bg")
        self.h1.grid(row=0, column=0, sticky="w")
        self.sub = self._label(top, font="body", fg="ink2", bg="bg")
        self.sub.grid(row=1, column=0, sticky="w")
        actions = tk.Frame(top, bg=COL["bg"])
        actions.grid(row=0, column=1, rowspan=2, sticky="e")
        self.b_second = self._button(actions, self._on_secondary, kind="sec")
        self.b_second.grid(row=0, column=0, padx=(0, px(10)))
        self.b_primary = self._button(actions, self._on_primary, kind="pri")
        self.b_primary.grid(row=0, column=1)

        grid = self._scroll_zone(main)
        grid.grid_columnconfigure(0, minsize=px(296))
        grid.grid_columnconfigure(1, weight=1)
        grid.grid_columnconfigure(2, minsize=px(296))
        grid.grid_rowconfigure(0, weight=1)
        self._build_compat(grid)
        self._build_stage(grid)
        self._build_output(grid)
        self._build_checks(main)

        bar = tk.Frame(root, bg=COL["card"], height=px(34), highlightthickness=1, highlightbackground=COL["line"])
        bar.grid(row=1, column=1, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)
        bar.grid_rowconfigure(0, weight=1)
        self.st_bold = self._label(bar, font="small_b")
        self.st_bold.grid(row=0, column=0, sticky="w", padx=(px(32), px(6)))
        self.st_rest = self._label(bar, font="small", fg="ink3")
        self.st_rest.grid(row=0, column=1, sticky="w")
        self._label(bar, text="Pre-release · not affiliated with Nintendo", font="small", fg="ink3").grid(row=0, column=2, sticky="e",
                                                                                          padx=px(32))

    def _scroll_zone(self, main):
        """Cadre des trois cartes dans une vue defilante : barre et molette seulement si le contenu depasse."""
        tk = self.tk
        zone = tk.Frame(main, bg=COL["bg"])
        zone.grid(row=1, column=0, sticky="nsew")
        zone.grid_columnconfigure(0, weight=1)
        zone.grid_rowconfigure(0, weight=1)
        view = tk.Canvas(zone, bg=COL["bg"], highlightthickness=0, bd=0)
        view.grid(row=0, column=0, sticky="nsew")
        bar = self._scrollbar(zone, view)
        edge = tk.Frame(zone, bg=blend(COL["line"], COL["ink3"], 0.45), height=max(1, self.px(2)))   # liseré : suite plus bas

        def on_scroll(first, last):
            bar._set(float(first), float(last))
            if self.cards_overflow and float(last) < 0.999:
                edge.place(in_=view, relx=0, rely=1.0, relwidth=1.0, anchor="sw")
                edge.lift()
            else:
                edge.place_forget()
        view.configure(yscrollcommand=on_scroll)
        grid = tk.Frame(view, bg=COL["bg"])
        win = view.create_window(0, 0, window=grid, anchor="nw")
        self.cards_view, self.cards_bar, self.cards_overflow, self.cards_edge = view, bar, False, edge

        def layout(_e=None):
            vw, vh = view.winfo_width(), view.winfo_height()
            if vw < 4 or vh < 4:
                return
            cards = [c for c in grid.winfo_children() if c.winfo_class() == "Canvas"]
            need = max([grid.winfo_reqheight()] + [self.card_need(c) for c in cards])
            self.cards_need = need
            over = need > vh + 1
            view.itemconfigure(win, width=vw, height=max(vh, need))
            view.configure(scrollregion=(0, 0, vw, max(vh, need)))
            if over != self.cards_overflow:
                self.cards_overflow = over
                if over:
                    bar.grid(row=0, column=1, sticky="ns", padx=(self.px(6), 0))
                else:
                    bar.grid_remove()
                    view.yview_moveto(0)
            on_scroll(*view.yview())

        def wheel(e):                                   # molette sur la zone des cartes seulement
            if self.cards_overflow and str(e.widget).startswith(str(zone)):
                view.yview_scroll(-1 if e.delta > 0 else 1, "units")

        def follow_focus(e):                            # Tab vers un element cache : la zone defile jusqu'a lui
            w = e.widget
            if not self.cards_overflow or not str(w).startswith(str(grid)):
                return
            top = w.winfo_rooty() - grid.winfo_rooty()
            bottom = top + w.winfo_height()
            total = max(1, grid.winfo_height())
            first, last = view.yview()
            if top < first * total:
                view.yview_moveto(max(0.0, (top - self.px(8)) / total))
            elif bottom > last * total:
                view.yview_moveto(min(1.0, (bottom + self.px(8) - view.winfo_height()) / total))

        view.bind("<Configure>", layout)
        grid.bind("<Configure>", layout)
        self.root.bind_all("<MouseWheel>", wheel, add="+")
        self.root.bind_all("<FocusIn>", follow_focus, add="+")
        self._follow_focus = follow_focus
        self._cards_layout = layout
        return grid

    def _scrollbar(self, parent, view):
        """Barre de defilement dessinee (10 px x echelle, pouce arrondi) : la barre native de Windows reste a ~3 px
        dans cette disposition. Clic sur la piste = une page, glisser le pouce = position."""
        tk, px = self.tk, self.px
        w = max(8, px(8))
        bar = tk.Canvas(parent, width=w, bg=COL["bg"], highlightthickness=0, bd=0, cursor="hand2")
        bar._pos = (0.0, 1.0)
        bar._drag = None

        def draw(_e=None):
            bar.delete("all")
            h = bar.winfo_height()
            first, last = bar._pos
            rounded(bar, 1, 1, w - 1, h - 1, w // 2 - 1, fill=COL["line"], outline="")
            y0, y1 = first * h, max(first * h + px(24), last * h)
            rounded(bar, 1, y0 + 1, w - 1, min(h - 1, y1 - 1), w // 2 - 1, fill=COL["ink3"], outline="")

        def set_(first, last):
            bar._pos = (first, last)
            draw()

        def press(e):
            first, last = bar._pos
            h = max(1, bar.winfo_height())
            if first * h <= e.y <= last * h:
                bar._drag = (e.y, first)
            else:
                view.yview_scroll(-1 if e.y < first * h else 1, "pages")

        def motion(e):
            if bar._drag is not None:
                y, first = bar._drag
                view.yview_moveto(first + (e.y - y) / max(1, bar.winfo_height()))

        bar.bind("<Configure>", draw)
        bar.bind("<Button-1>", press)
        bar.bind("<B1-Motion>", motion)
        bar.bind("<ButtonRelease-1>", lambda e: setattr(bar, "_drag", None))
        bar._set = set_
        return bar

    def _logo(self):
        try:
            from .logo_data import LOGO_PNG
            target = 200 * self.scale
            width = max((w for w in LOGO_PNG if w <= target + 1), default=200)
            return self.tk.PhotoImage(master=self.root, data="".join(LOGO_PNG[width]))
        except Exception:                      # sans logo, le nom reste ecrit
            return None

    def _nav_item(self, parent, text, command, active):
        px = self.px
        cv = self.tk.Canvas(parent, bg=COL["side"], highlightthickness=0, bd=0, height=px(44), takefocus=1,
                            cursor="hand2")
        cv._hover = False

        def draw(_e=None):
            w, h = cv.winfo_width(), cv.winfo_height()
            cv.delete("all")
            if active or cv._hover:
                rounded(cv, 0, 0, w, h, px(12), fill=COL["red_btn"] if active else COL["side_hover"], outline="")
            ink = "#ffffff" if active or cv._hover else COL["side_ink"]
            if self.root.focus_get() is cv:
                rounded(cv, px(2), px(2), w - px(2), h - px(2), px(10), fill="", outline="#ffffff", dash=(2, 2))
            cv.create_text(px(16), h / 2, text=text, font=self.f["nav"], fill=ink, anchor="w")

        def hover(v):
            cv._hover = v
            draw()
        cv.bind("<Configure>", draw)
        cv.bind("<Enter>", lambda e: hover(True))
        cv.bind("<Leave>", lambda e: hover(False))
        cv.bind("<FocusIn>", draw)
        cv.bind("<FocusOut>", draw)
        for ev in ("<Button-1>", "<Return>", "<space>"):
            cv.bind(ev, lambda e: command())
        return cv

    def _card_title(self, parent, text, row=0):
        tk, px = self.tk, self.px
        fr = tk.Frame(parent, bg=COL["card"])
        fr.grid(row=row, column=0, sticky="ew", pady=(0, px(14)))
        fr.grid_columnconfigure(1, weight=1)
        mark = tk.Canvas(fr, width=px(20), height=px(20), bg=COL["card"], highlightthickness=0)
        rounded(mark, 1, 1, px(19), px(19), px(5), fill=COL["red"], outline="")
        y1, y2 = px(7.5), px(12.5)
        mark.create_line(px(5), y1, px(14), y1, fill="#ffffff", width=px(1.8), arrow="last", arrowshape=(4, 5, 2))
        mark.create_line(px(15), y2, px(6), y2, fill="#ffffff", width=px(1.8), arrow="last", arrowshape=(4, 5, 2))
        mark.grid(row=0, column=0, padx=(0, px(9)))
        self._label(fr, text=text, font="h2").grid(row=0, column=1, sticky="w")
        return fr

    def _build_compat(self, grid):
        tk, px = self.tk, self.px
        cv, body = self._card(grid, fit=True, width=296, pad=16 if self.compact else 22)
        cv.grid(row=0, column=0, sticky="new")
        body.grid_columnconfigure(0, weight=1)
        head = self._card_title(body, "Compatibility")
        self.compat_badge = self._badge(head)
        self.compat_badge.grid(row=0, column=2, sticky="e")

        self.verdict = tk.Canvas(body, bg=COL["card"], highlightthickness=0, width=px(240), height=px(68 if not self.compact else 50))
        gap = 8 if self.compact else 14                     # petit ecran : interlignes resserres
        self.verdict.grid(row=1, column=0, sticky="ew", pady=(0, px(gap)))
        self.verdict.bind("<Configure>", lambda e: self._draw_verdict(force=True))
        self.verdict._key = None

        game = tk.Frame(body, bg=COL["card"])
        game.grid(row=2, column=0, sticky="ew")
        game.grid_columnconfigure(1, weight=1)
        self.cart = tk.Canvas(game, width=px(46), height=px(46), bg=COL["card"], highlightthickness=0)
        self.cart.grid(row=0, column=0, rowspan=2, padx=(0, px(12)), pady=(0, px(8 if self.compact else 12)))
        self.game_name = self._label(game, font="body_b", wraplength=px(200))
        self.game_name.grid(row=0, column=1, sticky="sw")
        self.game_sub = self._label(game, font="small", fg="ink3")
        self.game_sub.grid(row=1, column=1, sticky="nw", pady=(0, px(8 if self.compact else 12)))

        self.kv = tk.Frame(body, bg=COL["card"])
        self.kv.grid(row=3, column=0, sticky="ew")
        self.kv.grid_columnconfigure(1, weight=1)
        self.kv_rows = []

        sup = tk.Frame(body, bg=COL["card"])
        sup.grid(row=4, column=0, sticky="ew", pady=(px(gap), 0))
        sup.grid_columnconfigure(0, weight=1)
        self.sup_head = tk.Frame(sup, bg=COL["card"])
        self.sup_head.grid(row=0, column=0, sticky="ew", pady=(0, px(6)))
        self.sup_head.grid_columnconfigure(0, weight=1)
        self.sup_title = self._label(self.sup_head, text="Support", font="small_head")
        self.sup_title.grid(row=0, column=0, sticky="w")
        self.sup_badge = self._badge(self.sup_head)
        self.sup_badge.grid(row=0, column=1, sticky="e")
        self.feat = tk.Frame(sup, bg=COL["card"])
        self.feat.grid(row=1, column=0, sticky="ew")
        self.feat.grid_columnconfigure(1, weight=1)
        self.feat_rows = []
        self.notes_link = self._link(sup, "Full test notes", self.show_notes)
        self.notes_link.grid(row=2, column=0, sticky="w", pady=(px(2 if self.compact else 6), 0))

    def _link(self, parent, text, command, bg="card"):
        lab = self.tk.Label(parent, text=text, font=self.f["small_b"], fg=COL["cyan_ink"], bg=COL[bg], cursor="hand2",
                            takefocus=1, anchor="w")
        for ev in ("<Button-1>", "<Return>", "<space>"):
            lab.bind(ev, lambda e: command())
        lab.bind("<Enter>", lambda e: lab.configure(font=self._underline()))
        lab.bind("<Leave>", lambda e: lab.configure(font=self.f["small_b"]))
        lab.bind("<FocusIn>", lambda e: lab.configure(font=self._underline()))
        lab.bind("<FocusOut>", lambda e: lab.configure(font=self.f["small_b"]))
        return lab

    def _underline(self):
        if "link_u" not in self.f:
            self.f["link_u"] = self.tkfont.Font(self.root, font=self.f["small_b"])
            self.f["link_u"].configure(underline=True)
        return self.f["link_u"]

    def _build_stage(self, grid):
        tk, px = self.tk, self.px
        self.stage = tk.Canvas(grid, bg=COL["bg"], highlightthickness=0, bd=0, width=px(400), height=px(300))
        self.stage.grid(row=0, column=1, sticky="nsew", padx=px(16))
        self.stage.bind("<Configure>", lambda e: self._draw_stage(force=True))
        self.stage._key = None
        self.drop_button = self._button(self.stage, self.on_choose_rom, kind="pri", bg="card")
        self._set_button(self.drop_button, "Choose a file")

    def _build_output(self, grid):
        tk, px = self.tk, self.px
        cv, body = self._card(grid, fit=True, width=296, pad=16 if self.compact else 22)
        cv.grid(row=0, column=2, sticky="new")
        body.grid_columnconfigure(0, weight=1)
        self._card_title(body, "Output")
        rows = []
        for r, (title, icon, cmd, link) in enumerate((("Folder", "folder", self.on_choose_dir, "Change"),
                                                      ("File created", "file", self.on_rename, "Rename"))):
            fr = tk.Frame(body, bg=COL["card"])
            fr.grid(row=r + 1, column=0, sticky="ew", pady=px(4))
            fr.grid_columnconfigure(1, weight=1)
            ic = tk.Canvas(fr, width=px(42), height=px(42), bg=COL["card"], highlightthickness=0)
            self._draw_file_icon(ic, icon)
            ic.grid(row=0, column=0, rowspan=2, padx=(0, px(12)))
            t = self._label(fr, text=title, font="small", fg="ink3")
            t.grid(row=0, column=1, sticky="w")
            lk = self._link(fr, link, cmd)
            lk.grid(row=0, column=2, sticky="e")
            done = self._label(fr, text="✓ Created", font="small_b", fg="mint_ink")
            val = self._label(fr, font="body_b")
            val._font_key = "body_b"
            self._tooltip(val)
            fr.bind("<Configure>", self._fit_names, add="+")
            val.grid(row=1, column=1, columnspan=2, sticky="w")
            rows.append((lk, done, val))
            if r == 0:
                tk.Frame(body, bg=COL["line"], height=1).grid(row=2, column=0, sticky="ew", pady=px(4))
        (self.folder_link, self.folder_done, self.folder_val) = rows[0]
        (self.name_link, self.name_done, self.name_val) = rows[1]
        # deplacer la ligne « fichier » sous le separateur
        self.name_val.master.grid_configure(row=3)
        self.confirm = self._checkbox(body, "Experimental output: I keep a copy of my saves")
        self.problem = self._label(body, font="small_b", fg="red_ink", wraplength=px(240))
        self.problem_shown = False
        self.safe = tk.Frame(body, bg=COL["cyan_soft"])
        self.safe.grid(row=6, column=0, sticky="ew", pady=(px(12), 0))
        self.safe.grid_columnconfigure(0, weight=1)
        self.safe_text = tk.Label(self.safe, font=self.f["small"], fg=COL["ink2"], bg=COL["cyan_soft"],
                                  justify="left", anchor="w", wraplength=px(220))
        self.safe_text.grid(row=0, column=0, sticky="ew", padx=px(14), pady=px(12))

    def _checkbox(self, parent, text):
        """Case a cocher dessinee (la case native de Windows ne suit pas l'echelle) : case + libelle cliquables,
        focus clavier (Espace / Entree), couleur ambre, libelle en gras."""
        tk, px = self.tk, self.px
        box = tk.Frame(parent, bg=COL["card"], takefocus=1, cursor="hand2")
        size = px(20)
        cv = tk.Canvas(box, width=size, height=size, bg=COL["card"], highlightthickness=0, bd=0, cursor="hand2")
        cv.grid(row=0, column=0, sticky="nw", padx=(0, px(8)), pady=(px(1), 0))
        lab = tk.Label(box, text=text, font=self.f["small_b"], fg=COL["gold_ink"], bg=COL["card"], anchor="w",
                       justify="left", wraplength=px(210), cursor="hand2")
        lab.grid(row=0, column=1, sticky="w")
        box._focus = False

        def draw(*_a):
            cv.delete("all")
            on = bool(self.confirm_var.get())
            ring = COL["cyan_ink"] if box._focus else COL["gold_ink"]
            rounded(cv, 1, 1, size - 1, size - 1, px(5), fill=COL["gold"] if on else COL["card"], outline=ring,
                    width=px(2))
            if on:
                cv.create_line(px(5), px(10.5), px(8.5), px(14), px(15), px(6.5), fill=COL["ink1"], width=px(2.4),
                               capstyle="round", joinstyle="round")

        def toggle(_e=None):
            self.confirm_var.set(not self.confirm_var.get())
            self.on_confirm()
            return "break"

        def focus(v):
            box._focus = v
            draw()
        for w in (box, cv, lab):
            w.bind("<Button-1>", toggle)
        box.bind("<space>", toggle)
        box.bind("<Return>", toggle)
        box.bind("<FocusIn>", lambda e: focus(True))
        box.bind("<FocusOut>", lambda e: focus(False))
        self.confirm_var.trace_add("write", draw)
        box._draw, box._canvas, box._label = draw, cv, lab
        draw()
        return box

    def _name_width(self, label) -> int:
        """Largeur utile de la ligne : cadre de la ligne moins l'icone et une marge (repli avant la mise en page)."""
        row = label.master
        avail = row.winfo_width() - self.px(42 + 12) - self.px(10)
        return avail if avail > self.px(80) else self.px(180)

    def _fit_names(self, _e=None):
        names = getattr(self, "_names", None)
        if names is None:
            return
        self._fit_text(self.folder_val, names[0], self._name_width(self.folder_val))
        self._fit_text(self.name_val, names[1], self._name_width(self.name_val))

    def _fit_text(self, label, text, width):
        """Texte sur une ligne : abrege au milieu (« … ») s'il depasse `width` px ; le texte entier en infobulle."""
        font = self.f[label._font_key]
        shown = text
        if font.measure(text) > width:
            lo, hi = 4, len(text)
            while lo < hi:                              # plus long abrege qui tient
                mid = (lo + hi + 1) // 2
                if font.measure(abreger_milieu(text, mid)) <= width:
                    lo = mid
                else:
                    hi = mid - 1
            shown = abreger_milieu(text, lo)
        label.configure(text=shown)
        label._full = text if shown != text else None
        return shown

    def _tooltip(self, label):
        """Infobulle simple : le texte entier quand il est abrege."""
        tk = self.tk

        def show(_e=None):
            hide()
            if not getattr(label, "_full", None):
                return
            tip = tk.Toplevel(label)
            tip.wm_overrideredirect(True)
            tk.Label(tip, text=label._full, font=self.f["small"], fg=COL["ink1"], bg=COL["sunk"], bd=1,
                     relief="solid", padx=self.px(6), pady=self.px(3)).pack()
            tip.geometry(f"+{label.winfo_rootx()}+{label.winfo_rooty() + label.winfo_height() + self.px(4)}")
            label._tip = tip

        def hide(_e=None):
            tip = getattr(label, "_tip", None)
            if tip is not None:
                tip.destroy()
                label._tip = None
        label.bind("<Enter>", show)
        label.bind("<Leave>", hide)

    def _draw_file_icon(self, cv, name):
        px, ink = self.px, COL["ink1"]
        if name == "folder":
            cv.create_polygon(px(6), px(13), px(17), px(13), px(20), px(10), px(33), px(10), px(36), px(13),
                              px(36), px(32), px(6), px(32), fill=COL["gold"], outline=ink, width=px(2), joinstyle="round")
        else:
            cv.create_polygon(px(11), px(6), px(25), px(6), px(32), px(13), px(32), px(36), px(11), px(36),
                              fill=COL["violet_soft"], outline=ink, width=px(2), joinstyle="round")
            cv.create_rectangle(px(15), px(21), px(28), px(29), fill=COL["violet"], outline="")

    def _build_checks(self, main):
        tk, px = self.tk, self.px
        cv, body = self._card(main, fit=True, pad=20 if not self.compact else 14)
        cv.grid(row=2, column=0, sticky="ew", pady=(px(16 if not self.compact else 8), px(16 if not self.compact else 10)))
        body.grid_columnconfigure(1, weight=1)
        hero = tk.Frame(body, bg=COL["card"])
        hero.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, px(28)))
        n = tk.Frame(hero, bg=COL["card"])
        n.grid(row=0, column=0, sticky="w")
        self.hero_n = self._label(n, font="hero")
        self.hero_n.grid(row=0, column=0, sticky="s")
        self._label(n, text="/16", font="unit", fg="ink3").grid(row=0, column=1, sticky="s", pady=(0, px(8)))
        self._label(hero, text="engine checks", font="small", fg="ink3").grid(row=1, column=0, sticky="w")
        line = tk.Frame(body, bg=COL["card"])
        line.grid(row=0, column=1, sticky="ew", pady=(0, px(8)))
        line.grid_columnconfigure(0, weight=1)
        self.check_line = self._label(line, font="body_b", wraplength=px(700))
        self.check_line.grid(row=0, column=0, sticky="w")
        self.check_badge = self._badge(line)
        self.check_badge.grid(row=0, column=1, sticky="e", padx=(px(10), 0))
        self.report_link = self._link(line, "View report", self.on_report)
        self.pills = tk.Canvas(body, bg=COL["card"], highlightthickness=0, width=px(600),
                               height=px(72 if not self.compact else 62))
        self.pills.grid(row=1, column=1, sticky="ew")
        self.pills.bind("<Configure>", lambda e: self._draw_pills(force=True))
        self.pills._key = None

    def _bind_keys(self):
        r = self.root
        for mod in ("Control", "Command") if sys.platform == "darwin" else ("Control",):
            r.bind_all(f"<{mod}-o>", lambda e: self.on_choose_rom())
            r.bind_all(f"<{mod}-Return>", lambda e: self.on_start())
        r.bind_all("<Escape>", self._on_escape)
        r.bind_all("<F1>", lambda e: self.show_help())
        self.drop.enable(r, self.on_drop)

    # ------------------------------------------------------------------ dessins
    def _draw_verdict(self, force=False):
        if getattr(self, "model", None) is None:      # <Configure> avant le premier refresh (zone defilante)
            return
        cv, m = self.verdict, self.model
        key = (m.verdict, cv.winfo_width())
        if key == cv._key and not force:
            return
        cv._key = key
        px = self.px
        kind, head, sub = m.verdict
        bg = {"ok": COL["mint_soft"], "err": COL["red_soft"]}.get(kind, COL["sunk"])
        dot = {"ok": COL["mint"], "err": COL["red_btn"]}.get(kind, COL["hinge"])
        w, h = cv.winfo_width(), cv.winfo_height()
        cv.delete("all")
        rounded(cv, 0, 0, w, h, px(14), fill=bg, outline="")
        cx, cy, r = px(34), h / 2, px(18)
        cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=dot, outline="")
        if kind == "ok":
            cv.create_line(cx - px(7), cy, cx - px(2), cy + px(5), cx + px(8), cy - px(6), fill="#ffffff",
                           width=px(3), capstyle="round", joinstyle="round")
        else:
            cv.create_text(cx, cy, text="×" if kind == "err" else "?", font=self.f["h2"],
                           fill="#ffffff" if kind == "err" else COL["ink1"])
        cv.create_text(px(66), cy - px(9), text=head, font=self.f["verdict"], fill=COL["ink1"], anchor="w")
        cv.create_text(px(66), cy + px(13), text=sub, font=self.f["small"], fill=COL["ink2"], anchor="w")

    def _draw_cart(self, kind):
        cv, px = self.cart, self.px
        cv.delete("all")
        bg = {"ok": COL["gold_soft"], "err": COL["red_soft"]}.get(kind, COL["sunk"])
        rounded(cv, 0, 0, px(46), px(46), px(12), fill=bg, outline="")
        body = COL["gold"] if kind == "ok" else COL["card"]
        ink = {"err": COL["red_ink"], "idle": COL["ink3"]}.get(kind, COL["ink1"])
        rounded(cv, px(13), px(10), px(33), px(36), px(4), fill=body, outline=ink, width=px(1.8))
        cv.create_rectangle(px(17), px(14), px(29), px(23), fill="#ffffff", outline=ink, width=px(1.4))

    def _draw_device(self, cv, x, y, w, two):
        """Console stylisee : ecran(s) au trait anthracite, scene de combat, menu 2 x 2 aux quatre couleurs."""
        px, s = self.px, w / 230.0
        ink, lw = COL["ink1"], max(2, px(3) * w / 230)

        def R(a, b, c, d, r, **kw):
            return rounded(cv, x + a * s, y + b * s, x + c * s, y + d * s, r * s, **kw)

        def screen_scene(top):
            R(15, top, 215, top + 132, 20, fill="#ffffff", outline=ink, width=lw)
            R(35, top + 18, 195, top + 114, 8, fill=COL["screen"], outline="")
            cv.create_oval(x + 122 * s, y + (top + 53) * s, x + 182 * s, y + (top + 67) * s, fill=COL["ground"], outline="")
            cv.create_oval(x + 42 * s, y + (top + 96) * s, x + 114 * s, y + (top + 112) * s, fill=COL["ground"], outline="")
            cv.create_oval(x + 137 * s, y + (top + 27) * s, x + 167 * s, y + (top + 57) * s, fill=COL["gold"], outline=ink,
                           width=max(1, lw * 0.75))
            R(62, top + 72, 94, top + 102, 12, fill=COL["violet"], outline=ink, width=max(1, lw * 0.75))

        def menu(x0, y0, cw, chh, gap, r, out=True):
            colors = (COL["red"], COL["gold"], COL["mint"], COL["cyan"])
            for k, (dx, dy) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
                R(x0 + dx * (cw + gap), y0 + dy * (chh + gap), x0 + dx * (cw + gap) + cw, y0 + dy * (chh + gap) + chh, r,
                  fill=colors[k], outline=ink if out else "", width=max(1, lw * 0.5) if out else 0)

        screen_scene(8)
        if two:
            R(70, 142, 160, 156, 7, fill=COL["hinge"], outline="")
            R(15, 158, 215, 290, 20, fill="#ffffff", outline=ink, width=lw)
            R(35, 176, 195, 272, 8, fill=COL["bg"], outline="")
            menu(47, 188, 64, 34, 8, 8, out=False)
        else:
            menu(112, 80, 36, 17, 4, 5)

    def _draw_stage(self, force=False):
        if getattr(self, "model", None) is None:      # <Configure> avant le premier refresh (zone defilante)
            return
        cv, m = self.stage, self.model
        w, h = cv.winfo_width(), cv.winfo_height()
        key = (m.screen, m.arrow_label, round(m.arrow_progress, 3), m.drop_title, w, h)
        if key == cv._key and not force:
            return
        cv._key = key
        px = self.px
        cv.delete("all")
        if w < 40 or h < 40:
            return
        rounded(cv, 1, 2, w - 1, h - 1, px(16), fill=COL["line"], outline="")
        rounded(cv, 1, 1, w - 1, h - 2, px(16), fill=COL["card"], outline=COL["line"])
        steps = 24                                          # ciel : degrade en bandes (pas d'alpha dans Tk)
        for k in range(steps):
            y0, y1 = 2 + k * (h * 0.46) / steps, 2 + (k + 1) * (h * 0.46) / steps + 1
            cv.create_rectangle(px(4), y0, w - px(4), y1, fill=blend(COL["sky_top"], COL["card"], k / steps), outline="")
        if m.screen in ("home", "refused"):
            dx, dy = px(18), px(18)
            rounded(cv, dx, dy, w - dx, h - dy, px(14), fill="", outline="#9fb4c8", width=px(2), dash=(6, 5))
            cy = h / 2 - px(40)
            c0 = w / 2
            rounded(cv, c0 - px(24), cy - px(30), c0 + px(24), cy + px(26), px(6), fill=COL["gold"], outline=COL["ink1"],
                    width=px(2))
            cv.create_rectangle(c0 - px(14), cy - px(20), c0 + px(14), cy, fill="#ffffff", outline=COL["ink1"], width=px(1.6))
            title = m.drop_title if (self.drop.enabled or m.screen == "refused") else "Choose your ROM"
            cv.create_text(c0, cy + px(52), text=title, font=self.f["verdict"], fill=COL["ink1"])
            cv.create_text(c0, cy + px(80), text=m.drop_text, font=self.f["small"], fill=COL["ink3"], width=px(340),
                           justify="center")
            cv.create_window(c0, cy + px(128), window=self.drop_button)
            return
        # avant -> apres
        bw, aw, arrow_w, gap = px(138), px(230), px(84), px(16)
        total = bw + arrow_w + aw + 2 * gap
        scale = min(1.0, (w - px(40)) / total)
        bw, aw, arrow_w, gap = bw * scale, aw * scale, arrow_w * scale, gap * scale
        x0 = (w - (bw + arrow_w + aw + 2 * gap)) / 2
        bh, ah = bw * 300 / 230, aw * 150 / 230
        art_h = max(bh, ah)
        y_mid = h * 0.42
        self._draw_device(cv, x0, y_mid - bh / 2, bw, two=True)
        xa = x0 + bw + gap + arrow_w + gap
        self._draw_device(cv, xa, y_mid - ah / 2, aw, two=False)
        if m.screen == "done":
            s = aw / 230
            bx, by = xa + 205 * s, y_mid - ah / 2 + 18 * s
            r = 14 * s
            cv.create_oval(bx - r, by - r, bx + r, by + r, fill=COL["mint"], outline=COL["ink1"], width=px(2))
            cv.create_line(bx - 6 * s, by, bx - 2 * s, by + 4 * s, bx + 6 * s, by - 5 * s, fill="#ffffff", width=px(2.5),
                           capstyle="round")
        # fleche de progression
        ax0, ax1, ay = x0 + bw + gap, x0 + bw + gap + arrow_w - px(12), y_mid - px(8)
        rounded(cv, ax0, ay - px(3), ax1, ay + px(3), px(3), fill="#d5e3ee", outline="")
        if m.arrow_progress > 0:
            rounded(cv, ax0, ay - px(3), ax0 + (ax1 - ax0) * m.arrow_progress, ay + px(3), px(3), fill=COL["cyan"],
                    outline="")
        cv.create_line(ax1 + px(2), ay - px(6), ax1 + px(9), ay, ax1 + px(2), ay + px(6), fill=COL["cyan_ink"],
                       width=px(2.6), capstyle="round", joinstyle="round")
        label_w = self.f["small_head"].measure(m.arrow_label)
        room = (xa - (x0 + bw)) - px(8)                       # espace libre entre les deux appareils
        if label_w <= room:
            cv.create_text((ax0 + ax1) / 2, ay + px(18), text=m.arrow_label, font=self.f["small_head"],
                           fill=COL["cyan_ink"])
        else:                                                 # colonne etroite : au-dessus des dessins, sans contact
            cv.create_text((x0 + bw + xa) / 2, y_mid - art_h / 2 - px(12), text=m.arrow_label,
                           font=self.f["small_head"], fill=COL["cyan_ink"])
        # legendes alignees sur une meme ligne
        ty = y_mid + art_h / 2 + px(22)
        # CLOSURE-02 : a 150 % les dessins retrecissent (scale < 1) mais pas les legendes : largeur bornee par
        # l'ecart des deux centres (sinon « Two screens... » chevauche « One screen... », capture 1920x1080-150)
        cap_w = min(px(190), (xa + aw / 2) - (x0 + bw / 2) - px(28))
        if cap_w < px(120):                                   # colonne etroite (1366 x 768) : legendes empilees
            self._stacked_captions(cv, m, w, h, ty)
            return
        for cx, title, text in ((x0 + bw / 2, "Your game", "Two screens: action on top, menus below."),
                                (xa + aw / 2, "After conversion",
                                 m.after_caption)):
            half = cap_w / 2
            cx = min(max(cx, half + px(10)), w - half - px(10))      # la legende reste dans la carte
            cv.create_text(cx, ty, text=title, font=self.f["btn"], fill=COL["ink1"])
            cv.create_text(cx, ty + px(12), text=text, font=self.f["small"], fill=COL["ink3"], width=cap_w,
                           justify="center", anchor="n")

    def _stacked_captions(self, cv, m, w, h, ty):
        """Legendes l'une sous l'autre, sur toute la largeur ; si la hauteur manque, les titres seuls."""
        px, width = self.px, w - px(36)
        y = ty - px(6)
        for title, text in (("Your game", "Two screens: action on top, menus below."),
                            ("After conversion", m.after_caption)):
            cv.create_text(w / 2, y, text=title, font=self.f["btn"], fill=COL["ink1"], tags=("cap",))
            item = cv.create_text(w / 2, y + px(11), text=text, font=self.f["small"], fill=COL["ink3"], width=width,
                                  justify="center", anchor="n", tags=("cap", "cap_text"))
            y = cv.bbox(item)[3] + px(16)
        if cv.bbox("cap")[3] > h - px(8):                     # ne deborde jamais de la carte
            cv.delete("cap_text")
            cv.delete("cap")
            y = ty
            for title in ("Your game", "After conversion"):
                cv.create_text(w / 2, y, text=title, font=self.f["small_head"], fill=COL["ink1"], tags=("cap",))
                y += px(20)

    def _draw_pills(self, force=False):
        if getattr(self, "model", None) is None:      # <Configure> avant le premier refresh (zone defilante)
            return
        cv, m = self.pills, self.model
        w, h = cv.winfo_width(), cv.winfo_height()
        key = (tuple(k.state for k in m.checks), w, h)
        if key == cv._key and not force:
            return
        cv._key = key
        cv.delete("all")
        if w < 40:
            return
        px = self.px
        gap_g, gap_p = px(22), px(6)
        unit = (w - 3 * gap_g - 12 * gap_p) / 16
        x = 0
        pill_h = px(42 if not self.compact else 36)
        top = h - pill_h - 1
        for name, a, b in GROUPS:
            n = b - a
            gw = n * unit + (n - 1) * gap_p
            cv.create_text(x, px(8), text=name, font=self.f["small_head"], fill=COL["ink2"], anchor="w")
            cv.create_rectangle(x, px(19), x + gw, px(21), fill=COL["line"], outline="")
            for k in range(a, b):
                c = m.checks[k]
                px0 = x + (k - a) * (unit + gap_p)
                fill, ink, out = {"ok": (COL["mint"], COL["mint_dark"], ""), "en_cours": (COL["ink1"], "#ffffff", ""),
                                  "echec": (COL["red_soft"], COL["red_ink"], COL["red_btn"])}.get(
                    c.state, (COL["card"], COL["ink3"], COL["line"]))
                rounded(cv, px0, top, px0 + unit, top + pill_h, px(10), fill=fill, outline=out,
                        width=px(2) if c.state == "echec" else px(1.5))
                cv.create_text(px0 + unit / 2, top + pill_h / 2, text=str(k + 1), font=self.f["pill"], fill=ink)
            x += gw + gap_g

    # ------------------------------------------------------------------ actions
    def _on_primary(self):
        action = self.model.primary[1]
        {"start": self.on_start, "open_folder": self.on_open_folder, "again": self.on_again,
         "fallback_swap": self.on_fallback_swap}.get(action, lambda: None)()

    def _on_secondary(self):
        if self.model.secondary is None:
            return
        action = self.model.secondary[1]
        {"cancel": self.on_cancel, "choose": self.on_choose_rom, "new": self.on_choose_rom}.get(action, lambda: None)()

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
        self.confirm_var.set(bool(c.confirmed))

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
        self.controller.set_confirmed(self.confirm_var.get())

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
            self.st_bold.configure(text="Path copied")
            self.st_rest.configure(text="· " + str(target))
            return
        try:
            open_path(target)
        except OSError as exc:
            self.controller.log(f"Could not open ({type(exc).__name__}).")

    def on_open_folder(self):
        r = self.controller.result
        self._start_file(r.output_path.parent if r is not None and r.ok and r.output_path is not None else None)

    def on_report(self):
        r = self.controller.result
        self._start_file(getattr(r, "report_path", None))

    def on_reports(self):
        root = self.controller.reports_root
        if root is not None:
            try:
                root.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        self._start_file(root)

    def _on_escape(self, _e=None):
        if self.report_window is not None:
            self._close("report_window")
        elif self.notes_window is not None:
            self._close("notes_window")
        elif self.help_window is not None:
            self._close("help_window")
        elif self.controller.can_cancel:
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
        if self._after is not None:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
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

    def _text_window(self, attr, title, sections):
        if getattr(self, attr) is not None:
            getattr(self, attr).lift()
            return
        tk, px = self.tk, self.px
        win = tk.Toplevel(self.root, bg=COL["card"])
        win.title(title)
        win.transient(self.root)
        work_w, work_h = _work_area(self.root)
        win.geometry(f"{min(px(620), work_w - px(20))}x{min(px(560), work_h - px(70))}")
        win.protocol("WM_DELETE_WINDOW", lambda: self._close(attr))
        txt = tk.Text(win, wrap="word", font=self.f["small"], fg=COL["ink1"], bg=COL["card"], bd=0,
                      padx=px(20), pady=px(16), highlightthickness=0)
        txt.tag_configure("h", font=self.f["h2"], spacing1=px(10), spacing3=px(4))
        for head, lines in sections:
            txt.insert("end", head + "\n", "h")
            for line in lines:
                txt.insert("end", f"• {line}\n")
        txt.configure(state="disabled")
        txt.pack(fill="both", expand=True)
        setattr(self, attr, win)

    def show_notes(self):
        ch = self.controller.choice
        if ch is None:
            return
        self._text_window("notes_window", "Full test notes", (
            ("About these notes", ["They come from the engine catalogue, in French, exactly as written by the tests."]),
            ("Shown to work (démontré)", list(ch.demonstrated) or ["—"]),
            ("Limitations (limites)", list(ch.limitations) or ["—"])))

    def show_report(self):
        """Compatibility report prepared from public facts only; the user copies it and opens the form."""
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
        win = tk.Toplevel(self.root, bg=COL["card"])
        win.title("Report compatibility")
        win.transient(self.root)
        work_w, work_h = _work_area(self.root)                           # tient a l'ecran a 125 / 150 %
        win.geometry(f"{min(px(620), work_w - px(20))}x{min(px(560), work_h - px(70))}")   # cadre et titre en plus
        win.protocol("WM_DELETE_WINDOW", lambda: self._close("report_window"))
        intro = ("Optional and voluntary. Nothing is sent by 1Screen Convert: copy the text below, open the public "
                 "report form in your own browser (address below) and paste it. No ROM, save, file path or personal "
                 "data is included. Your report stays unverified until a maintainer reproduces it.")
        tk.Label(win, text=intro, font=self.f["small"], fg=COL["ink2"], bg=COL["card"], justify="left",
                 wraplength=px(580)).pack(fill="x", padx=px(20), pady=(px(16), px(8)))
        row = tk.Frame(win, bg=COL["card"])
        row.pack(side="bottom", fill="x", padx=px(20), pady=px(14))     # boutons toujours visibles
        box = tk.Frame(win, bg=COL["card"])
        box.pack(fill="both", expand=True, padx=px(20))
        bar = tk.Scrollbar(box, orient="vertical")
        txt = tk.Text(box, wrap="word", font=self.f["small"], fg=COL["ink1"], bg=COL["card"], bd=0, height=8,
                      padx=px(20), pady=px(8), highlightthickness=1, highlightbackground=COL["line"],
                      yscrollcommand=bar.set)
        bar.configure(command=txt.yview)
        txt.insert("end", text)
        txt.configure(state="disabled")
        bar.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)

        def copy(value, note):
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            copied.configure(text=note)

        # l'application n'ouvre ni navigateur ni reseau (tests/app/test_service.py) : l'adresse est copiee
        tk.Label(win, text=community.ISSUE_FORM_URL, font=self.f["small"], fg=COL["cyan_ink"], bg=COL["card"],
                 anchor="w").pack(side="bottom", fill="x", padx=px(20))
        flat = dict(font=self.f["btn"], relief="solid", bd=max(1, px(2)), bg=COL["card"], fg=COL["ink1"],
                    activebackground=COL["sunk"], activeforeground=COL["ink1"], highlightthickness=0,
                    padx=px(14), pady=px(6), cursor="hand2")      # contour plein, comme les boutons de l'appli
        tk.Button(row, text="Copy text", command=lambda: copy(text, "Text copied."), **flat).pack(side="left")
        tk.Button(row, text="Copy form link", command=lambda: copy(community.ISSUE_FORM_URL, "Link copied."),
                  **flat).pack(side="left", padx=px(10))
        tk.Button(row, text="Close", command=lambda: self._close("report_window"), **flat).pack(side="right")
        copied = tk.Label(row, text="", font=self.f["small"], fg=COL["ink3"], bg=COL["card"])
        copied.pack(side="left", padx=px(10))
        self.report_window = win

    def show_help(self):
        from . import version_line
        self._text_window("help_window", f"Help · {APP_TITLE}", (
            (APP_TITLE, [f"Version {APP_VERSION} · pre-release of 1Screen Convert (GPL-3.0-or-later). Not affiliated with Nintendo, The Pokémon Company, Game Freak or Creatures.", version_line()]),
            ("How it works", ["Choose or drop the .nds dump of your own cartridge.",
                              "The engine runs 16 checks; nothing is written until the last one.",
                              "A new file is created; the original ROM is never modified and no file is overwritten.",
                              "Keyboard: Ctrl+O choose a ROM · Ctrl+Enter convert · Esc cancel · F1 help."]),
            ("Compatibility", ["Pokémon HeartGold (French version): partial support (default output crossover-x7).",
                               "Pokémon SoulSilver (French version): experimental, not validated for the game.",
                               "Other DS games built with the Nintendo SDK: L+R screen swap; automatic swap where "
                               "recognised (Platinum, Black, Black 2...), experimental battle interface on some.",
                               "An unrecognised or unsafe ROM is refused, without modification.",
                               "Report compatibility (left menu): prepares a voluntary report to paste in the "
                               "public form; nothing is sent by the application."]),
            ("Licence and credits", ["GPL-3.0-or-later (1Screen Convert, Rob.nvr).",
                                     "1ScreenHGSS (MIT licence): base of the single-screen conversion.",
                                     "ndspy 4.2.0 (GPL-3.0-or-later): reading and writing DS ROMs.",
                                     "Python and Tcl/Tk (PSF and Tcl/Tk licences)."]),
            ("Notice", ["Unofficial personal project, not affiliated with Nintendo, Game Freak, Creatures or "
                        "The Pokémon Company.", "No ROM is provided."])))

    # ------------------------------------------------------------------ rafraichissement
    def refresh(self):
        m = self.model = build(self.controller)
        self.h1.configure(text=m.title)
        self.sub.configure(text=m.subtitle)
        if m.secondary is None:
            self.b_second.grid_remove()
        else:
            self.b_second.grid()
            self._set_button(self.b_second, m.secondary[0], m.secondary[2], "stop" if m.secondary[1] == "cancel" else None)
        self._set_button(self.b_primary, m.primary[0], m.primary[2], m.primary[3])
        # compatibilite
        self._set_badge(self.compat_badge, *m.compat_badge)
        self._draw_verdict()
        self._draw_cart(m.game[2])
        self.game_name.configure(text=m.game[0])
        self.game_sub.configure(text=m.game[1])
        self._fill_rows(m)
        # sortie
        editable = m.output_editable
        self._names = (m.folder or "Same folder as the ROM", m.filename or "—")
        self._fit_names()
        for link, done in ((self.folder_link, self.folder_done), (self.name_link, self.name_done)):
            if editable:
                done.grid_remove()
                link.grid(row=0, column=2, sticky="e")
            else:
                link.grid_remove()
                if m.output_created:
                    done.grid(row=0, column=2, sticky="e")
                else:
                    done.grid_remove()
        if m.needs_confirm and m.screen == "ready":
            self.confirm.grid(row=4, column=0, sticky="w", pady=(self.px(8), 0))
            self.confirm_var.set(m.confirmed)
        else:
            self.confirm.grid_remove()
        if m.problem:
            self.problem.configure(text=m.problem)
            self.problem.grid(row=5, column=0, sticky="w", pady=(self.px(8), 0))
        else:
            self.problem.grid_remove()
        self.safe_text.configure(text=m.safe_note)
        self.safe.grid()                               # la note reste visible a toutes les tailles
        # centre, controles, barre d'etat
        self._draw_stage()
        self.hero_n.configure(text=str(m.done))
        self.check_line.configure(text=m.check_line)
        self._set_badge(self.check_badge, *m.check_badge)
        if m.report_available and m.screen in ("done", "failed"):
            self.report_link.grid(row=0, column=2, sticky="e", padx=(self.px(12), 0))
        else:
            self.report_link.grid_remove()
        self._draw_pills()
        self.st_bold.configure(text=m.status_bold)
        self.st_rest.configure(text="· " + m.status_rest if m.status_rest else "")
        if self._keys.get("cards") != self._keys.get("rows"):   # contenu des cartes change : remesurer la zone
            self._keys["cards"] = self._keys.get("rows")
            self.root.after_idle(self._cards_layout)

    def _fill_rows(self, m):
        tk, px = self.tk, self.px
        key = (m.rom_rows, m.support, m.features, m.notes_available)
        if self._keys.get("rows") == key:
            return
        self._keys["rows"] = key
        for wdg in self.kv.winfo_children():
            wdg.destroy()
        rows = m.rom_rows                                           # toutes les lignes, meme en compact (defilement)
        for r, (k, v) in enumerate(rows):
            tk.Frame(self.kv, bg=COL["line"], height=1).grid(row=2 * r, column=0, columnspan=2, sticky="ew")
            self._label(self.kv, text=k, font="small", fg="ink3").grid(row=2 * r + 1, column=0, sticky="w",
                                                                      pady=px(5 if self.compact else 8),
                                                                      padx=(0, px(10)))
            self._label(self.kv, text=v, font="small", wraplength=px(170), justify="right").grid(
                row=2 * r + 1, column=1, sticky="e")
        tk.Frame(self.kv, bg=COL["line"], height=1).grid(row=2 * len(rows), column=0, columnspan=2, sticky="ew")
        if m.support is None:
            self.sup_badge.grid_remove()
            self.sup_title.configure(text="Why?" if m.screen == "refused" else "Support")
        else:
            self.sup_badge.grid()
            self._set_badge(self.sup_badge, *m.support)
            self.sup_title.configure(text="Support")
        for wdg in self.feat.winfo_children():
            wdg.destroy()
        if not m.features and m.screen == "home":
            self._label(self.feat, text="Any DS game: HeartGold and SoulSilver (FR) are fully verified, other games get experimental outputs. Compatibility "
                                        "appears here after analysis.", font="small", fg="ink2",
                        wraplength=px(240)).grid(row=0, column=0, columnspan=2, sticky="w")
        for r, (kind, text) in enumerate(m.features):
            if kind == "err":
                self._label(self.feat, text=text, font="small", fg="ink2", wraplength=px(240)).grid(
                    row=r, column=0, columnspan=2, sticky="w")
                continue
            dot = tk.Canvas(self.feat, width=px(24), height=px(24), bg=COL["card"], highlightthickness=0)
            dot.create_oval(1, 1, px(23), px(23), fill=COL["mint"] if kind == "ok" else COL["gold"], outline="")
            if kind == "ok":
                dot.create_line(px(7), px(12), px(10.5), px(15.5), px(17), px(8.5), fill="#ffffff", width=px(2.4),
                                capstyle="round", joinstyle="round")
            else:
                dot.create_line(px(12), px(6.5), px(12), px(13.5), fill=COL["ink1"], width=px(2.6), capstyle="round")
                dot.create_oval(px(10.6), px(16.2), px(13.4), px(19), fill=COL["ink1"], outline="")
            pad = px(2 if self.compact else 5)
            dot.grid(row=r, column=0, sticky="nw", pady=pad, padx=(0, px(10)))
            self._label(self.feat, text=text, font="small", wraplength=px(210)).grid(row=r, column=1, sticky="w",
                                                                                      pady=pad)
        if m.notes_available:
            self.notes_link.grid()
        else:
            self.notes_link.grid_remove()


def can_open_paths() -> bool:
    """Seul Windows ouvre un dossier sans lancer de programme : l'application ne lance jamais de sous-processus."""
    return hasattr(os, "startfile")


def open_path(target) -> None:
    os.startfile(str(target))                  # noqa: S606 - dossier ou rapport produit par l'application


def fit_scale(dpi_scale: float, work_w: int, work_h: int) -> float:
    """Echelle de l'interface : celle de Windows, reduite si la maquette ne tient pas dans la zone utile (largeur
    MIN_W ; hauteur MIN_H_SCROLL, la zone des cartes defilant au besoin), jamais sous 100 %.
    1366x768 a 125 / 150 % : ~1,11 ; 1920x1080 a 150 % : 1,5."""
    fit = min((work_w - 16) / MIN_W, (work_h - 40) / MIN_H_SCROLL)
    return max(1.0, min(dpi_scale, fit))


def _work_area(root):
    """Zone utile de l'ecran principal (barre des taches exclue), en px physiques ; repli : taille de l'ecran."""
    try:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):     # SPI_GETWORKAREA
            return rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        pass
    return root.winfo_screenwidth(), root.winfo_screenheight()


def main(controller: Controller | None = None) -> int:   # pragma: no cover - ouvre une vraie fenetre
    import tkinter
    from tkinter import filedialog, simpledialog
    from .gui2 import _dpi_aware, data_dir
    from .paths import reports_dir
    from .prefs import Preferences
    _dpi_aware()
    controller = controller or Controller(prefs=Preferences(data_dir()), reports_root=reports_dir())
    root = tkinter.Tk()
    view = RomConvertView(root, tkinter, filedialog, controller, simpledialog=simpledialog)
    root.protocol("WM_DELETE_WINDOW", view.close)
    root.mainloop()
    return 0
