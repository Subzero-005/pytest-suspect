"""Measure --suspect overhead on a generated medium-size project.

Usage: python scripts/overhead.py [--modules 40] [--functions 25] [--repeat 3]

Generates a package with ``modules * functions`` functions and one test per
function (plus a few integration tests), then times ``pytest`` with and
without ``--suspect`` and prints the ratio. Target: under 2x.
"""

from __future__ import annotations

import argparse
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FUNC = """
def f{i}(n):
    total = 0
    for k in range(n):
        if k % 3 == 0:
            total += k * {i}
        elif k % 3 == 1:
            total -= k
        else:
            total ^= k
    return total
"""


def generate(root: Path, modules: int, functions: int) -> int:
    pkg = root / "src" / "bench"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    tests = root / "tests"
    tests.mkdir()
    (root / "pytest.ini").write_text("[pytest]\npythonpath = src\n")
    count = 0
    for m in range(modules):
        (pkg / f"mod{m}.py").write_text("".join(FUNC.format(i=i) for i in range(functions)))
        body = [f"from bench import mod{m}\n"]
        for i in range(functions):
            body.append(f"\ndef test_f{i}():\n    assert isinstance(mod{m}.f{i}(200), int)\n")
            count += 1
        body.append(
            "\ndef test_all():\n"
            f"    calls = (getattr(mod{m}, 'f%d' % i)(50) for i in range({functions}))\n"
            "    assert sum(calls) is not None\n"
        )
        count += 1
        (tests / f"test_mod{m}.py").write_text("".join(body))
    return count


def timed(root: Path, *extra: str) -> float:
    start = time.perf_counter()
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *extra],
        cwd=root,
        capture_output=True,
        check=True,
    )
    return time.perf_counter() - start


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modules", type=int, default=40)
    parser.add_argument("--functions", type=int, default=25)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tests = generate(root, args.modules, args.functions)
        timed(root)  # warm caches / bytecode
        plain = statistics.median(timed(root) for _ in range(args.repeat))
        suspect = statistics.median(
            timed(root, "--suspect", "--suspect-no-cache") for _ in range(args.repeat)
        )
    ratio = suspect / plain
    print(f"tests: {tests}")
    print(f"pytest:           {plain:.2f}s")
    print(f"pytest --suspect: {suspect:.2f}s")
    print(f"overhead:         {ratio:.2f}x (target < 2x)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
