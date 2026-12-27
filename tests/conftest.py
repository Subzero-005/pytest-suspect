from __future__ import annotations

pytest_plugins = ["pytester"]

# Sample projects are run by the end-to-end tests, never collected directly.
collect_ignore_glob = ["fixtures/*"]
