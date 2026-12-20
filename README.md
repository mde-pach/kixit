# kixit

CI, releases and docs for a Python library, written once and kept up to date by Dependabot.

```
uvx kixit python-lib
```

## Test services

The tests job runs on every Python × OS your classifiers claim. When your tests need services
(a compose file, containers declared in `ci.yml`, or Testcontainers), those exist on the Linux
runners only. macOS and Windows runners run the same `pytest`, with no services.

kixit stops there: what the tests do without services is your call. One way is
[pytest-fixturised-marker](https://github.com/mde-pach/pytest-fixturised-marker): put the mark on
the fixture that reaches the service, and every test using it, directly or through other
fixtures, inherits it. The tests themselves carry nothing.

```python
import sys

import pytest

needs_services = pytest.mark.skipif(sys.platform != "linux", reason="services run on Linux runners only")


@needs_services
@pytest.fixture
def database() -> Connection:
    return connect(host="localhost", port=5432)
```

Any mark works the same way: mark the fixture `docker` instead, and `pytest -m "not docker"` runs
locally without starting anything.
