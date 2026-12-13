"""Keep the proposed GitHub rules aligned with the two Windows jobs."""
import json
from pathlib import Path
import unittest

GITHUB = Path(__file__).resolve().parents[2] / ".github"


class MergePolicy(unittest.TestCase):
    def ruleset(self, name):
        policy = json.loads((GITHUB / "rulesets" / (name + ".json")).read_text())
        self.assertEqual(policy["target"], "branch")
        self.assertEqual(policy["enforcement"], "active")
        self.assertEqual(policy["conditions"], {"ref_name": {"include": ["refs/heads/main"], "exclude": []}})
        return policy["bypass_actors"], {r["type"]: r.get("parameters") for r in policy["rules"]}

    def test_admin_exception_only_allows_merging_through_a_pr(self):
        actors, rules = self.ruleset("main-owner")
        self.assertEqual(actors, [{"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "pull_request"}])
        self.assertEqual(set(rules), {"update"})
        self.assertEqual((GITHUB / "CODEOWNERS").read_text().strip(), "* @not-compromised")

    def test_neither_maintainer_can_skip_the_windows_jobs(self):
        actors, rules = self.ruleset("main-checks")
        self.assertEqual(actors, [])
        self.assertIn("deletion", rules)
        self.assertIn("non_fast_forward", rules)
        self.assertEqual(rules["pull_request"]["required_approving_review_count"], 0)
        self.assertTrue(rules["pull_request"]["required_review_thread_resolution"])
        checks = rules["required_status_checks"]
        self.assertTrue(checks["strict_required_status_checks_policy"])
        jobs = {"test": "clips.yml", "try": "installer.yml"}
        self.assertEqual(checks["required_status_checks"],
                         [{"context": name, "integration_id": 15368} for name in jobs])
        for name, workflow in jobs.items():
            source = (GITHUB / "workflows" / workflow).read_text()
            self.assertRegex(source, r"(?m)^  pull_request:\n(?:  \S|\S|\n)")
            self.assertIn(f"\n  {name}:\n", source)
