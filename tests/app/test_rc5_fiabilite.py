"""rc.5 « fiabilite » (retours Reddit, plan PLAN-CORRECTIFS-RC5) : detail des erreurs sans chemin, Annuler sur la voie
generique, SystemExit de l'amont, repli L+R apres un echec 1ScreenHGSS, code d'erreur dans le rapport communautaire.
Fixture synthetique et inspections construites a la main seulement, jamais une ROM."""

import queue
from unittest import mock

from osc import community, service
from osc.app import controller as ctl
from osc.app import romconvert_model
from osc.errors import EngineFailure, describe_exception, scrub_paths
from osc.universal import route

from .support import AppCase, sha, synthetic_registry


def generic_inspection(rom, sha256):
    outputs = tuple(service.OutputChoice(name, "EXPERIMENTAL", i == 0, True, False, (), (), ())
                    for i, name in enumerate((route.GENERIC_HGSS, route.UNIVERSAL_SWAP)))
    return service.Inspection(rom, True, "GENERIC_MATCH", service.explain("GENERIC_MATCH"), "TEST", "IPKS", "",
                              1, sha256, "TEST", None, outputs)


def failed(code, detail=""):
    return service.RunResult(False, "FAILED", code, "x", service.explain(code), None, "NONE", None, False, [], [],
                             None, [], detail)


class Details(AppCase):
    def test_paths_never_survive_in_the_detail(self):
        for text in (r"cannot open C:\Users\alice\Jeux\rom.nds", "cannot open D:/Perso/rom.nds",
                     "cannot open /home/alice/roms/rom.nds", r"share \\pc-alice\roms\x.nds"):
            with self.subTest(text=text):
                try:
                    raise OSError(text)
                except OSError as exc:
                    detail = describe_exception(exc)
                self.assertNotIn("alice", detail)
                self.assertNotIn("Perso", detail)
                self.assertIn("<chemin>", detail)
                self.assertIn("OSError", detail)
                self.assertIsNone(community.find_private(detail))

    def test_the_detail_keeps_type_message_and_last_frame(self):
        try:
            {}["cle"]
        except KeyError as exc:
            detail = describe_exception(exc)
        self.assertTrue(detail.startswith("KeyError: 'cle' (test_rc5_fiabilite.py:"), detail)
        self.assertIn("test_the_detail_keeps_type_message_and_last_frame", detail)

    def test_the_detail_is_bounded_and_printable(self):
        self.assertLessEqual(len(scrub_paths("x" * 5000)), 240)
        self.assertNotIn("\n", scrub_paths("a\nb\x00c"))


class GenericRun(AppCase):
    def run_generic(self, boom, output=route.UNIVERSAL_SWAP):
        insp = generic_inspection(self.rom, sha(self.rom))
        with mock.patch.object(service, "_convert_generic", side_effect=boom):
            return service.run(insp, output, self.dest, "sortie.nds", experimental_confirmed=True,
                               registry=synthetic_registry(), reports_root=self.reports)

    def test_cancel_on_the_generic_path_is_a_result_not_a_dead_thread(self):
        result = self.run_generic(service.Interrupted())
        self.assertEqual(result.code, "INTERRUPTED")
        self.assertEqual(self.nds_in_dest(), [])
        self.assertOriginalsIntact()

    def test_an_unexpected_error_keeps_its_detail_without_path(self):
        result = self.run_generic(ValueError(r"bad table in C:\Users\alice\rom.nds"))
        self.assertEqual(result.code, "UNEXPECTED_ERROR")
        self.assertIn("ValueError: bad table in <chemin>", result.detail)
        self.assertNotIn("alice", result.detail + result.message)
        self.assertIsNotNone(result.report_path)
        self.assertIn("ValueError", result.report_path.read_text(encoding="utf-8"))

    def test_a_system_exit_from_upstream_is_caught(self):
        result = self.run_generic(SystemExit("refus de l'amont"))
        self.assertEqual(result.code, "UNEXPECTED_ERROR")
        self.assertIn("SystemExit", result.detail)

    def test_a_successful_run_has_no_detail(self):
        self.assertEqual(failed("INTERRUPTED").detail, "")


class UpstreamSystemExit(AppCase):
    def test_route_turns_systemexit_into_generic_hgss_failed(self):
        class Rom:
            @staticmethod
            def patch(data, log, auto_battle):
                raise SystemExit("ARM9 introuvable")
        from osc.adapters import hgss_1screen
        with mock.patch.object(hgss_1screen, "_load", return_value=(None, Rom, None, None)):
            with self.assertRaises(EngineFailure) as caught:
                route.convert(b"\0" * 0x200, route.GENERIC_HGSS)
        self.assertEqual(caught.exception.code, "GENERIC_HGSS_FAILED")
        self.assertIn("SystemExit: ARM9 introuvable", caught.exception.details["detail"])


class Worker(AppCase):
    def test_a_keyboard_interrupt_escaping_run_still_ends_the_conversion(self):
        c = ctl.Controller(registry_factory=synthetic_registry, run_inline=True, include_synthetic=True)
        c.events = queue.Queue()
        with mock.patch.object(service, "run", side_effect=service.Interrupted()):
            c._work((), {})
        kind, result = c.events.get_nowait()
        self.assertEqual((kind, result.code), ("fin", "INTERRUPTED"))


class Fallback(AppCase):
    def controller_after_failure(self, code="GENERIC_HGSS_FAILED"):
        c = ctl.Controller(registry_factory=synthetic_registry, run_inline=True, include_synthetic=True,
                           reports_root=self.reports)
        c.inspection = generic_inspection(self.rom, sha(self.rom))
        c.state = "ROM_OK"
        c.select_output(route.GENERIC_HGSS)
        c.set_directory(self.dest)
        c.state, c.result = "ECHEC", failed(code, "SystemExit: ARM9 introuvable (rom.py:1 patch)")
        return c

    def test_the_failure_screen_offers_the_lr_swap_in_one_click(self):
        m = romconvert_model.build(self.controller_after_failure())
        self.assertEqual(m.primary[:3], ("Convert with L+R swap", "fallback_swap", True))
        self.assertIn("SystemExit: ARM9 introuvable", m.problem)

    def test_other_failures_keep_try_again(self):
        m = romconvert_model.build(self.controller_after_failure("UNEXPECTED_ERROR"))
        self.assertEqual(m.primary[1], "again")

    def test_the_fallback_converts_the_same_rom_with_lr_swap(self):
        c = self.controller_after_failure()
        calls = []

        def fake_run(inspection, output, directory, name, **kw):
            calls.append((output, name, kw["experimental_confirmed"]))
            return failed("INTERRUPTED")
        with mock.patch.object(service, "run", fake_run):
            self.assertTrue(c.fallback_swap())
        self.assertEqual(calls[0][0], route.UNIVERSAL_SWAP)
        self.assertTrue(calls[0][1].endswith("-lr-swap.nds"))
        self.assertTrue(calls[0][2])


class CommunityReport(AppCase):
    def test_a_failed_conversion_puts_its_code_and_detail_in_the_report(self):
        insp = generic_inspection(self.rom, sha(self.rom))
        entry = community.draft_report(insp, failed("GENERIC_HGSS_FAILED", "SystemExit: ARM9 introuvable"), "2.1.0")
        self.assertEqual(entry["bugs"], ["Conversion error GENERIC_HGSS_FAILED: SystemExit: ARM9 introuvable"])
        text = community.issue_text(entry)
        self.assertIn("- Bugs seen: Conversion error GENERIC_HGSS_FAILED", text)

    def test_a_private_looking_detail_is_dropped(self):
        entry = community.draft_report(None, failed("UNEXPECTED_ERROR", r"C:\Users\alice"), "2.1.0")
        self.assertEqual(entry["bugs"], [])
