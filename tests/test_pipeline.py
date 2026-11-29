import os
import pathlib
import tempfile
import threading
import unittest
from unittest import mock

from osc import adapters, pipeline
from osc.errors import EngineFailure, Refusal
from tests.fixtures import (FakeAdapter, make_profile, make_registry, make_rom,
                            patched_arm9, sha256)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.root = self.tmp / "out"
        self.root.mkdir()
        self.rom = make_rom()
        self.out = make_rom(arm9=b"\x77" * 0x1000, title=b"FAKE OUT")
        self.input = self.tmp / "in.nds"
        self.input.write_bytes(self.rom)
        self.target = self.root / "sortie.nds"
        self.adapter = FakeAdapter(self.out, log=("ok",))
        adapters.register("fake", lambda: self.adapter)
        self.addCleanup(adapters.unregister, "fake")
        self.registry = make_registry(make_profile(self.rom, self.out))

    def job(self, target=None, source=None):
        return pipeline.Conversion(source or self.input, target or self.target)

    def run_job(self, job=None, registry=None):
        job = job or self.job()
        pipeline.convert(job, registry or self.registry, output_root=self.root)
        return job

    def assert_refused(self, code, **kw):
        with self.assertRaises(Refusal) as caught:
            self.run_job(**kw)
        self.assertEqual(caught.exception.code, code)

    def assert_failed(self, code, **kw):
        with self.assertRaises(EngineFailure) as caught:
            self.run_job(**kw)
        self.assertEqual(caught.exception.code, code)

    def assert_nothing_written(self):
        self.assertEqual(list(self.root.iterdir()), [])


class Success(Base):
    def test_output_written_and_input_untouched(self):
        before = self.input.stat().st_mtime_ns
        job = self.run_job()
        self.assertEqual(self.target.read_bytes(), self.out)
        self.assertEqual(self.input.read_bytes(), self.rom)
        self.assertEqual(self.input.stat().st_mtime_ns, before)
        self.assertTrue(all(c["ok"] for c in job.checks))
        self.assertIn("input_unchanged", [c["check"] for c in job.checks])
        self.assertEqual(job.output_state, pipeline.OUTPUT_PUBLISHED)

    def test_every_output_check_is_traced(self):
        names = [c["check"] for c in self.run_job().checks]
        for name in ("output_size", "output_sha256", "output_staged",
                     "input_unchanged_before_publication", "output_on_disk"):
            self.assertIn(name, names)

    def test_no_temporary_file_left(self):
        self.run_job()
        self.assertEqual([p.name for p in self.root.iterdir()], ["sortie.nds"])

    def test_two_runs_with_distinct_outputs_are_identical(self):
        first, second = self.root / "a.nds", self.root / "b.nds"
        self.run_job(self.job(first))
        self.run_job(self.job(second))
        self.assertEqual(sha256(first.read_bytes()), sha256(second.read_bytes()))

    def test_output_subfolder_is_created(self):
        target = self.root / "lot" / "x.nds"
        self.run_job(self.job(target))
        self.assertTrue(target.is_file())


class OutputGuards(Base):
    def test_existing_output_is_never_overwritten(self):
        self.target.write_bytes(b"precieux")
        self.assert_refused("OUTPUT_EXISTS")
        self.assertEqual(self.target.read_bytes(), b"precieux")
        self.assertEqual(self.adapter.calls, 0)

    def test_output_appearing_during_conversion_is_kept(self):
        self.adapter.on_convert = lambda: self.target.write_bytes(b"concurrent")
        self.assert_refused("OUTPUT_EXISTS")
        self.assertEqual(self.target.read_bytes(), b"concurrent")
        self.assertEqual([p.name for p in self.root.iterdir()], ["sortie.nds"])

    def test_output_equal_to_input(self):
        inside = self.root / "in.nds"
        inside.write_bytes(self.rom)
        self.assert_refused("OUTPUT_IS_INPUT", job=self.job(inside, inside))
        self.assertEqual(inside.read_bytes(), self.rom)

    def test_output_outside_root(self):
        self.assert_refused("OUTPUT_OUTSIDE_ROOT", job=self.job(self.tmp / "ailleurs.nds"))

    def test_output_escaping_root_with_dots(self):
        self.assert_refused("OUTPUT_OUTSIDE_ROOT",
                            job=self.job(self.root / ".." / "ailleurs.nds"))

    def test_output_bad_extension(self):
        self.assert_refused("OUTPUT_BAD_NAME", job=self.job(self.root / "x.sav"))


class InputGuards(Base):
    def test_unknown_dump_never_reaches_adapter(self):
        other = self.tmp / "other.nds"
        other.write_bytes(make_rom(title=b"OTHER"))
        self.assert_refused("ROM_UNKNOWN", job=self.job(source=other))
        self.assertEqual(self.adapter.calls, 0)
        self.assert_nothing_written()

    def test_already_patched_never_reaches_adapter(self):
        patched = self.tmp / "patched.nds"
        patched.write_bytes(make_rom(arm9=patched_arm9()))
        self.assert_refused("ROM_ALREADY_PATCHED", job=self.job(source=patched))
        self.assertEqual(self.adapter.calls, 0)

    def test_own_output_fed_back_is_refused(self):
        again = self.tmp / "again.nds"
        again.write_bytes(self.out)
        self.assert_refused("ROM_ALREADY_PATCHED", job=self.job(source=again))

    def test_missing_input(self):
        self.assert_refused("INPUT_NOT_FOUND", job=self.job(source=self.tmp / "absent.nds"))

    def test_garbage_input(self):
        garbage = self.tmp / "g.nds"
        garbage.write_bytes(b"pas une rom")
        self.assert_refused("NOT_A_ROM", job=self.job(source=garbage))

    def test_truncated_input(self):
        cut = self.tmp / "cut.nds"
        cut.write_bytes(self.rom[:-16])
        self.assert_refused("ROM_INVALID", job=self.job(source=cut))

    def test_unknown_adapter(self):
        registry = make_registry(make_profile(self.rom, self.out, adapter="absent"))
        self.assert_refused("ADAPTER_UNKNOWN", registry=registry)


class OutputVerification(Base):
    def test_wrong_output_hash_publishes_nothing(self):
        self.adapter.output = make_rom(arm9=b"\x78" * 0x1000, title=b"FAKE OUT")
        with self.assertRaises(EngineFailure) as caught:
            self.run_job()
        self.assertEqual(caught.exception.code, "OUTPUT_MISMATCH")
        self.assertEqual(caught.exception.details["expected"], sha256(self.out))
        self.assert_nothing_written()

    def test_wrong_output_size(self):
        self.adapter.output = make_rom(padding=0x3000, arm9=b"\x77" * 0x1000)
        self.assert_failed("OUTPUT_MISMATCH")
        self.assert_nothing_written()

    def test_unchanged_output(self):
        self.adapter.output = self.rom
        self.assert_failed("OUTPUT_UNCHANGED")
        self.assert_nothing_written()

    def test_invalid_output(self):
        self.adapter.output = b"x" * 0x400
        self.assert_failed("OUTPUT_INVALID")
        self.assert_nothing_written()

    def test_game_code_change(self):
        self.adapter.output = make_rom(code=b"IPGF", arm9=b"\x77" * 0x1000)
        self.assert_failed("OUTPUT_INVALID")

    def test_degraded_build_refused(self):
        self.adapter.degradations = ("labels",)
        self.assert_failed("BUILD_DEGRADED")
        self.assert_nothing_written()

    def test_degradation_allowed_by_profile(self):
        self.adapter.degradations = ("labels",)
        registry = make_registry(make_profile(self.rom, self.out, allowed=("labels",)))
        job = self.run_job(registry=registry)
        self.assertEqual(job.degradations, ("labels",))

    def test_input_changed_before_publication(self):
        self.adapter.on_convert = lambda: self.input.write_bytes(self.rom + b"x")
        self.assert_failed("INPUT_CHANGED")
        self.assert_nothing_written()

    def test_failed_write_leaves_no_temporary_file(self):
        error = OSError(28, "Plus de place", r"C:\Users\quelquun\secret.nds")
        with mock.patch("osc.pipeline.os.fsync", side_effect=error):
            with self.assertRaises(EngineFailure) as caught:
                self.run_job()
        self.assertEqual(caught.exception.code, "IO_ERROR")
        self.assertNotIn("secret", caught.exception.message)
        self.assert_nothing_written()

    def test_staged_file_differing_from_verified_bytes_is_not_published(self):
        real = pipeline._sha256
        def corrupted(path):
            return "0" * 64 if path.name.endswith(".tmp") else real(path)
        job = self.job()
        with mock.patch("osc.pipeline._sha256", corrupted):
            with self.assertRaises(EngineFailure) as caught:
                self.run_job(job)
        self.assertEqual(caught.exception.code, "OUTPUT_WRITE_MISMATCH")
        self.assertEqual(job.output_state, pipeline.OUTPUT_NONE)
        self.assert_nothing_written()

    def test_unexpected_adapter_error_is_contained(self):
        def boom():
            raise RuntimeError(r"C:\Users\quelquun\secret")
        self.adapter.on_convert = boom
        with self.assertRaises(EngineFailure) as caught:
            self.run_job()
        self.assertEqual(caught.exception.code, "UNEXPECTED_ERROR")
        self.assertNotIn("secret", caught.exception.message)
        self.assert_nothing_written()


class PathCollisions(Base):
    def test_folder_with_the_output_name(self):
        self.target.mkdir()
        self.assert_refused("OUTPUT_EXISTS")
        self.assertTrue(self.target.is_dir())
        self.assertEqual(self.adapter.calls, 0)

    def test_file_in_place_of_a_parent_folder(self):
        blocker = self.root / "lot"
        blocker.write_bytes(b"precieux")
        self.assert_refused("OUTPUT_BAD_PATH", job=self.job(blocker / "x.nds"))
        self.assertEqual(blocker.read_bytes(), b"precieux")
        self.assertEqual(self.adapter.calls, 0)

    def test_folder_that_cannot_be_created(self):
        with mock.patch("pathlib.Path.mkdir", side_effect=PermissionError(13, "Acces refuse")):
            with self.assertRaises(EngineFailure) as caught:
                self.run_job(self.job(self.root / "lot" / "x.nds"))
        self.assertEqual(caught.exception.code, "IO_ERROR")

    def test_two_conversions_racing_for_one_name(self):
        barrier = threading.Barrier(2, timeout=10)
        self.adapter.on_convert = barrier.wait
        results = []

        def attempt():
            try:
                self.run_job()
            except Refusal as refusal:
                results.append(refusal.code)
            else:
                results.append("CONVERTED")

        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["CONVERTED", "OUTPUT_EXISTS"])
        self.assertEqual([p.name for p in self.root.iterdir()], ["sortie.nds"])
        self.assertEqual(self.target.read_bytes(), self.out)


class LateFailures(Base):
    """Apres la publication : la sortie de cette conversion part, et rien d'autre."""

    def after_publication(self, action):
        real = pipeline.publish

        def wrapped(*args):
            stamp = real(*args)
            action()
            return stamp
        patcher = mock.patch("osc.pipeline.publish", wrapped)
        patcher.start()
        self.addCleanup(patcher.stop)

    def on_final_hash(self, action):
        real = pipeline._sha256

        def wrapped(path):
            return action() if path.name == self.target.name else real(path)
        patcher = mock.patch("osc.pipeline._sha256", wrapped)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_failing(self, code):
        job = self.job()
        with self.assertRaises(EngineFailure) as caught:
            self.run_job(job)
        self.assertEqual(caught.exception.code, code)
        return job

    def replace_output(self, content=b"fichier d'un autre processus"):
        self.target.unlink()
        self.target.write_bytes(content)

    def assert_no_leftover(self):
        self.assertEqual([p.name for p in self.root.iterdir()
                          if p.name.startswith(".")], [])

    def test_write_mismatch_removes_our_output(self):
        self.on_final_hash(lambda: "0" * 64)
        job = self.run_failing("OUTPUT_WRITE_MISMATCH")
        self.assertEqual(job.output_state, pipeline.OUTPUT_REMOVED)
        self.assert_nothing_written()

    def test_input_changed_after_publication_removes_our_output(self):
        self.after_publication(lambda: self.input.write_bytes(self.rom + b"x"))
        job = self.run_failing("INPUT_CHANGED")
        self.assertEqual(job.output_state, pipeline.OUTPUT_REMOVED)
        self.assert_nothing_written()

    def test_os_error_after_publication_removes_our_output(self):
        def fail():
            raise PermissionError(13, "Acces refuse", "chemin-prive")
        self.on_final_hash(fail)
        job = self.run_failing("IO_ERROR")
        self.assertEqual(job.output_state, pipeline.OUTPUT_REMOVED)
        self.assert_nothing_written()

    def test_unexpected_error_after_publication_removes_our_output(self):
        def fail():
            raise ValueError("chemin-prive")
        self.on_final_hash(fail)
        job = self.run_failing("UNEXPECTED_ERROR")
        self.assertEqual(job.output_state, pipeline.OUTPUT_REMOVED)
        self.assert_nothing_written()

    def test_interruption_after_publication_removes_our_output(self):
        def interrupt():
            raise KeyboardInterrupt
        self.on_final_hash(interrupt)
        job = self.run_failing("INTERRUPTED")
        self.assertEqual(job.output_state, pipeline.OUTPUT_REMOVED)
        self.assert_nothing_written()

    def test_failure_keeps_the_input_and_the_other_outputs(self):
        other = self.root / "precedente.nds"
        other.write_bytes(b"precieux")
        self.on_final_hash(lambda: "0" * 64)
        self.run_failing("OUTPUT_WRITE_MISMATCH")
        self.assertEqual(self.input.read_bytes(), self.rom)
        self.assertEqual([p.name for p in self.root.iterdir()], ["precedente.nds"])
        self.assertEqual(other.read_bytes(), b"precieux")

    def test_file_replaced_by_another_process_is_never_removed(self):
        self.after_publication(self.replace_output)
        job = self.run_failing("OUTPUT_WRITE_MISMATCH")
        self.assertEqual(job.output_state, pipeline.OUTPUT_FOREIGN)
        self.assertEqual(self.target.read_bytes(), b"fichier d'un autre processus")
        self.assert_no_leftover()

    def test_file_rewritten_in_place_is_never_removed(self):
        self.after_publication(lambda: self.target.write_bytes(b"reecrit par un tiers"))
        job = self.run_failing("OUTPUT_WRITE_MISMATCH")
        self.assertEqual(job.output_state, pipeline.OUTPUT_FOREIGN)
        self.assertEqual(self.target.read_bytes(), b"reecrit par un tiers")

    def test_swap_during_the_rollback_is_put_back(self):
        real = pipeline._stamp
        swapped = []

        def stale_first_look(path):
            stamp = real(path)
            if path == job.output_path and not swapped:
                swapped.append(True)
                self.replace_output()
            return stamp
        job = self.job()
        self.on_final_hash(lambda: "0" * 64)
        with mock.patch("osc.pipeline._stamp", stale_first_look):
            with self.assertRaises(EngineFailure):
                self.run_job(job)
        self.assertEqual(job.output_state, pipeline.OUTPUT_FOREIGN)
        self.assertEqual(self.target.read_bytes(), b"fichier d'un autre processus")
        self.assert_no_leftover()

    def test_output_already_gone(self):
        self.after_publication(self.target.unlink)
        job = self.job()
        with self.assertRaises(EngineFailure) as caught:
            self.run_job(job)
        self.assertEqual(caught.exception.code, "IO_ERROR")
        self.assertEqual(job.output_state, pipeline.OUTPUT_GONE)

    def test_rollback_that_cannot_proceed_is_declared(self):
        real = os.rename

        def locked(source, target):
            if str(target).endswith(".retract"):
                raise PermissionError(13, "Fichier verrouille")
            real(source, target)
        self.on_final_hash(lambda: "0" * 64)
        job = self.job()
        with mock.patch("osc.pipeline.os.rename", locked):
            with self.assertRaises(EngineFailure):
                self.run_job(job)
        self.assertEqual(job.output_state, pipeline.OUTPUT_STUCK)
        self.assertTrue(self.target.exists())

    def test_withdraw_only_acts_on_a_publication(self):
        self.target.write_bytes(b"precieux")
        job = self.job()
        pipeline.withdraw(job)
        self.assertEqual(self.target.read_bytes(), b"precieux")
        self.assertEqual(job.output_state, pipeline.OUTPUT_NONE)

    def test_withdraw_twice_does_nothing_more(self):
        job = self.run_job()
        pipeline.withdraw(job)
        self.assertEqual(job.output_state, pipeline.OUTPUT_REMOVED)
        self.target.write_bytes(b"nouveau venu")
        pipeline.withdraw(job)
        self.assertEqual(self.target.read_bytes(), b"nouveau venu")


class Inspect(Base):
    def test_inspect_does_not_convert(self):
        identity, decision = pipeline.inspect_rom(self.input, self.registry)
        self.assertTrue(decision.convertible)
        self.assertEqual(identity.sha256, sha256(self.rom))
        self.assertEqual(self.adapter.calls, 0)
