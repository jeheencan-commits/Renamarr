from __future__ import annotations


def pytest_addoption(parser) -> None:
    parser.addoption(
        "--live",
        action="store_true",
        default=False,
        help="run live metadata-provider contract tests",
    )
