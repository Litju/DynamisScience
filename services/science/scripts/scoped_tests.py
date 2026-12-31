"""Compatibility entry point. Retain evidence under the shared QA policy."""
import argparse
import sys
from qa_run import build_parser, QaRunError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--issue", required=True)
    args, selected = parser.parse_known_args()
    if not selected or any(not item.startswith("tests/") or ".." in item or "\\" in item for item in selected):
        parser.error("Select tests/ paths or node IDs only")
    run = build_parser().parse_args([
        "run", "--issue", args.issue, "--max-scratch-mib", "512",
        "--timeout-seconds", "300", "--", sys.executable, "-m", "pytest", *selected,
    ])
    return run.handler(run)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except QaRunError as error:
        raise SystemExit(str(error))
