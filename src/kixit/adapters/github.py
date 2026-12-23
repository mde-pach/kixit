"""Repository settings through the GitHub REST API (githubkit), with the user's own `gh` login."""

import os
import subprocess

from githubkit import GitHub, TokenAuthStrategy
from githubkit.exception import RequestFailed
from githubkit_schemas.latest.types import (
    RepositoryRuleRequiredStatusChecksType,
    RepositoryRulesetConditionsType,
)

from kixit.core.plan import SettingChange
from kixit.core.ports import Repository, SettingsError

ACTIONS_APP_ID = 15368  # the GitHub Actions app: the required check must come from it
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
RULESET = "kixit"
# the report job fails when any other job failed: the one check to require
REQUIRED_CHECK = "report / report"


class GitHubError(SettingsError):
    pass


def token() -> str | None:
    """GH_TOKEN / GITHUB_TOKEN, else the token of the `gh` login. kixit never stores it."""
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        if value := os.environ.get(name):
            return value
    try:
        done = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, check=False, encoding="utf-8"
        )
    except FileNotFoundError:
        return None
    return done.stdout.strip() or None


def _message(error: RequestFailed) -> str:
    """GitHub's own explanation, e.g. "Your current plan does not support GitHub Pages…"."""
    try:
        body = error.response.json()
    except ValueError:
        body = None
    text = body.get("message") if isinstance(body, dict) else None
    return f"{text or error.response.text} (HTTP {error.response.status_code})"


def _missing(error: RequestFailed) -> bool:
    return error.response.status_code == 404


class GitHubApi:
    def __init__(self, client: GitHub[TokenAuthStrategy]) -> None:
        self.gh = client

    @classmethod
    def from_login(cls) -> "GitHubApi | None":
        found = token()
        return cls(GitHub(TokenAuthStrategy(found))) if found else None

    def login(self) -> str | None:
        try:
            return self.gh.rest.users.get_authenticated().parsed_data.login
        except RequestFailed:
            return None

    # -- read --------------------------------------------------------------------------------
    def read_setting(self, repo: Repository, key: str) -> str:
        o, r = repo.owner, repo.name
        try:
            match key:
                case "environment-pypi":
                    return self._environment(o, r)
                case "ruleset-required":
                    return self._ruleset(o, r)
                case "actions-open-prs":
                    perms = self.gh.rest.actions.get_github_actions_default_workflow_permissions_repository(
                        o, r
                    )
                    return "on" if perms.parsed_data.can_approve_pull_request_reviews else "off"
                case "pages-gh-pages":
                    return self._pages(o, r)
        except RequestFailed as error:
            raise GitHubError(f"reading {key}: {_message(error)}") from error
        raise KeyError(key)

    def _environment(self, o: str, r: str) -> str:
        try:
            env = self.gh.rest.repos.get_environment(o, r, "pypi").parsed_data
        except RequestFailed as error:
            if _missing(error):
                return "missing"
            raise
        # no custom policy (any branch or tag may deploy): GitHub has no policy list to give (404)
        policy = env.deployment_branch_policy
        if not policy or not policy.custom_branch_policies:
            return "any ref"
        policies = self.gh.rest.repos.list_deployment_branch_policies(o, r, "pypi").parsed_data
        tags = [p for p in policies.branch_policies if p.type == "tag" and p.name == "v*"]
        return "v* tags only" if tags else "any ref"

    def _ruleset_id(self, o: str, r: str) -> int | None:
        rulesets = self.gh.rest.repos.get_repo_rulesets(o, r).parsed_data
        return next((s.id for s in rulesets if s.name == RULESET), None)

    def _ruleset(self, o: str, r: str) -> str:
        found = self._ruleset_id(o, r)
        if found is None:
            return "missing"
        checks = [
            check.context
            for rule in self.gh.rest.repos.get_repo_ruleset(o, r, found).parsed_data.rules or []
            if rule.type == "required_status_checks"
            for check in getattr(rule.parameters, "required_status_checks", [])
        ]
        return f"require {', '.join(checks)} on the default branch" if checks else "requires no check"

    def _pages(self, o: str, r: str) -> str:
        try:
            source = self.gh.rest.repos.get_pages(o, r).parsed_data.source
        except RequestFailed as error:
            if _missing(error):
                return "off"
            raise
        branch = source.branch if source else "other"
        return "gh-pages branch" if branch == "gh-pages" else f"{branch} branch"

    # -- apply -------------------------------------------------------------------------------
    def apply_setting(self, repo: Repository, key: str) -> None:
        o, r = repo.owner, repo.name
        try:
            match key:
                case "environment-pypi":
                    self._apply_environment(o, r)
                case "ruleset-required":
                    self._apply_ruleset(o, r)
                case "actions-open-prs":
                    current = self.gh.rest.actions.get_github_actions_default_workflow_permissions_repository(
                        o, r
                    )
                    self.gh.rest.actions.set_github_actions_default_workflow_permissions_repository(
                        o,
                        r,
                        default_workflow_permissions=current.parsed_data.default_workflow_permissions,
                        can_approve_pull_request_reviews=True,
                    )
                case "pages-gh-pages":
                    self._apply_pages(o, r)
                case _:
                    raise KeyError(key)
        except RequestFailed as error:
            raise GitHubError(_message(error)) from error

    def _apply_environment(self, o: str, r: str) -> None:
        self.gh.rest.repos.create_or_update_environment(
            o,
            r,
            "pypi",
            deployment_branch_policy={"protected_branches": False, "custom_branch_policies": True},
        )
        if self._environment(o, r) != "v* tags only":
            self.gh.rest.repos.create_deployment_branch_policy(o, r, "pypi", name="v*", type="tag")

    def _apply_ruleset(self, o: str, r: str) -> None:
        rule: RepositoryRuleRequiredStatusChecksType = {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": False,
                "do_not_enforce_on_create": True,
                "required_status_checks": [{"context": REQUIRED_CHECK, "integration_id": ACTIONS_APP_ID}],
            },
        }
        conditions: RepositoryRulesetConditionsType = {
            "ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}
        }
        existing = self._ruleset_id(o, r)
        if existing is None:
            self.gh.rest.repos.create_repo_ruleset(
                o, r, name=RULESET, target="branch", enforcement="active", conditions=conditions, rules=[rule]
            )
        else:
            self.gh.rest.repos.update_repo_ruleset(
                o,
                r,
                existing,
                name=RULESET,
                target="branch",
                enforcement="active",
                conditions=conditions,
                rules=[rule],
            )

    def _apply_pages(self, o: str, r: str) -> None:
        try:
            self.gh.rest.repos.get_branch(o, r, "gh-pages")
        except RequestFailed as error:
            if not _missing(error):
                raise
            commit = self.gh.rest.git.create_commit(o, r, message="gh-pages", tree=EMPTY_TREE, parents=[])
            self.gh.rest.git.create_ref(o, r, ref="refs/heads/gh-pages", sha=commit.parsed_data.sha)
        try:
            self.gh.rest.repos.create_pages_site(o, r, source={"branch": "gh-pages", "path": "/"})
        except RequestFailed as error:
            # 409: already on, by an earlier setup or by GitHub itself right after a gh-pages push
            if error.response.status_code != 409:
                raise
            self.gh.rest.repos.update_information_about_pages_site(
                o, r, source={"branch": "gh-pages", "path": "/"}
            )


class RepositorySettings:
    """The GitHub settings of one repository."""

    title = "GitHub settings"

    def __init__(self, api: GitHubApi, repo: Repository) -> None:
        self.api = api
        self.repo = repo
        self.where = repo.slug

    def read(self, key: str) -> str:
        return self.api.read_setting(self.repo, key)

    def question(self, count: int) -> str:
        login = self.api.login()
        if login is None:
            raise GitHubError("The GitHub token was refused: run `gh auth login` again.")
        return f"Apply the {count} GitHub settings as {login}?"

    def apply(self, change: SettingChange) -> None:
        self.api.apply_setting(self.repo, change.key)
