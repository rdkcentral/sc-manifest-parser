from pathlib import Path
import tempfile
import unittest

from sc_manifest_parser import ScManifest, SubmanifestElementInterface

MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest>
  <remote name="origin" fetch="ssh://git@team.com"/>
  <default remote="origin" revision="default-revision"/>
  <include name="included.xml"/>
  <submanifest name="full" remote="other" project="manifests/full" revision="refs/heads/main"
               path="some/dir" manifest-name="full.xml"/>
  <submanifest name="releases/minimal"/>
</manifest>
"""

INCLUDED = """<?xml version="1.0" encoding="UTF-8"?>
<manifest>
  <submanifest name="included" revision="release/1.0"/>
</manifest>
"""

class SubmanifestTester(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manifest_path = Path(tmp.name) / "manifest.xml"
        self.manifest_path.write_text(MANIFEST)
        (Path(tmp.name) / "included.xml").write_text(INCLUDED)
        self.manifest = ScManifest(self.manifest_path)
        self.full, self.minimal, self.included = self.manifest.submanifests

    def test_explicit_attributes(self):
        self.assertIsInstance(self.full, SubmanifestElementInterface)
        self.assertEqual(self.full.name, "full")
        self.assertEqual(self.full.remote, "other")
        self.assertEqual(self.full.project, "manifests/full")
        self.assertEqual(self.full.revision, "refs/heads/main")
        self.assertEqual(self.full.path, "some/dir")
        self.assertEqual(self.full.manifest_name, "full.xml")

    def test_unset_attributes_resolve_as_in_repo(self):
        self.assertEqual(self.minimal.remote, "origin")
        self.assertIsNone(self.minimal.project)
        # Not the revision of the <default> element
        self.assertEqual(self.minimal.revision, "releases/minimal")
        self.assertEqual(self.minimal.path, "minimal")
        self.assertEqual(self.minimal.manifest_name, "default.xml")

    def test_path_defaults_to_end_of_revision(self):
        self.assertEqual(self.included.path, "1.0")

    def test_modified_attributes_are_written(self):
        self.minimal.revision = "abc"
        self.minimal.manifest_name = "other.xml"
        del self.full.manifest_name
        self.manifest.write()

        full, minimal, _ = ScManifest(self.manifest_path).submanifests
        self.assertEqual(minimal.revision, "abc")
        self.assertEqual(minimal.manifest_name, "other.xml")
        self.assertEqual(full.manifest_name, "default.xml")
        self.assertIn('manifest-name="other.xml"', self.manifest_path.read_text())

class LoadSubmanifestTester(unittest.TestCase):
    """Uses a client where outer contains sub/a, which contains nested."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top_dir = Path(tmp.name)
        self.repo_root = self.top_dir / ".repo"
        self.add_client(self.repo_root, "dir/outer.xml", """
            <project name="outer"/>
            <submanifest name="a" path="sub/a"/>
            <submanifest name="not-checked-out"/>""")
        self.add_client(self.repo_root / "submanifests/sub/a", "a.xml", """
            <project name="a-project" path="dir/a-project"/>
            <submanifest name="nested"/>""")
        self.add_client(self.repo_root / "submanifests/sub/a/nested", "default.xml", """
            <project name="nested-project"/>""")

    def add_client(self, client_dir: Path, manifest_name: str, content: str):
        manifest = client_dir / "manifests" / manifest_name
        manifest.parent.mkdir(parents=True)
        manifest.write_text(f"<manifest>{content}</manifest>")
        (client_dir / "manifest.xml").write_text(
            f'<manifest><include name="{manifest_name}"/></manifest>')

    def test_from_repo_root_locations(self):
        for repo_root in [self.repo_root, str(self.repo_root)]:
            manifest = ScManifest.from_repo_root(repo_root)
            self.assertEqual(manifest.checkout_dir, self.top_dir)
            self.assertEqual(manifest.manifests_dir, self.repo_root / "manifests")
            self.assertEqual(manifest.manifest_name, "dir/outer.xml")

    def test_from_repo_root_symlink(self):
        manifest_xml = self.repo_root / "manifest.xml"
        for target in ["manifests/dir/outer.xml", self.repo_root / "manifests/dir/outer.xml"]:
            with self.subTest(target=target):
                manifest_xml.unlink()
                manifest_xml.symlink_to(target)

                manifest = ScManifest.from_repo_root(str(self.repo_root))

                self.assertEqual(manifest.manifest_name, "dir/outer.xml")
                self.assertEqual(manifest.projects[0].name, "outer")

    def test_load(self):
        a, not_checked_out = ScManifest.from_repo_root(self.repo_root).submanifests

        self.assertIsNone(not_checked_out.load())
        # Loads the file repo checked out, whatever the element now asks for
        self.assertEqual(a.manifest_name, "default.xml")
        manifest = a.load()
        self.assertEqual(manifest.manifest_name, "a.xml")
        self.assertEqual(manifest.manifests_dir, self.repo_root / "submanifests/sub/a/manifests")
        self.assertEqual(manifest.projects[0].name, "a-project")

    def test_load_submanifests_includes_nested(self):
        manifests = ScManifest.from_repo_root(self.repo_root).load_submanifests()

        self.assertEqual(
            [m.checkout_dir / p.path for m in manifests for p in m.projects],
            [self.top_dir / "sub/a/dir/a-project", self.top_dir / "sub/a/nested/nested-project"])

    def test_load_needs_repo_root(self):
        manifest = ScManifest(self.repo_root / "manifests/dir/outer.xml")
        with self.assertRaises(ValueError):
            manifest.submanifests[0].load()

if __name__ == '__main__':
    unittest.main()
