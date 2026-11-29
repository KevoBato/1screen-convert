# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Vue tkinter de 1Screen Convert : affichage seul. Toute la logique est dans `controller.Controller`.

`TkView` recoit le module graphique en parametre : les tests lui passent un faux module et
aucune fenetre n'est jamais ouverte par eux. `main()` est le seul endroit qui cree une vraie fenetre ;
il n'est appele que par le lanceur, a la demande de l'utilisateur.

MACRO-04 : la boucle de scrutation se replanifie toujours, meme si une mise a jour echoue (defaut G : elle
s'arretait et la fenetre restait figee sur « Conversion en cours ») ; la version figure dans le titre ;
preferences et rapports vont dans le dossier de donnees de l'application (`paths`).
"""

from __future__ import annotations

from . import version_line
from .controller import Controller

TITLE = f"1Screen Convert - conversion mono-ecran (prototype) - {version_line()}"
POLL_MS = 100


class TkView:
    def __init__(self, root, tk, ttk, filedialog, controller: Controller | None = None):
        self.root, self.tk, self.ttk, self.filedialog = root, tk, ttk, filedialog
        self.controller = controller or Controller()
        self.controller.view = self
        self._updating = False
        root.title(TITLE)
        self.confirm_var = tk.BooleanVar(value=False)
        self.name_var = tk.StringVar(value="")
        self.name_var.trace_add("write", self._on_name)
        self._build()
        self.refresh()
        root.after(POLL_MS, self._tick)

    # ------------------------------------------------------------------ construction
    def _build(self):
        tk, ttk = self.tk, self.ttk
        f1 = ttk.LabelFrame(self.root, text="1. ROM personnelle (.nds)")
        f1.grid(row=0, column=0, sticky="nsew", padx=6, pady=4)
        self.rom_button = ttk.Button(f1, text="Choisir une ROM...", command=self.on_choose_rom)
        self.rom_button.grid(row=0, column=0, sticky="w")
        self.rom_text = tk.Text(f1, height=6, width=80, state="disabled")
        self.rom_text.grid(row=1, column=0, sticky="nsew")

        f2 = ttk.LabelFrame(self.root, text="2. Sortie et limites")
        f2.grid(row=1, column=0, sticky="nsew", padx=6, pady=4)
        self.outputs = tk.Listbox(f2, height=6, width=60, exportselection=False)
        self.outputs.grid(row=0, column=0, sticky="nsew")
        self.outputs.bind("<<ListboxSelect>>", self.on_select_output)
        self.limits_text = tk.Text(f2, height=8, width=80, state="disabled", wrap="word")
        self.limits_text.grid(row=1, column=0, sticky="nsew")
        self.confirm = ttk.Checkbutton(f2, text="Je demande explicitement cette sortie experimentale",
                                       variable=self.confirm_var, command=self.on_confirm)
        self.confirm.grid(row=2, column=0, sticky="w")

        f3 = ttk.LabelFrame(self.root, text="3. Destination")
        f3.grid(row=2, column=0, sticky="nsew", padx=6, pady=4)
        self.dir_button = ttk.Button(f3, text="Choisir le dossier...", command=self.on_choose_dir)
        self.dir_button.grid(row=0, column=0, sticky="w")
        self.dir_label = ttk.Label(f3, text="Aucun dossier choisi")
        self.dir_label.grid(row=0, column=1, sticky="w")
        ttk.Label(f3, text="Nom du fichier :").grid(row=1, column=0, sticky="w")
        self.name_entry = ttk.Entry(f3, textvariable=self.name_var, width=60)
        self.name_entry.grid(row=1, column=1, sticky="we")

        f4 = ttk.LabelFrame(self.root, text="4. Conversion")
        f4.grid(row=3, column=0, sticky="nsew", padx=6, pady=4)
        self.start_button = ttk.Button(f4, text="Convertir", command=self.on_start)
        self.start_button.grid(row=0, column=0, sticky="w")
        self.cancel_button = ttk.Button(f4, text="Interrompre", command=self.on_cancel)
        self.cancel_button.grid(row=0, column=1, sticky="w")
        self.status = ttk.Label(f4, text="")
        self.status.grid(row=0, column=2, sticky="w")
        self.steps = tk.Listbox(f4, height=16, width=60)
        self.steps.grid(row=1, column=0, columnspan=3, sticky="nsew")

        f5 = ttk.LabelFrame(self.root, text="Journal de diagnostic")
        f5.grid(row=0, column=1, rowspan=4, sticky="nsew", padx=6, pady=4)
        self.journal = tk.Text(f5, height=40, width=70, state="disabled", wrap="word")
        self.journal.grid(row=0, column=0, sticky="nsew")

    # ------------------------------------------------------------------ actions
    def on_choose_rom(self):
        path = self.filedialog.askopenfilename(title="Choisir une ROM Nintendo DS",
                                               filetypes=[("ROM Nintendo DS", "*.nds")])
        if path:
            self.controller.choose_rom(path)

    def on_select_output(self, _event=None):
        if self._updating:
            return
        selection = self.outputs.curselection()
        rows = self.controller.output_rows()
        if selection and selection[0] < len(rows):
            self.controller.select_output(rows[selection[0]][0])

    def on_confirm(self):
        self.controller.set_confirmed(self.confirm_var.get())

    def on_choose_dir(self):
        path = self.filedialog.askdirectory(title="Choisir le dossier de destination", mustexist=True)
        if path:
            self.controller.set_directory(path)

    def _on_name(self, *_args):
        if not self._updating:
            self.controller.set_filename(self.name_var.get())

    def on_start(self):
        self.controller.start()

    def on_cancel(self):
        self.controller.request_cancel()

    def _tick(self):
        try:
            self.controller.poll()
        except Exception as exc:          # une mise a jour ratee ne doit jamais figer la fenetre
            self.controller.log(f"Erreur d'affichage ({type(exc).__name__}) : l'application continue.")
        finally:
            self.root.after(POLL_MS, self._tick)

    # ------------------------------------------------------------------ affichage
    def _set_text(self, widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", text)
        widget.configure(state="disabled")

    def refresh(self):
        c = self.controller
        self._updating = True
        try:
            self._set_text(self.rom_text, "\n".join(c.rom_lines()))
            self.outputs.delete(0, "end")
            rows = c.output_rows()
            for index, (name, label) in enumerate(rows):
                self.outputs.insert("end", label)
                if c.choice is not None and name == c.choice.name:
                    self.outputs.selection_set(index)
            self._set_text(self.limits_text, c.limitation_text())
            self.confirm_var.set(c.confirmed)
            self.confirm.configure(state="normal" if c.needs_confirmation and c.state != "EN_COURS"
                                   else "disabled")
            self.dir_label.configure(text=str(c.directory) if c.directory else "Aucun dossier choisi")
            if self.name_var.get() != (c.filename or ""):
                self.name_var.set(c.filename or "")
            self.start_button.configure(state="normal" if c.can_start else "disabled")
            self.cancel_button.configure(state="normal" if c.can_cancel else "disabled")
            busy = "disabled" if c.state == "EN_COURS" else "normal"
            for widget in (self.rom_button, self.dir_button, self.name_entry):
                widget.configure(state=busy)
            self.status.configure(text=c.status_text())
            self.steps.delete(0, "end")
            for row in c.step_rows():
                self.steps.insert("end", row)
            self._set_text(self.journal, "\n".join(c.journal[-400:]))
        finally:
            self._updating = False


def data_dir():
    from .paths import data_dir as _data_dir
    return _data_dir()


def main(controller: Controller | None = None) -> int:   # pragma: no cover - ouvre une vraie fenetre
    import tkinter
    from tkinter import filedialog, ttk
    from .paths import reports_dir
    from .prefs import Preferences
    controller = controller or Controller(prefs=Preferences(data_dir()), reports_root=reports_dir())
    root = tkinter.Tk()
    TkView(root, tkinter, ttk, filedialog, controller)
    root.mainloop()
    return 0
