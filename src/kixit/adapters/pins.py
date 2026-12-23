"""The commit a kixit version's central workflows live at: its release tag, or for a dev build
(`0.2.2.dev38+g9a25b17ea`, versions from git tags) the commit it was built from."""

import re

from githubkit import GitHub, UnauthAuthStrategy
from githubkit.exception import GitHubException, RequestFailed


class PinError(RuntimeError):
    pass


def ref_for(version: str) -> tuple[str, str]:
    """The git ref to look up, and how to name it in errors."""
    if built := re.search(r"\+g([0-9a-f]{7,40})", version):
        return built[1], f"commit {built[1]}"
    return f"v{version}", f"tag v{version}"


class GitHubTags:
    def __init__(self, repo: str, client: GitHub[UnauthAuthStrategy] | None = None) -> None:
        self.owner, self.name = repo.split("/")
        self.gh = client or GitHub()
        self._cache: dict[str, str] = {}

    def commit_for(self, version: str) -> str:
        if version not in self._cache:
            ref, named = ref_for(version)
            try:
                answer = self.gh.rest.repos.get_commit(self.owner, self.name, ref)
            except RequestFailed as error:
                status = error.response.status_code
                missing = (
                    f"{self.owner}/{self.name} has no {named}"
                    + (": push it, or set KIXIT_PIN to a pushed commit" if ref != f"v{version}" else "")
                    + f" (HTTP {status})"
                )
                raise PinError(
                    missing
                    if status in (404, 422)
                    else f"GitHub refused the lookup of {named} (HTTP {status})"
                ) from error
            except GitHubException as error:
                raise PinError(f"can't reach GitHub to look up {named}: {error}") from error
            self._cache[version] = str(answer.json()["sha"])  # only the sha: no full schema check
        return self._cache[version]
