import unittest

from helpers import REVIEWER, pr
from mailbox.required import (RequiredTeam, load_required_teams, missing_team_approvals,
                              ruleset_patterns)
from mailbox.status import APPROVED, NEEDS_REREVIEW, WAITING_ON_CI, compute_status
from mailbox.github import GitHubError

REPO = "vllm-project/vllm"
CI = RequiredTeam(REPO, "vllm-ci-maintainers",
                  [".buildkite/**", "docker/**", ".pre-commit-config.yaml"], {"khluu", "micah-wil"})
T1, T2 = "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z"


def approved_pr(**kw):
    return pr(reviews=[("APPROVED", T2)], commits=[T1], **kw)


class FakeGitHub:
    def __init__(self, rulesets, members=None):
        self.rulesets, self.members = rulesets, members

    def get(self, path):
        if path.endswith("/rulesets"):
            return [{"id": i} for i in range(len(self.rulesets))]
        return self.rulesets[int(path.rsplit("/", 1)[1])]

    def get_all(self, path):
        if self.members is None:
            raise GitHubError("GET ...: 404 Not Found")
        return [{"login": m} for m in self.members]


def ruleset(team_id, patterns, enforcement="active"):
    return {"enforcement": enforcement, "rules": [
        {"type": "required_status_checks", "parameters": {}},
        {"type": "pull_request", "parameters": {"required_reviewers": [
            {"reviewer": {"id": team_id, "type": "Team"}, "file_patterns": patterns}]}},
    ]}


class RequiredTeamTest(unittest.TestCase):
    def test_missing_when_ci_file_changed(self):
        p = approved_pr(files=[".buildkite/test_areas/a.yaml", "docker/Dockerfile.rocm", "vllm/x.py"])
        self.assertEqual(missing_team_approvals(p, [CI]),
                         [{"team": "vllm-ci-maintainers", "paths": [".buildkite", "docker"]}])

    def test_root_file_pattern(self):
        p = approved_pr(files=[".pre-commit-config.yaml"])
        self.assertEqual(missing_team_approvals(p, [CI])[0]["paths"], [".pre-commit-config.yaml"])

    def test_satisfied_by_member_case_insensitive(self):
        p = approved_pr(files=[".buildkite/a.yaml"], approvals=["KHLUU"])
        self.assertEqual(missing_team_approvals(p, [CI]), [])

    def test_non_member_approval_does_not_count(self):
        p = approved_pr(files=[".buildkite/a.yaml"], approvals=[REVIEWER, "someone"])
        self.assertTrue(missing_team_approvals(p, [CI]))

    def test_no_ci_files_or_other_repo(self):
        self.assertEqual(missing_team_approvals(approved_pr(files=["vllm/x.py"]), [CI]), [])
        other = approved_pr(repo="Inferact/amd-kernels", files=[".buildkite/a.yaml"])
        self.assertEqual(missing_team_approvals(other, [CI]), [])

    def test_status(self):
        ci = approved_pr(files=[".buildkite/a.yaml"])
        self.assertEqual(compute_status(ci, REVIEWER, [CI]), WAITING_ON_CI)
        self.assertEqual(compute_status(ci, REVIEWER), APPROVED)
        done = approved_pr(files=[".buildkite/a.yaml"], approvals=["khluu"])
        self.assertEqual(compute_status(done, REVIEWER, [CI]), APPROVED)
        rereq = pr(reviews=[("APPROVED", T1)], files=[".buildkite/a.yaml"],
                   rerequests=[(REVIEWER, T2)])
        self.assertEqual(compute_status(rereq, REVIEWER, [CI]), NEEDS_REREVIEW)

    def test_ruleset_patterns(self):
        gh = FakeGitHub([ruleset(7, [".buildkite/**", "docker/**"]),
                         ruleset(7, ["docker/**", "tools/ci/**"]),
                         ruleset(8, ["other/**"]),
                         ruleset(7, ["disabled/**"], enforcement="disabled")])
        self.assertEqual(ruleset_patterns(gh, REPO, 7), [".buildkite/**", "docker/**", "tools/ci/**"])

    def test_load_members_fallback_and_live(self):
        cfg = [{"repo": REPO, "team": "t", "team_id": 7, "members": ["Alice"]}]
        rs = [ruleset(7, [".buildkite/**"])]
        self.assertEqual(load_required_teams(FakeGitHub(rs), cfg)[0].members, {"alice"})
        self.assertEqual(load_required_teams(FakeGitHub(rs, ["Bob"]), cfg)[0].members, {"bob"})
        self.assertEqual(load_required_teams(FakeGitHub([ruleset(8, ["x"])]), cfg), [])


if __name__ == "__main__":
    unittest.main()
