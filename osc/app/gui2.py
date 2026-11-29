# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Interface moderne de 1Screen Convert (laboratoire OSC-V2-MASTER-FINAL-CLOSURE), direction « Charniere ».

Meme logique que l'ancienne fenetre : le `Controller` existant (verifications, fil de travail, annulation) et le
service partage. Cette vue n'ajoute aucune regle de conversion ; elle affiche le `Presenter` (textes accentues,
progression faite des 16 controles reels). L'ancienne fenetre reste disponible : `--interface classique`.

Clavier : Ctrl+O choisir une ROM · fleches haut/bas dans la liste des sorties · Espace ou Entree pour choisir ·
Ctrl+Entree convertir · Echap interrompre (ou fermer la fenetre d'informations) · F1 informations.
Glisser-deposer d'un fichier .nds sur la fenetre (Windows ; sinon le bouton suffit).

UXUI-FINAL-REVIEW : la fenetre tient dans la zone utile de l'ecran (1366 x 768, 125 %, 150 %) ; densite compacte
sous 730 px logiques ; polices nommees (changement de densite en place) ; resume de la sortie + fenetre « Details de
la sortie » (les textes du catalogue reel debordaient) ; survol ; lignes reconstruites seulement si elles changent ;
chemins abreges a la largeur reelle ; fermeture propre (boucle de scrutation annulee).
"""

from __future__ import annotations

import os

from . import APP_VERSION, theme
from .controller import Controller
from .dnd_windows import DropTarget
from .presenter import ACCUEIL, CONFIGURATION, CONVERSION, RESULTAT, Presenter, abreger_milieu

POLL_MS = 100
C = theme.COLORS


class ModernView:
    def __init__(self, root, tk, filedialog, controller: Controller | None = None, ttk=None):
        self.root, self.tk, self.filedialog, self.ttk = root, tk, filedialog, ttk
        self.controller = controller or Controller()
        self.controller.view = self
        self.p = Presenter(self.controller)
        self._updating = False
        self._screen = None
        self.drop = DropTarget()
        self.info_window = None
        self._after = None
        self._rows_key = None
        self.compact = False
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self._fonts()
        root.title(f"1Screen Convert {APP_VERSION}")
        root.configure(bg=C["bezel"])
        work_w, work_h = _work_area(root)
        w, h, mw, mh = theme.fit_window(work_w, work_h, self.scale)
        root.geometry(f"{w}x{h}")
        root.minsize(mw, mh)
        self.compact = h / self.scale < theme.COMPACT_BELOW
        self._apply_font_sizes()
        self._icon()
        self.confirm_var = tk.BooleanVar(value=False)
        self.name_var = tk.StringVar(value="")
        self.name_var.trace_add("write", self._on_name)
        self._build()
        self._bind_keys()
        self._apply_density(self.compact, force=True)
        self.refresh()
        self._after = root.after(POLL_MS, self._tick)

    # ------------------------------------------------------------------ fondations
    def px(self, value) -> int:
        return int(round(value * self.scale))

    def _fonts(self):
        import tkinter.font as tkfont
        available = set(tkfont.families(self.root))
        fam = {k: theme.pick(v, available) for k, v in theme.FONT_FAMILIES.items()}
        self.has_icons = any(f.lower() in {a.lower() for a in available} for f in theme.FONT_FAMILIES["icons"])
        roles = {"hero": ("display", "hero", 0), "title": ("label", "title", 0), "eyebrow": ("label", "small", 1),
                 "body": ("text", "body", 0), "body_b": ("text_semibold", "body", 0), "small": ("text", "small", 0),
                 "button": ("label", "button", 0), "button_big": ("display", "button", 3), "mono": ("mono", "mono", 0),
                 "icon": ("icons", "body", 0), "icon_big": ("icons", "hero", 0)}
        self._roles = roles
        self.f = {k: tkfont.Font(self.root, family=fam[f], size=theme.SIZES[size] + extra)
                  for k, (f, size, extra) in roles.items()}
        self.families = fam

    def _apply_font_sizes(self):
        sizes = theme.SIZES_COMPACT if self.compact else theme.SIZES
        for key, (_family, size, extra) in self._roles.items():
            self.f[key].configure(size=sizes[size] + extra)

    def _icon(self):
        """Icone originale dessinee par le programme : deux ecrans replies en un, une charniere jaune."""
        try:
            img = self.tk.PhotoImage(width=32, height=32)
            img.put(C["deep"], to=(0, 0, 32, 32))
            img.put(C["panel"], to=(4, 3, 28, 14))
            img.put(C["ink2"], to=(6, 5, 26, 12))
            img.put(C["signal"], to=(2, 15, 30, 17))
            img.put(C["panel"], to=(4, 18, 28, 29))
            img.put(C["ink1"], to=(6, 20, 26, 27))
            self.root.iconphoto(True, img)
            self._icon_img = img
        except Exception:
            pass

    def _label(self, parent, text="", font="body", fg="ink2", bg=None, **kw):
        return self.tk.Label(parent, text=text, font=self.f[font], fg=C[fg], bg=bg or parent["bg"],
                             anchor="w", justify="left", **kw)

    def _button(self, parent, text, command, primary=False, big=False):
        b = self.tk.Button(parent, text=text, command=command, font=self.f["button_big" if big else "button"],
                           relief="flat", bd=0, cursor="hand2", padx=self.px(18 if big else 14),
                           pady=self.px(8 if big else 6), highlightthickness=self.px(2),
                           highlightcolor=C["focus"], highlightbackground=parent["bg"], takefocus=1)
        b._primary = primary
        b._enabled = True
        self._style_button(b, True)
        b.bind("<Enter>", lambda e: b._enabled and b.configure(bg=C["signal_hover" if b._primary else "panel_hover"]))
        b.bind("<Leave>", lambda e: self._style_button(b, b._enabled))
        return b

    def _style_button(self, b, enabled):
        b._enabled = bool(enabled)
        if b._primary:
            bg, fg = (C["signal"], C["signal_ink"]) if enabled else (C["disabled_bg"], C["disabled_ink"])
            active = C["signal_hover"]
        else:
            bg, fg = (C["panel"], C["ink1"]) if enabled else (C["disabled_bg"], C["disabled_ink"])
            active = C["panel_hover"]
        b.configure(bg=bg, fg=fg, activebackground=active, activeforeground=fg, disabledforeground=C["disabled_ink"],
                    state="normal" if enabled else "disabled", cursor="hand2" if enabled else "arrow")

    def _entry(self, parent, var):
        return self.tk.Entry(parent, textvariable=var, font=self.f["body"], bg=C["panel"], fg=C["ink1"],
                             insertbackground=C["ink1"], relief="flat", highlightthickness=self.px(1),
                             highlightbackground=C["line"], highlightcolor=C["signal"],
                             disabledbackground=C["disabled_bg"], disabledforeground=C["disabled_ink"])

    # ------------------------------------------------------------------ construction
    def _build(self):
        tk, root, px = self.tk, self.root, self.px
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(0, weight=1, uniform="ecran")
        root.grid_rowconfigure(2, weight=1, uniform="ecran")
        self.top = tk.Frame(root, bg=C["ground"])
        self.top.grid(row=0, column=0, sticky="nsew", padx=px(14), pady=(px(14), 0))
        self.top.grid_propagate(False)
        self.hinge = tk.Frame(root, bg=C["bezel"], height=px(44))
        self.hinge.grid(row=1, column=0, sticky="ew")
        self.hinge.grid_propagate(False)
        self.bottom = tk.Frame(root, bg=C["deep"])
        self.bottom.grid(row=2, column=0, sticky="nsew", padx=px(14), pady=(0, px(14)))
        self.bottom.grid_propagate(False)
        self._build_hinge()
        for half in (self.top, self.bottom):
            half.grid_rowconfigure(0, weight=1)
            half.grid_columnconfigure(0, weight=1, uniform="half")
            half.grid_columnconfigure(1, weight=1, uniform="half")

        # --- haut : accueil (zone de depot) et ROM + sorties
        self.drop_zone = tk.Frame(self.top, bg=C["ground"], highlightthickness=px(2),
                                  highlightbackground=C["line"], highlightcolor=C["signal"], takefocus=0)
        inner = tk.Frame(self.drop_zone, bg=C["ground"])
        inner.place(relx=0.5, rely=0.5, anchor="center")
        if self.has_icons:
            self._label(inner, theme.ICONS["drop"], "icon_big", "ink3").pack(anchor="center")
        self.drop_title = self._label(inner, "Déposez ici votre ROM Nintendo DS (.nds)", "title", "ink1")
        self.drop_title.pack(anchor="center", pady=(px(4), px(2)))
        self._label(inner, "ou", "small", "ink3").pack(anchor="center")
        self.open_button = self._button(inner, "Choisir un fichier…", self.on_choose_rom, primary=True)
        self.open_button.pack(anchor="center", pady=px(8))
        self.drop_note = self._label(inner, "Seuls les dumps exacts de Pokémon HeartGold (France) et SoulSilver "
                                     "(France) sont reconnus. La ROM d'origine n'est jamais modifiée.",
                                     "small", "ink3", wraplength=px(760))
        self.drop_note.configure(justify="center", anchor="center")
        self.drop_note.pack(anchor="center")

        self.rom_panel = tk.Frame(self.top, bg=C["ground"])
        self._label(self.rom_panel, "Votre ROM", "eyebrow", "ink3").pack(anchor="w")
        self.game_label = self._label(self.rom_panel, "", "hero", "ink1", wraplength=px(440))
        self.game_label.pack(anchor="w", pady=(px(2), px(4)))
        self.status_label = self._label(self.rom_panel, "", "title", "ink1", wraplength=px(440))
        self.status_label.pack(anchor="w", pady=(0, px(2)))
        self.file_label = self._label(self.rom_panel, "", "body", "ink2", wraplength=px(440))
        self.file_label.pack(anchor="w")
        self.details = tk.Frame(self.rom_panel, bg=C["ground"])
        self.details.pack(anchor="w", fill="x", pady=(px(10), px(12)))
        self.refusal_label = self._label(self.rom_panel, "", "body", "ink1", wraplength=px(440))
        self.change_button = self._button(self.rom_panel, "Changer de ROM", self.on_choose_rom)
        self.change_button.pack(anchor="w")

        self.out_panel = tk.Frame(self.top, bg=C["ground"])
        self.out_panel.grid_columnconfigure(0, weight=1)
        self.out_panel.grid_rowconfigure(1, weight=1, minsize=px(64))
        self.out_title = self._label(self.out_panel, "Sortie", "eyebrow", "ink3")
        self.out_title.grid(row=0, column=0, sticky="nw", pady=(0, px(6)))
        self.out_canvas = tk.Canvas(self.out_panel, bg=C["ground"], highlightthickness=0, bd=0, height=px(64))
        self.out_canvas.grid(row=1, column=0, sticky="nsew")
        self.out_scroll = None
        if self.ttk is not None:
            self.out_scroll = self.ttk.Scrollbar(self.out_panel, orient="vertical", command=self.out_canvas.yview,
                                                 style="OSC.Vertical.TScrollbar")
            self.out_canvas.configure(yscrollcommand=self.out_scroll.set)
        self.out_list = tk.Frame(self.out_canvas, bg=C["ground"])
        self._out_window = self.out_canvas.create_window(0, 0, window=self.out_list, anchor="nw")
        self.out_list.bind("<Configure>", self._on_list_configure)
        self.out_canvas.bind("<Configure>", lambda e: self.out_canvas.itemconfigure(self._out_window, width=e.width))
        self.out_canvas.bind("<MouseWheel>", self._on_wheel)
        self.out_list.bind("<MouseWheel>", self._on_wheel)

        self.rows = []
        self.known_panel = tk.Frame(self.top, bg=C["ground"])
        self._label(self.known_panel, "Jeux reconnus", "eyebrow", "ink3").pack(anchor="nw",
                                                                             pady=(0, px(6)))
        for line in self.p.informations()["compatibilite"]:
            self._label(self.known_panel, "· " + line, "small", "ink2", wraplength=px(440)).pack(anchor="w")

        # --- bas : destination / conversion / resultat (gauche) et controles (droite)
        self.left = tk.Frame(self.bottom, bg=C["deep"])
        self.left.grid(row=0, column=0, sticky="nsew", padx=(px(44), px(20)), pady=px(14))
        self.right = tk.Frame(self.bottom, bg=C["deep"])
        self.right.grid(row=0, column=1, sticky="nsew", padx=(px(20), px(44)), pady=px(14))
        self._build_destination()
        self.confirm = tk.Checkbutton(self.dest, text="", variable=self.confirm_var, command=self.on_confirm,
                                      font=self.f["body"], indicatoron=False, relief="flat", bd=0, offrelief="flat",
                                      bg=C["deep"], fg=C["caution"], activebackground=C["panel"],
                                      activeforeground=C["caution"], selectcolor=C["deep"], anchor="w",
                                      padx=self.px(4), pady=self.px(2), cursor="hand2",
                                      highlightthickness=self.px(2), highlightcolor=C["focus"],
                                      highlightbackground=C["deep"], disabledforeground=C["disabled_ink"])
        self.confirm.lower(self.start_button.master)      # ordre de tabulation : la case AVANT Convertir
        self._build_progress()
        self._build_result()
        self._build_intro()
        self._build_checks()
        self.right.bind("<Configure>", self._wrap_checks)
        self.rom_panel.bind("<Configure>", lambda e: self._wrap_values(self.details, e.width))
        self.left.bind("<Configure>", lambda e: self._wrap_values(self.result_details, e.width))

    def _build_hinge(self):
        tk, px = self.tk, self.px
        h = self.hinge
        h.grid_columnconfigure(1, weight=1)
        h.grid_rowconfigure(0, weight=1)
        self.track = tk.Canvas(h, height=px(16), bg=C["bezel"], highlightthickness=0, bd=0)
        self.track.configure(height=px(22))
        self.track.grid(row=0, column=1, sticky="ew", padx=px(44))
        self.track.bind("<Configure>", lambda e: self._draw_track())
        self.counter = self._label(h, "", "body_b", "ink1")      # texte dessine au centre de la charniere
        self.info_button = self._button(self.top, "Informations  F1", self.show_info)
        self.info_button.configure(highlightbackground=C["ground"], font=self.f["small"], padx=px(10), pady=px(3))
        self.info_button.place(relx=1.0, x=-px(12), y=px(10), anchor="ne")

    def _build_intro(self):
        self.intro = self.tk.Frame(self.left, bg=C["deep"])
        self._label(self.intro, "Ce que vous obtenez", "eyebrow", "ink3").pack(anchor="w")
        self._label(self.intro, "Une copie de votre jeu jouable sur un seul écran, dans le dossier de votre choix.",
                    "title", "ink1", wraplength=self.px(440)).pack(anchor="w", pady=(self.px(4), self.px(10)))
        for line in ("1. Déposez ou choisissez la ROM : elle est identifiée par son empreinte exacte.",
                     "2. Choisissez la sortie : chaque sortie indique ce qui est réellement démontré.",
                     "3. Choisissez le dossier, puis Convertir : 16 contrôles du moteur, rien n'est écrasé."):
            self._label(self.intro, line, "body", "ink2", wraplength=self.px(460)).pack(anchor="w", pady=self.px(2))

    def _build_destination(self):
        tk, px = self.tk, self.px
        self.dest = tk.Frame(self.left, bg=C["deep"])
        self.dest.grid_columnconfigure(0, weight=1)
        self._label(self.dest, "Votre copie convertie", "eyebrow", "ink3").grid(row=0, column=0, sticky="w")
        self._label(self.dest, "Dossier de destination", "small", "ink3").grid(row=1, column=0, sticky="w",
                                                                              pady=(px(4), 0))
        self.dir_label = self._label(self.dest, "Aucun dossier choisi", "body", "ink1", bg=C["panel"],
                                     padx=px(10), pady=px(6))
        self.dir_label.grid(row=2, column=0, sticky="ew")
        self.dir_button = self._button(self.dest, "Parcourir…", self.on_choose_dir)
        self.dir_button.grid(row=2, column=1, sticky="ew", padx=(px(8), 0))
        self._label(self.dest, "Nom du fichier produit", "small", "ink3").grid(row=3, column=0, sticky="w",
                                                                              pady=(px(4), 0))
        box = tk.Frame(self.dest, bg=C["panel"], highlightthickness=px(2), highlightbackground=C["panel"])
        box.grid(row=4, column=0, columnspan=2, sticky="ew")
        self.name_entry = self._entry(box, self.name_var)
        self.name_entry.configure(highlightthickness=0)
        self.name_entry.pack(fill="x", padx=px(8), pady=px(5))
        self.name_entry.bind("<FocusIn>", lambda e: box.configure(highlightbackground=C["signal"]))
        self.name_entry.bind("<FocusOut>", lambda e: box.configure(highlightbackground=C["panel"]))
        self.compat_label = self._label(self.dest, "", "small", "ink2", wraplength=px(460))
        self.compat_label.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        self.proof_label = self._label(self.out_panel, "", "small", "ink2", wraplength=px(460))
        self.proof_label.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        self.details_button = self._button(self.out_panel, "Détails de la sortie…", self.show_output_details)
        self.details_button.configure(font=self.f["small"], padx=px(10), pady=px(2))
        self.details_button.grid(row=3, column=0, sticky="w", pady=(px(4), 0))
        go = tk.Frame(self.dest, bg=C["deep"])
        go.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        self.start_button = self._button(go, "Convertir", self.on_start, primary=True, big=True)
        self.start_button.configure(pady=px(6))
        self.start_button.pack(side="left")
        self.ready_label = self._label(go, "", "small", "ink2", wraplength=px(300))
        self.ready_label.pack(side="left", padx=(px(14), 0))

    def _build_progress(self):
        px = self.px
        self.progress = self.tk.Frame(self.left, bg=C["deep"])
        self.progress_step = self._label(self.progress, "Conversion en cours", "eyebrow", "ink3")
        self.progress_step.pack(anchor="w")
        self.current_label = self._label(self.progress, "", "hero", "ink1", wraplength=px(460))
        self.current_label.pack(anchor="w", pady=(px(4), px(6)))
        self.progress_note = self._label(self.progress, "", "body", "ink2", wraplength=px(460))
        self.progress_note.pack(anchor="w", pady=(0, px(12)))
        self.cancel_button = self._button(self.progress, "Interrompre", self.on_cancel)
        self.cancel_button.pack(anchor="w")

    def _build_result(self):
        px = self.px
        self.result = self.tk.Frame(self.left, bg=C["deep"])
        self.result_title = self._label(self.result, "", "hero", "ink1", wraplength=px(460))
        self.result_title.pack(anchor="w")
        self.result_msg = self._label(self.result, "", "body", "ink2", wraplength=px(460))
        self.result_msg.pack(anchor="w", pady=(px(4), px(8)))
        self.result_details = self.tk.Frame(self.result, bg=C["deep"])
        self.result_details.pack(anchor="w", fill="x")
        buttons = self.tk.Frame(self.result, bg=C["deep"])
        buttons.pack(anchor="w", pady=(px(12), 0))
        self.open_dir_button = self._button(buttons, "Ouvrir le dossier", self.on_open_folder, primary=True, big=True)
        self.open_dir_button.configure(pady=px(6))
        self.open_dir_button.pack(side="left", padx=(0, px(10)))
        self.again_button = self._button(buttons, "Nouvelle conversion", self.on_again, big=True)
        self.again_button.configure(pady=px(6))
        self.again_button.pack(side="left")

    def _build_checks(self):
        px = self.px
        self._label(self.right, "Contrôles du moteur", "eyebrow", "ink3").grid(row=0, column=0, columnspan=2,
                                                                                sticky="w")
        self.checks_note = self._label(self.right, "Chaque ligne est un vrai contrôle ; rien n'est écrit avant eux.",
                                       "small", "ink3", wraplength=px(460))
        self.checks_note.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, px(8)))
        self.check_labels = []
        for index, ligne in enumerate(self.p.lignes()):
            label = self._label(self.right, "", "small", "ink3", wraplength=self.px(220))
            label.grid(row=2 + index % 8, column=index // 8, sticky="nw", padx=(0, px(12)), pady=0)
            self.check_labels.append(label)
        self.right.grid_columnconfigure(0, weight=1, uniform="c")
        self.right.grid_columnconfigure(1, weight=1, uniform="c")

    def _apply_density(self, compact, force=False):
        """Densite compacte : polices et marges reduites, petits textes inchanges. Appelee a chaque changement."""
        if compact == self.compact and not force:
            return
        self.compact = compact
        self._apply_font_sizes()
        px = self.px
        bezel = px(8 if compact else 14)
        self.pads = {"panel": (px(10), px(6)) if compact else (px(22), px(18)), "side": px(32 if compact else 44),
                     "drop": px(12 if compact else 22), "bottom": px(6 if compact else 14),
                     "details": (px(4), px(6)) if compact else (px(10), px(12))}
        self.top.grid_configure(padx=bezel, pady=(bezel, 0))
        self.bottom.grid_configure(padx=bezel, pady=(0, bezel))
        self.hinge.configure(height=px(34 if compact else 44))
        self.left.grid_configure(padx=(self.pads["side"], px(20)), pady=self.pads["bottom"])
        self.right.grid_configure(padx=(px(20), self.pads["side"]), pady=self.pads["bottom"])
        self.track.grid_configure(padx=self.pads["side"])
        self.details.pack_configure(pady=self.pads["details"])
        self._rows_key = None
        if not force:
            self.refresh()

    def close(self):
        """Ferme proprement : boucle de scrutation annulee, glisser-deposer rendu, fenetre detruite."""
        if self._after is not None:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        self.drop.disable()
        self.root.destroy()

    def _bind_keys(self):
        r = self.root
        r.bind_all("<Control-o>", lambda e: self.on_choose_rom())
        r.bind_all("<Control-O>", lambda e: self.on_choose_rom())
        r.bind_all("<Control-Return>", lambda e: self.on_start())
        r.bind_all("<Escape>", self._on_escape)
        r.bind_all("<F1>", lambda e: self.show_info())
        r.bind("<Configure>", self._on_resize)
        self.drop.enable(r, self.on_drop)

    # ------------------------------------------------------------------ actions
    def on_choose_rom(self):
        if self.controller.state == "EN_COURS":
            return
        path = self.filedialog.askopenfilename(title="Choisir une ROM Nintendo DS",
                                               filetypes=[("ROM Nintendo DS", "*.nds"), ("Tous les fichiers", "*.*")])
        if path:
            self.controller.choose_rom(path)

    def on_drop(self, paths):
        if self.controller.state == "EN_COURS" or not paths:
            return
        if len(paths) > 1:
            self.controller.log("Un seul fichier à la fois : le premier fichier déposé est utilisé.")
        self.controller.choose_rom(paths[0])

    def on_select_output(self, name):
        self.controller.select_output(name)

    def on_confirm(self):
        self.controller.set_confirmed(self.confirm_var.get())

    def on_choose_dir(self):
        path = self.filedialog.askdirectory(title="Choisir le dossier de destination", mustexist=True)
        if path:
            self.controller.set_directory(path)

    def _on_name(self, *_):
        if not self._updating:
            self.controller.set_filename(self.name_var.get())

    def on_start(self):
        if self.controller.can_start:
            self.controller.start()
        else:
            self.refresh()

    def on_cancel(self):
        self.controller.request_cancel()

    def _on_escape(self, _event=None):
        if getattr(self, "details_window", None) is not None:
            self.close_details()
        elif self.info_window is not None:
            self.close_info()
        elif self.controller.can_cancel:
            self.on_cancel()

    def on_open_folder(self):
        folder = self.p.dossier_resultat()
        if folder is not None and hasattr(os, "startfile"):
            try:
                os.startfile(str(folder))          # noqa: S606 - dossier choisi par l'utilisateur, jamais un fichier
            except OSError as exc:
                self.controller.log(f"Le dossier n'a pas pu être ouvert ({type(exc).__name__}).")

    def on_again(self):
        if self.controller.inspection is not None:
            self.controller.choose_rom(self.controller.inspection.path)
        else:
            self.on_choose_rom()

    def _tick(self):
        try:
            self.controller.poll()
        except Exception as exc:          # une mise a jour ratee ne doit jamais figer la fenetre
            self.controller.log(f"Erreur d'affichage ({type(exc).__name__}) : l'application continue.")
        finally:
            try:
                self._after = self.root.after(POLL_MS, self._tick)
            except Exception:                  # fenetre detruite : plus de scrutation
                self._after = None

    def _on_list_configure(self, _event=None):
        self.out_canvas.configure(scrollregion=self.out_canvas.bbox("all"))
        if self.out_scroll is not None:
            needed = self.out_list.winfo_reqheight() > self.out_canvas.winfo_height() > 1
            if needed and not self.out_scroll.winfo_ismapped():
                self.out_scroll.grid(row=1, column=1, sticky="ns")
            elif not needed and self.out_scroll.winfo_ismapped():
                self.out_scroll.grid_remove()

    def _on_wheel(self, event):
        if self.out_list.winfo_reqheight() > self.out_canvas.winfo_height():
            self.out_canvas.yview_scroll(int(-event.delta / 120), "units")

    def _on_resize(self, event):
        if event.widget is not self.root:
            return
        logical_h = event.height / self.scale
        if self.compact and logical_h > theme.COMPACT_BELOW + 10:
            self._apply_density(False)
        elif not self.compact and logical_h < theme.COMPACT_BELOW:
            self._apply_density(True)
        width = max(300, (event.width // 2) - self.px(120))
        for label in self.check_labels:
            label.configure(wraplength=max(self.px(160), width // 2 - self.px(16)))
        for widget in (self.game_label, self.file_label, self.refusal_label, self.compat_label, self.proof_label,
                       self.current_label, self.progress_note, self.result_title, self.result_msg, self.checks_note):
            widget.configure(wraplength=width)
        self._on_list_configure()
        self._fit_dir_label()

    def _fit_dir_label(self):
        """Chemin du dossier abrege au milieu pour tenir dans la largeur reelle du champ (jamais coupe au bord)."""
        c = self.controller
        if c.directory is None:
            return
        width = self.dir_label.winfo_width() - self.px(24)
        text = str(c.directory)
        if width <= 0:
            return
        font = self.f["body"]
        limit = len(text)
        while limit > 12 and font.measure(abreger_milieu(text, limit)) > width:
            limit -= 2
        self.dir_label.configure(text=abreger_milieu(text, limit))

    # ------------------------------------------------------------------ details de la sortie
    def show_output_details(self):
        d = self.p.details_sortie()
        if not d or getattr(self, "details_window", None) is not None:
            return
        tk, px = self.tk, self.px
        win = tk.Toplevel(self.root, bg=C["deep"])
        win.title("Détails de la sortie · 1Screen Convert")
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", self.close_details)
        body = tk.Frame(win, bg=C["deep"], padx=px(24), pady=px(20))
        body.pack(fill="both", expand=True)
        self._label(body, d["nom"], "title", "ink1").pack(anchor="w")
        status = self._label(body, d["statut"], "small", "signal_ink" if d["experimentale"] else "ink2",
                             bg=C["caution"] if d["experimentale"] else C["deep"])
        status.pack(anchor="w", pady=(px(4), px(8)))
        lines = 3 + sum(len(d[k]) for k in ("demontre", "limites", "validations"))
        frame = tk.Frame(body, bg=C["deep"])
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, width=78, height=min(26, lines * 2), wrap="word", bg=C["panel"], fg=C["ink2"], relief="flat",
                       font=self.f["small"], padx=px(10), pady=px(8), highlightthickness=px(2),
                       highlightbackground=C["panel"], highlightcolor=C["focus"], insertbackground=C["ink1"])
        text.tag_configure("titre", foreground=C["ink1"], font=self.f["body_b"], spacing1=px(6), spacing3=px(2))
        for title, key in (("Démontré", "demontre"), ("Limites", "limites"), ("Validations", "validations")):
            text.insert("end", title + "\n", "titre")
            for item in d[key] or ["—"]:
                text.insert("end", "· " + item + "\n")
        text.configure(state="disabled")
        if self.ttk is not None:
            bar = self.ttk.Scrollbar(frame, orient="vertical", command=text.yview, style="OSC.Vertical.TScrollbar")
            text.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        count = self._label(body, f"{len(d['demontre'])} point(s) démontré(s) · {len(d['limites'])} limite(s) · "
                                  f"{len(d['validations'])} validation(s)", "small", "ink3")
        count.pack(anchor="w", pady=(px(6), 0))
        self.details_text = text
        _dark_title_bar(win)
        close = self._button(body, "Fermer", self.close_details, primary=True)
        close.pack(anchor="e", pady=(px(12), 0))
        close.focus_set()
        self.details_window = win
        try:
            win.grab_set()
        except Exception:
            pass

    def close_details(self):
        win = getattr(self, "details_window", None)
        if win is not None:
            try:
                win.grab_release()
            except Exception:
                pass
            win.destroy()
            self.details_window = None

    # ------------------------------------------------------------------ informations
    def show_info(self):
        if self.info_window is not None:
            self.info_window.lift()
            return
        tk, px, info = self.tk, self.px, self.p.informations()
        win = tk.Toplevel(self.root, bg=C["deep"])
        win.title("Informations · 1Screen Convert")
        win.transient(self.root)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.close_info)
        body = tk.Frame(win, bg=C["deep"], padx=px(28), pady=px(24))
        body.pack(fill="both", expand=True)
        self._label(body, info["nom"], "hero", "ink1").pack(anchor="w")
        self._label(body, info["version"], "body", "ink2").pack(anchor="w")
        self._label(body, info["version_technique"], "mono", "ink3").pack(anchor="w", pady=(0, px(10)))
        for title, key in (("Compatibilité démontrée", "compatibilite"), ("Avertissements", "avertissements"),
                           ("Crédits et licences", "credits")):
            self._label(body, title, "eyebrow", "ink3").pack(anchor="w", pady=(px(10), px(2)))
            for line in info[key]:
                self._label(body, "· " + line, "small", "ink2", wraplength=px(560)).pack(anchor="w")
        self._label(body, "Licence : " + info["licence"], "small", "ink2").pack(anchor="w", pady=(px(10), 0))
        _dark_title_bar(win)
        close = self._button(body, "Fermer", self.close_info, primary=True)
        close.pack(anchor="e", pady=(px(16), 0))
        close.focus_set()
        self.info_window = win
        try:
            win.grab_set()
        except Exception:
            pass

    def close_info(self):
        if self.info_window is not None:
            try:
                self.info_window.grab_release()
            except Exception:
                pass
            self.info_window.destroy()
            self.info_window = None

    # ------------------------------------------------------------------ affichage
    def _draw_track(self):
        t = self.track
        t.delete("all")
        width, height = t.winfo_width(), t.winfo_height()
        if width < 4:
            return
        done, total = self.p.progression()
        failed = any(ligne.etat == "echec" for ligne in self.p.lignes())
        ch = self.controller.choice
        fill = C["caution"] if ch is not None and ch.experimental and self.p.ecran != "accueil" else C["signal"]
        gap = max(3, self.px(4))
        middle = self.px(150)                           # coupure centrale de la charniere : le compteur
        half = (width - middle) / 2
        lignes = self.p.lignes()
        active = next((i for i, ligne in enumerate(lignes) if ligne.etat == "en_cours"), None)
        t.create_text(width / 2, height / 2, text=f"{done} sur {total}", fill=C["ink1"], font=self.f["title"])
        for i, ligne in enumerate(lignes):              # 2 barillets de 8 crans : un cran par controle reel
            side, k = divmod(i, 8)
            start = side * (half + middle)
            x0 = int(start + half * k / 8) + (gap // 2 if k else 0)
            x1 = int(start + half * (k + 1) / 8) - gap // 2 - 1
            if ligne.etat == "ok":
                t.create_rectangle(x0, 1, x1, height - 2, fill=C["error"] if failed else fill, outline="")
            elif ligne.etat == "echec":
                t.create_rectangle(x0, 1, x1, height - 2, fill=C["error"], outline="")
            else:
                t.create_rectangle(x0, 1, x1, height - 2, fill=C["notch_empty"],
                                   outline=C["ink1"] if i == active else C["notch_line"], width=2 if i == active else 1)
                if i != active:
                    t.create_line(x0 + 2, 3, x1 - 1, 3, fill=C["notch_light"])          # biseau : cran grave

    def _set_rows(self, busy=False):
        sorties = self.p.sorties()
        key = (tuple((s.name, s.choisie) for s in sorties), busy, self.compact)
        if key == self._rows_key:                # rien n'a change : pas de reconstruction (fluidite pendant la conversion)
            return
        self._rows_key = key
        for row in self.rows:
            row.destroy()
        self.rows = []
        for index, s in enumerate(sorties):
            row = self.tk.Frame(self.out_list, bg=C["panel"] if s.choisie else C["ground"], takefocus=1,
                                highlightthickness=self.px(2), highlightcolor=C["focus"],
                                highlightbackground=C["select"] if s.choisie else C["ground"],
                                cursor="arrow" if busy else "hand2")
            row.grid_columnconfigure(1, weight=1)
            mark = "●" if s.choisie else "○"
            m = self._label(row, mark, "body", "ink1" if s.choisie else "ink3", bg=row["bg"])
            m.grid(row=0, column=0, padx=(self.px(10), self.px(8)), pady=self.px(5))
            name = self._label(row, s.libelle, "body_b" if s.choisie else "body",
                               "disabled_ink" if busy and not s.choisie else ("ink1" if s.choisie else "ink2"),
                               bg=row["bg"])
            name.grid(row=0, column=1, sticky="w")
            tag = s.statut_court + (" · par défaut" if s.par_defaut else "")
            if s.experimentale:
                t = self.tk.Label(row, text=" " + tag + " ", font=self.f["small"], bg=C["caution"],
                                  fg=C["signal_ink"])
            else:                                  # meme forme, contour dans la couleur des crans (revue 2)
                t = self.tk.Label(row, text=" " + tag + " ", font=self.f["small"], bg=row["bg"], fg=C["signal"],
                                  highlightthickness=1, highlightbackground=C["signal"])
            t.grid(row=0, column=2, sticky="e", padx=(self.px(8), self.px(10)))
            hover_targets = (row, m, name) + (() if s.experimentale else (t,))
            for w in (row, m, name, t):
                w.bind("<Button-1>", lambda e, n=s.name: self._choose_row(n))
                w.bind("<MouseWheel>", self._on_wheel)
            if not s.choisie and not busy:
                row.bind("<Enter>", lambda e, ws=hover_targets: [w.configure(bg=C["row_hover"]) for w in ws])
                row.bind("<Leave>", lambda e, ws=hover_targets: [w.configure(bg=C["ground"]) for w in ws])
            row.bind("<space>", lambda e, n=s.name: self._choose_row(n))
            row.bind("<Return>", lambda e, n=s.name: None if e.state & 0x4 else self._choose_row(n))   # Ctrl+Entree = Convertir
            row.bind("<Up>", lambda e, i=index: self._move_row(i - 1))
            row.bind("<Down>", lambda e, i=index: self._move_row(i + 1))
            row.pack(fill="x", pady=(0, self.px(3)))
            self.rows.append(row)
        self._row_names = [s.name for s in sorties]
        self.out_list.update_idletasks()
        row_h = self.rows[0].winfo_reqheight() + self.px(3) if self.rows else self.px(34)
        self.out_canvas.configure(height=row_h * min(max(len(self.rows), 1), 6), yscrollincrement=row_h)
        n = len(sorties)
        self.out_title.configure(text=f"Sortie · {n} proposée{'s' if n > 1 else ''}")
        self.out_panel.grid_rowconfigure(1, minsize=row_h * min(max(len(self.rows), 1), 2))
        self.out_panel.grid_rowconfigure(0, minsize=self.info_button.winfo_reqheight() + self.px(4))
        chosen = next((i for i, s in enumerate(sorties) if s.choisie), 0)
        self.root.after_idle(lambda: self._scroll_to_row(max(0, chosen - 1)))

    def _scroll_to_row(self, index):
        """Defile pour que la ligne `index` soit en haut de la liste visible (jamais une ligne coupee en haut)."""
        if not (0 <= index < len(self.rows)):
            return
        self.out_list.update_idletasks()
        self.out_canvas.yview_moveto(0.0)
        if self.out_list.winfo_height() > self.out_canvas.winfo_height():
            self.out_canvas.yview_scroll(index, "units")          # lignes entieres : jamais une pastille coupee

    def _choose_row(self, name):
        if self.controller.state == "EN_COURS":
            return
        index = self._row_names.index(name)
        if self.controller.choice is None or self.controller.choice.name != name:
            self.on_select_output(name)      # la sortie deja choisie n'est pas rechoisie : la confirmation reste
        if 0 <= index < len(self.rows):
            self.rows[index].focus_set()

    def _move_row(self, index):
        if 0 <= index < len(self.rows):
            self._choose_row(self._row_names[index])
            row = self.rows[index]
            self.out_canvas.update_idletasks()
            total = max(1, self.out_list.winfo_height())
            top = row.winfo_y() / total
            self.out_canvas.yview_moveto(max(0.0, top - 0.3))

    def _wrap_checks(self, event):
        for label in self.check_labels:
            label.configure(wraplength=max(self.px(140), event.width // 2 - self.px(18)))

    def _wrap_values(self, frame, width):
        """Les valeurs (empreintes, chemins) se replient dans la largeur reelle : rien n'est coupe au bord."""
        for child in frame.grid_slaves(column=1):
            child.configure(wraplength=max(self.px(160), width - self.px(130)))

    def _details(self, frame, rows, mono_keys=("SHA-256", "SHA-256 vérifié", "Profil vérifié", "Code")):
        if getattr(frame, "_rows", None) == rows:         # deja affiche : aucune reconstruction
            return
        frame._rows = list(rows)
        for child in frame.winfo_children():
            child.destroy()
        for r, (key, value) in enumerate(rows):
            self._label(frame, key, "small", "ink3").grid(row=r, column=0, sticky="nw", padx=(0, self.px(12)))
            v = self._label(frame, value, "mono" if key in mono_keys else "small", "ink2",
                            wraplength=max(self.px(240), self.root.winfo_width() // 2 - self.px(200)))
            v.grid(row=r, column=1, sticky="w")
        self._wrap_values(frame, frame.master.winfo_width() if frame.master.winfo_width() > 1 else self.px(460))

    def refresh(self):
        p, c = self.p, self.controller
        self._updating = True
        try:
            screen = p.ecran
            px = self.px
            # --- haut
            if screen == ACCUEIL:
                self.rom_panel.grid_remove()
                self.out_panel.grid_remove()
                self.drop_zone.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=self.pads["side"],
                                    pady=(self.info_button.winfo_reqheight() + px(16), self.pads["drop"]))
            else:
                self.drop_zone.grid_remove()
                self.rom_panel.grid(row=0, column=0, sticky="nsew", padx=(self.pads["side"], px(20)),
                                    pady=self.pads["panel"])
                self.game_label.configure(text=p.titre_jeu(), fg=C["ink1"] if p.rom_acceptee else C["error"])
                self.file_label.configure(text=p.fichier())
                self.status_label.configure(text=p.statut_rom())
                if p.statut_rom():
                    self.status_label.pack(anchor="w", pady=(0, px(2)), before=self.file_label)
                else:
                    self.status_label.pack_forget()
                self._details(self.details, p.details_rom())
                refus = p.refus()
                if refus and not p.rom_acceptee:
                    self.refusal_label.configure(text=refus)
                    self.refusal_label.pack(anchor="w", before=self.change_button, pady=(0, px(12)))
                else:
                    self.refusal_label.pack_forget()
                self.change_button.configure(text="Changer de ROM" if p.rom_acceptee else "Choisir une autre ROM")
                self.change_button._primary = not p.rom_acceptee
                if p.rom_acceptee:
                    self.known_panel.grid_remove()
                else:
                    self.known_panel.grid(row=0, column=1, sticky="nsew", padx=(px(20), self.pads["side"]),
                                          pady=self.pads["panel"])
                if p.rom_acceptee:
                    self.out_panel.grid(row=0, column=1, sticky="nsew", padx=(px(20), self.pads["side"]),
                                        pady=self.pads["panel"])
                    self._set_rows(busy=screen == CONVERSION)
                    self.compat_label.configure(text=p.compatibilite(),
                                                fg=C["caution"] if c.choice and c.choice.experimental else C["ink2"])
                    if p.confirmation_requise:
                        self.confirm.grid(row=6, column=0, columnspan=2, sticky="w", pady=(px(2), 0))
                    else:
                        self.confirm.grid_remove()
                    self.confirm_var.set(c.confirmed)
                    self.confirm.configure(text=("☑" if c.confirmed else "☐") +
                                           "  Je demande explicitement cette sortie expérimentale")
                else:
                    self.out_panel.grid_remove()
            busy = screen == CONVERSION
            self._style_button(self.change_button, not busy)
            self.confirm.configure(state="disabled" if busy else "normal")

            # --- bas, gauche
            for frame in (self.intro, self.dest, self.progress, self.result):
                frame.pack_forget()
            if screen == ACCUEIL or (screen == CONFIGURATION and not p.rom_acceptee):
                self.intro.pack(fill="both", expand=True)
            elif screen == CONFIGURATION:
                self.dest.pack(fill="both", expand=True)
                self.dir_label.configure(text=abreger_milieu(c.directory, 58) if c.directory else "Aucun dossier choisi",
                                         fg=C["ink1"] if c.directory else C["ink3"])
                self._fit_dir_label()
                if self.name_var.get() != (c.filename or ""):
                    self.name_var.set(c.filename or "")
                self.proof_label.configure(text=p.resume_sortie())
                ready, text = p.pret()
                self._style_button(self.start_button, ready)
                self.ready_label.configure(text=text if not ready else "Prêt. " + "Rien n'est écrit avant les 16 "
                                           "contrôles ; aucun fichier existant n'est écrasé.",
                                           fg=C["ink2"] if ready else C["caution"])
            elif screen == CONVERSION:
                self.progress.pack(fill="both", expand=True)
                done, total = p.progression()
                self.current_label.configure(text=f"Contrôle {min(done + 1, total)} : {p.controle_en_cours()}",
                                             font=self.f["hero"])
                self.progress_step.configure(text=f"{done} sur {total} réussis")
                note = ("Interruption demandée : elle prend effet au prochain contrôle ; rien ne sera publié."
                        if p.annulation_demandee() else
                        "La fenêtre reste utilisable. La transformation elle-même n'est pas interruptible\u00a0; "
                        "une interruption prend effet au contrôle suivant, sans rien publier.")
                self.progress_note.configure(text=note)
                self._style_button(self.cancel_button, p.annulation_possible and not p.annulation_demandee())
            else:
                self.result.pack(fill="both", expand=True)
                ok = p.reussite
                colour = C["caution"] if p.resultat_experimental else (C["ok"] if ok else C["error"])
                self.result_title.configure(text=p.resultat_titre(), fg=colour, font=self.f["hero"])
                self.result_msg.configure(text=p.resultat_message())
                self._details(self.result_details, p.resultat_details())
                if ok:
                    self.open_dir_button.pack(side="left", padx=(0, px(10)), before=self.again_button)
                else:
                    self.open_dir_button.pack_forget()

            # --- bas, droite : les 16 controles
            for label, ligne in zip(self.check_labels, p.lignes()):
                mark = {"ok": "✓", "echec": "✗", "en_cours": "›"}.get(ligne.etat, "·")
                ok_colour = "caution" if c.choice is not None and c.choice.experimental else "signal"
                colour = {"ok": ok_colour, "echec": "error", "en_cours": "ink1"}.get(ligne.etat, "ink3")
                label.configure(text=f"{mark}  {ligne.libelle.replace(' (non interruptible)', '')}", fg=C[colour],
                                font=self.f["body_b"] if ligne.etat == "en_cours" else self.f["small"])
            done, total = p.progression()
            self.counter.configure(text=f"{done} sur {total} contrôles")
            self.track.configure(height=self.px(22))
            self._draw_track()
            busy_state = "disabled" if busy else "normal"
            self.name_entry.configure(state=busy_state)
            self._style_button(self.dir_button, not busy)
            self._screen = screen
            self.info_button.lift()
        finally:
            self._updating = False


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


def _dpi_aware():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _dark_title_bar(root):
    """Barre de titre sombre (attribut DWM de Windows 10/11) ; sans effet ailleurs."""
    try:
        import ctypes
        root.update()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1)
        for attribute in (20, 19):                     # DWMWA_USE_IMMERSIVE_DARK_MODE (et valeur des anciens Windows 10)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4) == 0:
                break
    except Exception:
        pass


def _style_ttk(ttk, root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        return
    style.configure("OSC.Vertical.TScrollbar", background=C["line"], troughcolor=C["bezel"],
                    bordercolor=C["bezel"], arrowcolor=C["ink1"], lightcolor=C["line"], darkcolor=C["line"],
                    arrowsize=14)
    style.map("OSC.Vertical.TScrollbar", background=[("active", C["ink3"])])


def data_dir():
    from .paths import data_dir as _data_dir
    return _data_dir()


def main(controller: Controller | None = None) -> int:   # pragma: no cover - ouvre une vraie fenetre
    import tkinter
    from tkinter import filedialog, ttk
    from .paths import reports_dir
    from .prefs import Preferences
    _dpi_aware()
    controller = controller or Controller(prefs=Preferences(data_dir()), reports_root=reports_dir())
    root = tkinter.Tk()
    _style_ttk(ttk, root)
    view = ModernView(root, tkinter, filedialog, controller, ttk=ttk)
    _dark_title_bar(root)
    root.protocol("WM_DELETE_WINDOW", view.close)
    root.mainloop()
    return 0
