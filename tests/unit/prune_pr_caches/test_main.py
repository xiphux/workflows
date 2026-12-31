import unittest
import urllib.error

from prune_pr_caches.main import PAGE, prune


def cache(id, ref):
    return {"id": id, "ref": ref, "size_in_bytes": 2_000_000}


class FakeApi:
    def __init__(self, caches, pulls, refusal=None):
        self.listings = {"/actions/caches": caches, "/pulls": pulls}
        self.refusal = refusal
        self.deleted = []

    def __call__(self, method, path, body=None):
        if method == "DELETE":
            if self.refusal:
                raise urllib.error.HTTPError("https://x", self.refusal, "", {}, None)
            self.deleted.append(int(path.rsplit("/", 1)[1]))
            return None
        path, query = path.split("?")
        page = int(query.rsplit("&page=", 1)[1])
        items = self.listings[path][(page - 1) * PAGE : page * PAGE]
        return {"actions_caches": items} if path == "/actions/caches" else items


class PruneTest(unittest.TestCase):
    def test_deletes_only_what_closed_pull_requests_saved(self):
        caches = [
            cache(1, "refs/heads/main"),
            cache(2, "refs/pull/7/merge"),
            cache(3, "refs/pull/77/merge"),
            cache(4, "refs/heads/refs/pull/7/merge"),
        ]
        api = FakeApi(caches, [{"number": 77}])
        self.assertEqual(
            prune(api), "Deleted 1 caches of closed pull requests, 2 MB. Kept 1 of open ones."
        )
        self.assertEqual(api.deleted, [2])

    def test_reads_every_page(self):
        caches = [cache(n, f"refs/pull/{n}/merge") for n in range(1, 2 * PAGE + 2)]
        api = FakeApi(caches, [{"number": n} for n in range(1, 2 * PAGE + 1)])
        prune(api)
        self.assertEqual(api.deleted, [2 * PAGE + 1])

    def test_accepts_a_cache_that_is_already_gone(self):
        prune(FakeApi([cache(1, "refs/pull/7/merge")], [], refusal=404))

    def test_fails_if_a_deletion_is_refused(self):
        with self.assertRaises(urllib.error.HTTPError):
            prune(FakeApi([cache(1, "refs/pull/7/merge")], [], refusal=403))
