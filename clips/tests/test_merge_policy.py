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

    def test_only_owner_can_change_release_tags(self):
        policy = json.loads((GITHUB / "rulesets" / "release-tags.json").read_text())
        self.assertEqual(policy["target"], "tag")
        self.assertEqual(policy["enforcement"], "active")
        self.assertEqual(policy["conditions"], {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}})
        self.assertEqual(policy["bypass_actors"], [{"actor_type": "RepositoryRole", "actor_id": 5,
                                                   "bypass_mode": "always"}])
        self.assertEqual({r["type"] for r in policy["rules"]}, {"creation", "update", "deletion"})

    def test_release_rejects_a_commit_outside_main(self):
        import subprocess
        import tempfile

        workflow = (GITHUB / "workflows" / "installer.yml").read_text()
        steps = workflow.split("  release-build:")[1].split("  release-publish:")[0]
        guard = next(line.split("run: ")[1] for line in steps.splitlines() if "run: git merge-base " in line)
        self.assertLess(steps.index(guard), steps.index("pip install"))
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                               cwd=repo, capture_output=True, check=True)

            git("init")
            git("commit", "--allow-empty", "-m", "shared")
            git("update-ref", "refs/remotes/origin/main", "HEAD")
            self.assertEqual(subprocess.run(guard.split(), cwd=repo).returncode, 0)
            git("commit", "--allow-empty", "-m", "unreviewed")
            self.assertEqual(subprocess.run(guard.split(), cwd=repo).returncode, 1)
