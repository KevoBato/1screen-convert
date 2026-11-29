"""La vue tkinter, construite sur un FAUX module graphique : aucune fenetre n'est jamais ouverte."""

import tkinter
from unittest import mock

from osc.app import controller as ctl
from osc.app import gui

from .support import AppCase, synthetic_registry


class FakeVar:
    def __init__(self, value=None):
        self.value, self.callbacks = value, []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for cb in self.callbacks:
            cb()

    def trace_add(self, _mode, cb):
        self.callbacks.append(cb)


class FakeWidget:
    def __init__(self, *args, **options):
        self.options = dict(options)
        self.items, self.text, self.selected, self.bindings = [], "", (), {}

    def grid(self, **_):
        return None

    def configure(self, **options):
        self.options.update(options)

    def bind(self, event, cb):
        self.bindings[event] = cb

    def delete(self, *_):
        self.items, self.text = [], ""

    def insert(self, _where, value):
        self.items.append(value)
        self.text += value

    def selection_set(self, index):
        self.selected = (index,)

    def curselection(self):
        return self.selected


class FakeTk:
    Text = Listbox = FakeWidget

    @staticmethod
    def BooleanVar(value=False):
        return FakeVar(value)

    @staticmethod
    def StringVar(value=""):
        return FakeVar(value)


class FakeTtk:
    LabelFrame = Button = Checkbutton = Label = Entry = FakeWidget


class FakeRoot:
    def __init__(self):
        self.titles, self.scheduled = [], []

    def title(self, text):
        self.titles.append(text)

    def after(self, ms, cb):
        self.scheduled.append((ms, cb))


class FakeDialogs:
    def __init__(self, rom=None, folder=None):
        self.rom, self.folder = rom, folder

    def askopenfilename(self, **_):
        return self.rom

    def askdirectory(self, **_):
        return self.folder


class View(AppCase):
    def build(self, **controller_kw):
        self.dialogs = FakeDialogs(str(self.rom), str(self.dest))
        controller = ctl.Controller(registry_factory=synthetic_registry, run_inline=True, include_synthetic=True,
                                    reports_root=self.reports, **controller_kw)
        with mock.patch.object(tkinter, "Tk", side_effect=AssertionError("fenetre interdite")):
            return gui.TkView(FakeRoot(), FakeTk, FakeTtk, self.dialogs, controller)

    def test_the_view_starts_empty_and_locked(self):
        view = self.build()
        self.assertEqual(view.root.titles, [gui.TITLE])
        self.assertEqual(view.start_button.options["state"], "disabled")
        self.assertEqual(view.cancel_button.options["state"], "disabled")
        self.assertEqual(view.confirm.options["state"], "disabled")
        self.assertIn("Aucune ROM", view.rom_text.text)
        self.assertEqual(len(view.steps.items), 16)
        self.assertEqual(view.root.scheduled[0][0], gui.POLL_MS)

    def test_the_whole_journey_through_the_widgets(self):
        view = self.build()
        view.on_choose_rom()
        self.assertIn("Fixture synthetique", view.rom_text.text)
        self.assertEqual(len(view.outputs.items), 3)
        self.assertEqual(view.confirm.options["state"], "normal")
        view.outputs.selected = (1,)
        view.on_select_output()
        self.assertEqual(view.controller.choice.name, "synth-beta")
        view.on_choose_dir()
        self.assertEqual(view.start_button.options["state"], "disabled")
        view.confirm_var.value = True
        view.on_confirm()
        self.assertEqual(view.start_button.options["state"], "normal")
        view.on_start()
        self.assertTrue(all(row.startswith("[OK]") for row in view.steps.items))
        self.assertIn("Termine", view.status.options["text"])
        self.assertIn("Termine", view.journal.text)
        self.assertOriginalsIntact()

    def test_typing_an_unsafe_name_disables_the_button(self):
        view = self.build()
        view.on_choose_rom()
        view.on_choose_dir()
        view.confirm_var.value = True
        view.on_confirm()
        view.name_var.set("../dehors.nds")
        self.assertEqual(view.controller.filename, "../dehors.nds")
        self.assertEqual(view.start_button.options["state"], "disabled")

    def test_a_cancelled_dialog_changes_nothing(self):
        view = self.build()
        view.filedialog = FakeDialogs(None, None)
        view.on_choose_rom()
        view.on_choose_dir()
        self.assertEqual(view.controller.state, "VIDE")
        self.assertIsNone(view.controller.directory)

    def test_the_poll_loop_reschedules_itself(self):
        view = self.build()
        _ms, tick = view.root.scheduled[0]
        tick()
        self.assertEqual(len(view.root.scheduled), 2)
