"""Program spectra stored as sparse bitsets.

Every test gets an index. The set of tests that executed a line is a Python
``int`` used as a bitset, so a suite with N tests needs about N/8 bytes per
covered line in the worst case, and nothing at all for unexecuted lines.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

if sys.version_info >= (3, 10):

    def popcount(value: int) -> int:
        """Number of set bits."""
        return value.bit_count()

else:  # pragma: no cover - exercised on Python 3.9 only

    def popcount(value: int) -> int:
        """Number of set bits."""
        return bin(value).count("1")


@dataclass(frozen=True)
class Counts:
    """The four spectrum counts of one code element."""

    ef: int
    ep: int
    nf: int
    np: int


class Spectrum:
    """Which tests executed which lines, plus which tests failed.

    ``coverage`` maps an absolute file path to ``{line: bitset of tests}``.
    """

    def __init__(
        self,
        tests: Iterable[str],
        failed_mask: int,
        passed_mask: int,
        coverage: Mapping[str, Mapping[int, int]],
    ) -> None:
        self.tests: tuple[str, ...] = tuple(tests)
        self.failed_mask = failed_mask
        self.passed_mask = passed_mask
        self.coverage: Mapping[str, Mapping[int, int]] = coverage
        self.total_failed = popcount(failed_mask)
        self.total_passed = popcount(passed_mask)

    @classmethod
    def from_hits(
        cls,
        hits: Mapping[str, Mapping[int, Iterable[str]]],
        passed: Iterable[str],
        failed: Iterable[str],
    ) -> Spectrum:
        """Build a spectrum from ``{file: {line: [test ids]}}``.

        Test ids that are neither passed nor failed (skipped tests, tests that
        were filtered out) are ignored, as are lines no counted test executed.
        """
        failed_set = set(failed)
        passed_set = set(passed) - failed_set
        tests = sorted(passed_set | failed_set)
        index = {test: i for i, test in enumerate(tests)}
        failed_mask = 0
        passed_mask = 0
        for test, i in index.items():
            if test in failed_set:
                failed_mask |= 1 << i
            else:
                passed_mask |= 1 << i
        coverage: dict[str, dict[int, int]] = {}
        for file, lines in hits.items():
            file_cov: dict[int, int] = {}
            for line, contexts in lines.items():
                mask = 0
                for context in contexts:
                    position = index.get(context)
                    if position is not None:
                        mask |= 1 << position
                if mask:
                    file_cov[line] = mask
            if file_cov:
                coverage[file] = file_cov
        return cls(tests, failed_mask, passed_mask, coverage)

    def counts(self, mask: int) -> Counts:
        """Spectrum counts for an element executed by the tests in ``mask``."""
        ef = popcount(mask & self.failed_mask)
        ep = popcount(mask & self.passed_mask)
        return Counts(ef, ep, self.total_failed - ef, self.total_passed - ep)

    def tests_in(self, mask: int) -> list[str]:
        """Test ids whose bit is set in ``mask``, in index order."""
        result = []
        i = 0
        while mask:
            if mask & 1:
                result.append(self.tests[i])
            mask >>= 1
            i += 1
        return result

    def failing_tests(self) -> list[str]:
        return self.tests_in(self.failed_mask)

    def passing_tests(self) -> list[str]:
        return self.tests_in(self.passed_mask)

    def lines(self) -> Iterator[tuple[str, int, int]]:
        """Iterate over ``(file, line, mask)`` for every covered line."""
        for file, lines in self.coverage.items():
            for line, mask in lines.items():
                yield file, line, mask

    def only_failing(self, test: str) -> Spectrum:
        """A view in which ``test`` is the only failing test.

        Other failing tests are dropped (not counted as passing), which lets
        each failure be localized on its own.
        """
        bit = 1 << self.tests.index(test)
        if not bit & self.failed_mask:
            raise ValueError(f"{test!r} is not a failing test")
        return Spectrum(self.tests, bit, self.passed_mask, self.coverage)
