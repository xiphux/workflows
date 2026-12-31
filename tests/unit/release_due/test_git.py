from datetime import timedelta

from release_due.git import Repo
from tests.repository import NOW, RepositoryTest


class RepoTest(RepositoryTest):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self.root)

    def test_finds_the_nearest_version_tag(self):
        self.commit({"a": "1"}, 90, tag="v1.9.0")
        self.commit({"a": "2"}, 60, tag="v1.10.0-alpha.2")
        self.commit({"a": "3"}, 30, tag="nightly")
        self.assertEqual(self.repo.last_release(), "v1.10.0-alpha.2")

    def test_accepts_a_tag_without_a_prefix(self):
        self.commit({"a": "1"}, 90, tag="12.0.0")
        self.assertEqual(self.repo.last_release(), "12.0.0")

    def test_passes_over_a_tag_that_was_not_published(self):
        self.commit({"a": "1"}, 90, tag="v1.0.0")
        self.commit({"a": "2"}, 60, tag="v1.1.0")
        self.commit({"a": "3"}, 30, tag="v1.2.0")
        self.assertEqual(self.repo.last_release({"v1.0.0", "v1.1.0"}), "v1.1.0")
        self.assertIsNone(self.repo.last_release({"v0.9.0"}))

    def test_no_release(self):
        self.commit({"a": "1"}, 90)
        self.assertIsNone(self.repo.last_release())

    def test_commit_before_stops_at_the_release(self):
        self.commit({"a": "1"}, 60)
        self.commit({"a": "2"}, 10, tag="v1.0.0")
        self.commit({"a": "3"}, 5)
        self.assertIsNone(self.repo.commit_before(NOW - timedelta(days=30), "v1.0.0"))
        self.assertIsNotNone(self.repo.commit_before(NOW - timedelta(days=7), "v1.0.0"))

    def test_reads_files_as_they_were(self):
        self.commit({"dir/a": "1"}, 60, tag="v1.0.0")
        self.commit({"dir/a": "2"}, 10)
        self.assertEqual(self.repo.read("v1.0.0", "dir/a"), "1")
        self.assertIsNone(self.repo.read("HEAD", "missing"))
        self.assertNotEqual(
            self.repo.object_id("v1.0.0", "dir/"), self.repo.object_id("HEAD", "dir/")
        )

    def test_the_root_is_the_whole_repository(self):
        self.commit({"a": "1", "b": "1"}, 60, tag="v1.0.0")
        self.commit({"b": "2"}, 10)
        for root in (".", "./"):
            self.assertNotEqual(
                self.repo.object_id("v1.0.0", root), self.repo.object_id("HEAD", root)
            )
