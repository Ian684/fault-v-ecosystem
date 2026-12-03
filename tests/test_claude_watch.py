import unittest
from run_sdk_smoke import ROOT, module_at

watch = module_at("handoff_test", ROOT/"packages/fault-lab/claude_watch.py")


class HandoffTests(unittest.TestCase):
    def test_changed_worktree_without_new_commit(self):
        old = {"head":"same","files":{"plan.md":{"sha256":"old"},"obsolete.md":{}}}
        new = {"head":"same","files":{"plan.md":{"sha256":"new"},"new.json":{}}}
        self.assertEqual(watch.changes(old,new), {"head_changed":False,"scope_changed":False,
            "modified":["plan.md"],"removed":["obsolete.md"],"added":["new.json"]})

    def test_commit_change_without_tracked_artifact_change(self):
        old = {"head":"old","files":{"plan.md":{}}}
        new = {"head":"new","files":{"plan.md":{}}}
        self.assertTrue(watch.changes(old,new)["head_changed"])
        self.assertEqual(watch.changes(old,new)["modified"],[])

    def test_scope_expansion_is_not_reported_as_an_upstream_edit(self):
        old = {"head":"old","pinned_paths":["plan.md"],"files":{"plan.md":{}}}
        new = {"head":"old","watched_paths":["plan.md","other"],"files":{"plan.md":{},"other/report.json":{}}}
        delta = watch.changes(old,new)
        self.assertTrue(delta["scope_changed"])
        self.assertEqual(delta["newly_observed"],["other/report.json"])
        self.assertNotIn("added",delta)
