"""Second adaptateur, synthetique : reconnaissance, selection, isolation, refus, atomicite.

Les 10 detections de la phase 7 de MACRO-02 sont signalees par [D1] a [D10]. Aucun jeu n'est implique.
"""

import dataclasses
import hashlib
import json
from unittest import mock

from osc import adapters, pipeline, registry as reg, report
from osc.adapters import AdapterOutput, synthetic_demo as synth
from osc.adapters.spec import StageTrace
from osc.errors import EngineFailure, Refusal, RegistryError
from osc.identify import describe
from osc.registry import Registry

from .support import FIXTURE_SHA, OUTPUTS, PROFILES, SyntheticCase


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Recognition(SyntheticCase):
    def test_the_fixture_is_what_its_profile_pins(self):
        self.assertEqual(sha(self.fixture), FIXTURE_SHA)
        identity = describe(self.fixture.read_bytes())
        self.assertEqual((identity.game_code, identity.problems, identity.patch_marker), ("OSCZ", (), None))

    def test_two_profiles_two_adapters_no_collision(self):
        both = Registry([*SHIPPED_PROFILES(), *self.registry.profiles], (),
                        [*Registry.load().variants, *self.registry.variants])
        fixture = describe(self.fixture.read_bytes())
        self.assertEqual(both.decide(fixture, True).profile.adapter, "synthetic_demo")
        hg = dataclasses.replace(fixture, title="POKEMON HG", game_code="IPKF",
                                 sha256=Registry.load().profiles[0].sha256,
                                 sha1=Registry.load().profiles[0].sha1, size=Registry.load().profiles[0].size)
        decision = both.decide(hg)
        self.assertEqual((decision.profile.adapter, decision.profile.variant), ("hgss_1screen", "crossover-x7"))

    def test_each_output_has_its_own_base_name(self):
        decision = self.registry.decide(describe(self.fixture.read_bytes()), True, "synthetique-base")
        self.assertEqual(decision.profile.variant, "synthetique-base")
        self.assertFalse(self.registry.decide(describe(self.fixture.read_bytes()), True,
                                              reg.HISTORICAL).convertible)


def SHIPPED_PROFILES():
    return Registry.load().profiles


class Conversions(SyntheticCase):
    def test_every_output_is_the_pinned_one_with_its_trace(self):
        for variant, expected in OUTPUTS.items():
            with self.subTest(variant=variant):
                job = self.convert(variant, name=f"{variant}.nds")
                self.assertEqual(sha(job.output_path), expected)
                stages = [t["stage"] for t in job.trace]
                self.assertEqual(stages[:2], ["fixture_check", "tag"])
                self.assertEqual(job.trace[-1]["sha256"], expected)
                self.assertEqual(job.trace[0]["sha256"], FIXTURE_SHA)

    def test_two_conversions_are_identical(self):
        a, b = self.convert(name="a.nds"), self.convert(name="b.nds")
        self.assertEqual(sha(a.output_path), sha(b.output_path))

    def test_the_report_keeps_the_trace_and_the_checks(self):
        job = self.convert()
        document = json.loads(json.dumps(report.build(job, report.CONVERTED)))
        self.assertEqual([t["stage"] for t in document["trace"]], ["fixture_check", "tag"])
        self.assertIn("stage_trace", [c["check"] for c in document["checks"]])
        self.assertIn("adapter_game", [c["check"] for c in document["checks"]])

    def test_d10_the_input_is_never_modified(self):
        before = sha(self.fixture)
        self.convert(name="x.nds")
        self.assertEqual(sha(self.fixture), before)

    def test_d7_nothing_experimental_without_asking(self):
        with self.assertRaises(Refusal) as e:
            self.convert(experimental=False)
        self.assertEqual(e.exception.code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertEqual(self.leftovers(), [])

    def test_a_converted_output_cannot_be_converted_again(self):
        job = self.convert(name="once.nds")
        again = self.tmp / "again.nds"
        again.write_bytes(job.output_path.read_bytes())
        with self.assertRaises(Refusal) as e:
            self.convert(source=again, name="twice.nds")
        self.assertEqual(e.exception.code, "ROM_ALREADY_PATCHED")


class Refusals(SyntheticCase):
    def assertRefused(self, code, **kw):
        with self.assertRaises((Refusal, EngineFailure)) as e:
            self.convert(**kw)
        self.assertEqual(e.exception.code, code)
        self.assertEqual([p for p in self.leftovers() if p.endswith(".nds")], [])
        return e.exception

    def test_d3_an_unknown_fingerprint_is_refused(self):
        other = self.tmp / "autre.nds"
        data = bytearray(synth.build_fixture())
        data[synth.ARM9_OFFSET + 0x100] ^= 1
        other.write_bytes(bytes(data))
        self.assertRefused("GAME_UNKNOWN", source=other)        # aucune famille ne connait OSCZ

    def test_d4_an_unsupported_revision_or_version_is_refused(self):
        revised = self.tmp / "revision.nds"
        revised.write_bytes(synth.build_fixture(revision=1))
        self.assertRefused("GAME_UNKNOWN", source=revised)
        profile = dataclasses.replace(self.registry.profiles[0],
                                      transform={**self.registry.profiles[0].transform, "fixture_version": 2})
        broken = Registry([profile], (), ())
        self.assertRefused("ENGINE_VERSION_MISMATCH", registry=broken)

    def test_d1_the_heartgold_adapter_is_never_applied_to_another_game(self):
        profile = dataclasses.replace(self.registry.profiles[0], adapter="hgss_1screen", synthetic=False,
                                      transform={**Registry.load().profiles[0].transform})
        with self.assertRaises(RegistryError):
            Registry([profile], (), ())
        with mock.patch.object(reg, "_check_declared", lambda p: None):
            forced = Registry([dataclasses.replace(profile, synthetic=True)], (), ())
        with mock.patch("osc.adapters.hgss_1screen.Hgss1ScreenAdapter.preflight") as preflight:
            error = self.assertRefused("ADAPTER_GAME_MISMATCH", registry=forced)
        preflight.assert_not_called()
        self.assertIn("OSCZ", error.message)

    def test_the_synthetic_adapter_refuses_anything_but_its_fixture(self):
        with self.assertRaises(Refusal) as e:
            synth.SyntheticDemoAdapter().convert(b"POKEMON HG\0\0IPKF".ljust(synth.SIZE, b"\0"),
                                                 {"tag": "alpha", "fixture_version": 1})
        self.assertEqual(e.exception.code, "SYNTHETIC_FIXTURE_INVALID")

    def test_d5_stages_of_another_adapter_are_refused_before_publication(self):
        real = synth.SyntheticDemoAdapter.convert

        def mixed(adapter, data, transform):
            out = real(adapter, data, transform)
            stages = (*out.stages[:-1], StageTrace("upstream_patch", out.stages[-1].sha256, len(out.data)))
            return dataclasses.replace(out, stages=stages)
        with mock.patch.object(synth.SyntheticDemoAdapter, "convert", mixed):
            error = self.assertRefused("STAGE_TRACE_INVALID")
        self.assertIn("upstream_patch", error.message)

    def test_d6_an_incoherent_trace_publishes_nothing(self):
        real = synth.SyntheticDemoAdapter.convert
        # Chaque cas ne viole QU'UNE regle de la trace (la derniere empreinte reste juste sauf dans son cas).
        cases = {
            "obligatoire absente seule": (None, lambda o: o.stages[1:]),
            "desordre seul": ("synth-resident", lambda o: (o.stages[1], o.stages[0], o.stages[2])),
            "repetition seule": (None, lambda o: (o.stages[0], o.stages[1], o.stages[1])),
            "derniere empreinte fausse seule": (None, lambda o: (o.stages[0], StageTrace("tag", "0" * 64, 1))),
            "vide": (None, lambda o: ()),
        }
        for label, (variant, change) in cases.items():
            with self.subTest(label):
                def patched(adapter, data, transform, change=change):
                    out = real(adapter, data, transform)
                    return dataclasses.replace(out, stages=change(out))
                with mock.patch.object(synth.SyntheticDemoAdapter, "convert", patched):
                    self.assertRefused("STAGE_TRACE_INVALID", variant=variant)

    def test_a_profile_of_another_nature_is_refused_before_the_adapter_runs(self):
        other = self.tmp / "titre.nds"
        other.write_bytes(synth.build_fixture(title=b"AUTRE-TITRE"))
        identity = describe(other.read_bytes())
        profile = dataclasses.replace(self.registry.profiles[0], synthetic=False, sha256=identity.sha256,
                                      sha1=identity.sha1, output_sha256=None, output_size=None)
        with mock.patch.object(reg, "_check_declared", lambda p: None):
            forced = Registry([profile], (), ())
        with mock.patch.object(synth.SyntheticDemoAdapter, "preflight") as preflight:
            self.assertRefused("ADAPTER_NATURE_MISMATCH", registry=forced, source=other)
        preflight.assert_not_called()

    def test_d9_a_refusal_keeps_its_diagnostic(self):
        other = self.tmp / "autre.nds"
        other.write_bytes(synth.build_fixture(revision=2))
        job = pipeline.Conversion(input_path=other, output_path=self.out / "x.nds")
        with self.assertRaises(Refusal) as e:
            pipeline.convert(job, self.registry, output_root=self.out, allow_experimental=True)
        document = report.from_error(job, e.exception)
        self.assertEqual((document["outcome"], document["code"]), ("REFUSED", "GAME_UNKNOWN"))
        self.assertTrue(document["message"])
        self.assertEqual(document["input"]["identity"]["game_code"], "OSCZ")
        self.assertIn("profile", [c["check"] for c in document["checks"]])

    def test_an_adapter_failure_is_atomic(self):
        def boom(adapter, data, transform):
            raise EngineFailure("ADAPTER_FAILED", "panne simulee")
        with mock.patch.object(synth.SyntheticDemoAdapter, "convert", boom):
            self.assertRefused("ADAPTER_FAILED")
        self.assertEqual(self.leftovers(), [])

    def test_a_synthetic_profile_never_reaches_the_shipped_catalogue(self):
        with self.assertRaises(RegistryError):
            Registry.load(PROFILES)
        self.assertFalse(any(p.synthetic for p in Registry.load().profiles))

    def test_a_synthetic_profile_needs_a_synthetic_rom(self):
        decision = self.registry.decide(dataclasses.replace(describe(self.fixture.read_bytes()), title="AUTRE"),
                                        True)
        self.assertEqual(decision.code, "PROFILE_MISMATCH")


class Residents(SyntheticCase):
    def test_the_demo_resident_stays_in_its_zone(self):
        job = self.convert("synth-resident", name="r.nds")
        data = job.output_path.read_bytes()
        zone = data[synth.ARM9_OFFSET + synth.ZONE_AT:synth.ARM9_OFFSET + synth.ZONE_AT + synth.ZONE_SIZE]
        self.assertEqual(zone[:len(synth.DEMO_BLOB)], synth.DEMO_BLOB)
        self.assertEqual(zone[len(synth.DEMO_BLOB):], b"\xFF" * (synth.ZONE_SIZE - len(synth.DEMO_BLOB)))
        base = synth.build_fixture()
        changed = [i for i in range(len(data)) if data[i] != base[i]]
        zone_range = range(synth.ARM9_OFFSET + synth.ZONE_AT, synth.ARM9_OFFSET + synth.ZONE_AT + synth.ZONE_SIZE)
        tag_range = range(synth.ARM9_OFFSET + synth.TAG_AT, synth.ARM9_OFFSET + synth.TAG_AT + 32)
        self.assertTrue(all(i in zone_range or i in tag_range for i in changed))

    def test_an_overflowing_resident_is_refused(self):
        too_big = (synth.residents()[0].__class__("demo-mini", "zone-demo",
                                                  synth.ARM9_RAM + synth.ZONE_AT, synth.ZONE_SIZE + 4),)
        with mock.patch.object(synth, "residents", lambda: too_big):
            with self.assertRaises(EngineFailure):
                self.convert("synth-resident", name="r.nds")
        self.assertEqual(self.leftovers(), [])
