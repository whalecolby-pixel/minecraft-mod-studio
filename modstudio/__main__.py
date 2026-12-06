"""Entry point: ``python -m modstudio``."""

import sys


def main() -> int:
    from modstudio.app import run

    return run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
