"""Ce que Git suit, s'apprete a suivre ou peut envoyer ne doit jamais contenir de donnees privees.

Distants : seuls ceux de ALLOWED_REMOTES sont acceptes, sous leur nom et a leur URL exacte,
en lecture comme en ecriture, reecritures d'URL comprises. Le controle est hors ligne : il ne
prouve pas que le depot distant est prive. Cette verification reste a part, en lecture seule
aupres de GitHub, avant toute decision de sauvegarde ou de publication.
"""

import os
import pathlib
import re
import subprocess
import tempfile
import unittest

from osc.pipeline import ENGINE_ROOT

FORBIDDEN = {".nds", ".srl", ".dsi", ".gba", ".3ds", ".cia", ".sav", ".dsv", ".mln", ".zip",
             ".7z", ".rar", ".gz", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".mp4", ".pem",
             ".key", ".env", ".pyc"}
FORBIDDEN_DIRS = {"out", "reports", "__pycache__"}
MAX_TRACKED_BYTES = 256 * 1024
LARGE_ALLOWED = {"third_party/1screenhgss/onescreen/labels.py"}

# Marqueurs d'une image ROM : le titre et le code de jeu du dump prive, et le logo Nintendo
# que porte tout en-tete NDS en 0xC0.
ROM_MARKER = b"POKEMON HG\0\0IPKF"
NDS_LOGO = bytes.fromhex("24ffae51699aa2213d84820a84e409ad")

# Distants autorises, nom -> URL exacte : le depot public du projet. Tout autre distant, ou toute autre
# URL, est refuse par remote_problems(). Sur un clone ou un fork, le controle du depot courant n'a lieu que si
# OSC_STRICT_REMOTES=1 (poste du mainteneur, avant chaque envoi) ; la logique du garde reste toujours testee.
ALLOWED_REMOTES = {"origin": "https://github.com/rob-nrv/1screen-convert.git"}

# Pour les depots d'essai : aucune configuration globale ni systeme ne doit s'en meler.
ISOLATED = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(*args, repo=ENGINE_ROOT, env=None, check=True) -> list[str]:
    done = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, check=check, env=env)
    return [line for line in done.stdout.splitlines() if line]


def candidates() -> list[str]:
    return sorted(set(git("ls-files", "--cached")) | set(git("ls-files", "--others", "--exclude-standard")))


def remote_problems(repo=ENGINE_ROOT, env=None, allowed=ALLOWED_REMOTES) -> list[str]:
    """Tout ce qui pourrait envoyer le depot ailleurs qu'a un distant autorise."""
    problems = []
    names = git("remote", repo=repo, env=env)
    for name in names:
        if name not in allowed:
            problems.append(f"distant non autorise : {name}")
            continue
        for mode in ("fetch", "push"):
            urls = git("remote", "get-url", "--all", *(["--push"] if mode == "push" else []), name,
                       repo=repo, env=env)
            for url in urls:
                if url != allowed[name]:
                    problems.append(f"{name} ({mode}) vers une URL non autorisee : {url}")
        if git("config", "--get", f"remote.{name}.mirror", repo=repo, env=env, check=False):
            problems.append(f"{name} : push miroir configure")
    pointers = git("config", "--get-regexp", r"^remote\.pushdefault$|^branch\..*\.(remote|pushremote)$",
                   repo=repo, env=env, check=False)
    for line in pointers:
        key, _, value = line.partition(" ")
        if value != "." and value not in allowed:
            problems.append(f"{key} designe un distant non autorise : {value}")
    return problems


def history_blobs(repo=ENGINE_ROOT):
    """(chemins, contenu) de chaque blob atteignable depuis une reference, distante comprise."""
    paths = {}
    for line in git("rev-list", "--objects", "--all", repo=repo):
        oid, _, path = line.partition(" ")
        if path:
            paths.setdefault(oid, set()).add(path)
    batch = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"], check=True,
                           input="".join(f"{oid}\n" for oid in paths).encode(), capture_output=True)
    data, offset = batch.stdout, 0
    for oid in paths:
        end = data.index(b"\n", offset)
        _, kind, size = data[offset:end].split()
        start = end + 1
        content = data[start:start + int(size)]
        offset = start + int(size) + 1
        if kind == b"blob":
            yield sorted(paths[oid]), content


def history_problems(repo=ENGINE_ROOT) -> list[str]:
    """Un distant recoit tout l'historique : un fichier retire de l'arbre y resterait."""
    problems = []
    for names, content in history_blobs(repo):
        for name in names:
            path = pathlib.PurePosixPath(name)
            if path.suffix.lower() in FORBIDDEN or FORBIDDEN_DIRS & set(path.parts):
                problems.append(f"chemin interdit dans l'historique : {name}")
        if ROM_MARKER in content:
            problems.append(f"en-tete du dump dans l'historique : {names}")
        if content[0xC0:0xD0] == NDS_LOGO:
            problems.append(f"en-tete NDS dans l'historique : {names}")
    return problems


class RepoSafety(unittest.TestCase):
    def test_no_forbidden_file_can_be_indexed(self):
        for name in candidates():
            path = pathlib.PurePosixPath(name)
            self.assertNotIn(path.suffix.lower(), FORBIDDEN, name)
            self.assertFalse(FORBIDDEN_DIRS & set(path.parts), name)

    def test_no_large_file(self):
        for name in candidates():
            if name not in LARGE_ALLOWED:
                self.assertLess((ENGINE_ROOT / name).stat().st_size, MAX_TRACKED_BYTES, name)

    def test_no_rom_header_in_any_file(self):
        for name in candidates():
            self.assertNotIn(ROM_MARKER, (ENGINE_ROOT / name).read_bytes(), name)

    def test_private_paths_are_ignored(self):
        for sample in ("out/a.nds", "reports/a.json", "x.sav", "x.zip", "x.png", ".env"):
            done = subprocess.run(["git", "-C", str(ENGINE_ROOT), "check-ignore", "-q", sample])
            self.assertEqual(done.returncode, 0, sample)

    @unittest.skipUnless(os.environ.get("OSC_STRICT_REMOTES") == "1", "controle du mainteneur : OSC_STRICT_REMOTES=1")
    def test_only_the_approved_remote_is_configured(self):
        self.assertEqual(remote_problems(), [])

    def test_nothing_private_was_ever_committed(self):
        self.assertGreater(sum(1 for _ in history_blobs()), 100)
        self.assertEqual(history_problems(), [])


class Remotes(unittest.TestCase):
    """Le controle des distants, sur des depots d'essai locaux et isoles."""

    URL = ALLOWED_REMOTES["origin"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = pathlib.Path(tmp.name)
        self.run_git("init", "-q")

    def run_git(self, *args):
        git(*args, repo=self.repo, env=ISOLATED)

    def problems(self, *commands):
        for command in commands:
            self.run_git(*command)
        return remote_problems(self.repo, ISOLATED)

    def assertRefused(self, *commands):
        found = self.problems(*commands)
        self.assertTrue(found, commands)
        return found

    def test_no_remote_is_safe(self):
        self.assertEqual(self.problems(), [])

    def test_the_approved_remote_is_accepted(self):
        self.assertEqual(self.problems(("remote", "add", "origin", self.URL),
                                       ("config", "branch.main.remote", "origin")), [])

    def test_an_unknown_remote_is_refused_even_with_the_approved_url(self):
        found = self.assertRefused(("remote", "add", "sauvegarde", self.URL))
        self.assertIn("sauvegarde", found[0])

    def test_an_unknown_url_is_refused(self):
        for url in ("https://github.com/autre/1screen-convert.git",
                    "https://github.com/rob-nrv/1screen-convert",
                    "http://github.com/rob-nrv/1screen-convert.git",
                    "git@github.com:rob-nrv/1screen-convert.git",
                    "https://github.com/ROB-NRV/1screen-convert.git",
                    "https://gitlab.com/rob-nrv/1screen-convert.git",
                    "D:/autre/depot.git"):
            with self.subTest(url=url):
                self.setUp()
                self.assertRefused(("remote", "add", "origin", url))

    def test_a_destination_change_is_refused(self):
        self.assertRefused(("remote", "add", "origin", self.URL),
                           ("remote", "set-url", "origin", "https://github.com/autre/depot.git"))

    def test_a_second_url_is_refused(self):
        self.assertRefused(("remote", "add", "origin", self.URL),
                           ("remote", "set-url", "--add", "origin", "https://github.com/autre/depot.git"))

    def test_a_separate_push_url_is_refused(self):
        found = self.assertRefused(("remote", "add", "origin", self.URL),
                                   ("remote", "set-url", "--push", "origin", "https://github.com/autre/depot.git"))
        self.assertIn("(push)", found[0])

    def test_url_rewrites_are_refused(self):
        for key in ("insteadOf", "pushInsteadOf"):
            with self.subTest(key=key):
                self.setUp()
                self.assertRefused(("remote", "add", "origin", self.URL),
                                   ("config", f"url.https://example.org/.{key}", "https://github.com/"))

    def test_a_push_to_an_unknown_remote_is_refused(self):
        for key in ("remote.pushDefault", "branch.main.pushRemote", "branch.main.remote"):
            with self.subTest(key=key):
                self.setUp()
                found = self.assertRefused(("remote", "add", "origin", self.URL), ("config", key, "public"))
                self.assertIn("public", found[0])

    def test_a_mirror_push_is_refused(self):
        self.assertRefused(("remote", "add", "origin", self.URL), ("config", "remote.origin.mirror", "true"))

    def test_the_allow_list_is_one_exact_private_backup(self):
        self.assertEqual(list(ALLOWED_REMOTES), ["origin"])
        self.assertRegex(self.URL, r"^https://github\.com/rob-nrv/1screen-convert\.git$")
        self.assertNotIn("donnees", self.URL)


class History(unittest.TestCase):
    """Le controle de l'historique, sur un depot d'essai : un fichier retire reste detecte."""

    def commit(self, repo, message):
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message,
            repo=repo, env=ISOLATED)

    def test_a_removed_private_file_is_still_found(self):
        samples = (("image.bin", b"\0" * 0xC0 + NDS_LOGO, "en-tete NDS"),
                   ("notes.txt", b"debut " + ROM_MARKER, "en-tete du dump"),
                   ("jeu.nds", b"x", "chemin interdit"),
                   ("out/sortie.txt", b"x", "chemin interdit"))
        for name, content, expected in samples:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                repo = pathlib.Path(tmp)
                git("init", "-q", repo=repo, env=ISOLATED)
                (repo / "garde.txt").write_bytes(b"propre")
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_bytes(content)
                git("add", "-f", "garde.txt", name, repo=repo, env=ISOLATED)
                self.commit(repo, "ajout")
                git("rm", "-q", name, repo=repo, env=ISOLATED)
                self.commit(repo, "retrait")
                self.assertEqual(git("ls-files", repo=repo, env=ISOLATED), ["garde.txt"])
                found = history_problems(repo)
                self.assertEqual(len(found), 1, found)
                self.assertIn(expected, found[0])

    def test_a_private_file_on_another_branch_is_found(self):
        # Un distant recoit toutes les branches, pas seulement celle en cours.
        with tempfile.TemporaryDirectory() as tmp:
            repo = pathlib.Path(tmp)
            git("init", "-q", "-b", "travail", repo=repo, env=ISOLATED)
            (repo / "code.py").write_bytes(b"print('ok')\n")
            git("add", "code.py", repo=repo, env=ISOLATED)
            self.commit(repo, "ajout")
            git("switch", "-q", "-c", "autre", repo=repo, env=ISOLATED)
            (repo / "jeu.nds").write_bytes(b"x")
            git("add", "-f", "jeu.nds", repo=repo, env=ISOLATED)
            self.commit(repo, "rom")
            git("switch", "-q", "travail", repo=repo, env=ISOLATED)
            self.assertFalse((repo / "jeu.nds").exists())
            found = history_problems(repo)
        self.assertEqual(len(found), 1, found)
        self.assertIn("jeu.nds", found[0])

    def test_a_clean_history_has_no_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = pathlib.Path(tmp)
            git("init", "-q", repo=repo, env=ISOLATED)
            (repo / "code.py").write_bytes(b"print('ok')\n")
            git("add", "code.py", repo=repo, env=ISOLATED)
            self.commit(repo, "ajout")
            self.assertEqual(history_problems(repo), [])


if __name__ == "__main__":
    unittest.main()
