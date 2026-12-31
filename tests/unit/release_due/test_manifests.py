import json
import unittest

from release_due.manifests import published


class PublishedTest(unittest.TestCase):
    def test_keeps_what_consumers_see_and_drops_the_rest(self):
        manifest = {
            "version": "1.0.0",
            "dependencies": {"jose": "^6.0.0"},
            "devDependencies": {"vitest": "^5.0.0"},
            "engines": {"node": ">=22"},
            "exports": {".": "./dist/index.js"},
        }
        self.assertEqual(
            published(json.dumps(manifest)),
            {
                "dependencies jose": "^6.0.0",
                "engines node": ">=22",
                "exports": '{".": "./dist/index.js"}',
            },
        )
