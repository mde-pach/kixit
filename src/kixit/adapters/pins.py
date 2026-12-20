"""The commit a kixit version's central workflows live at, read from kixit's own release tag."""

from githubkit import GitHub, UnauthAuthStrategy
from githubkit.exception import GitHubException, RequestFailed


class PinError(RuntimeError):
    pass


class GitHubTags:
    def __init__(self, repo: str, client: GitHub[UnauthAuthStrategy] | None = None) -> None:
        self.owner, self.name = repo.split("/")
        self.gh = client or GitHub()
        self._cache: dict[str, str] = {}

    def commit_for(self, version: str) -> str:
        if version not in self._cache:
            try:
                commit = self.gh.rest.repos.get_commit(self.owner, self.name, f"v{version}").parsed_data
            except RequestFailed as error:
                status = error.response.status_code
                raise PinError(
                    f"{self.owner}/{self.name} has no tag v{version} (HTTP {status})"
                    if status in (404, 422)
                    else f"GitHub refused the tag lookup for v{version} (HTTP {status})"
                ) from error
            except GitHubException as error:
                raise PinError(f"can't reach GitHub to look up v{version}: {error}") from error
            self._cache[version] = commit.sha
        return self._cache[version]
