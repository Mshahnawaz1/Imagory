"""Run from the repository root. Give each UI module its own QApplication.

Replacing Qt's global style can crash when widgets from earlier modules are still
alive. A separate process also keeps fonts, palettes and event queues isolated.
"""

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", action="store_true")
    parser.add_argument("--faces", action="store_true")
    args = parser.parse_args()

    command = [sys.executable, "-m"]
    if args.coverage:
        subprocess.run([*command, "coverage", "erase"], check=True)
        command.extend(
            ["coverage", "run", "--append", "--source=imagory,extensions/faces/imagory_faces", "-m"]
        )
    command.extend(["pytest", "-q", "-ra"])

    suites = ["tests"]
    if args.faces:
        suites.append("extensions/faces/tests")
    subprocess.run([*command, "--ignore=tests/ui", *suites], check=True)
    for module in sorted(Path("tests/ui").glob("test_*.py")):
        print(f"Running {module}", flush=True)
        subprocess.run([*command, str(module)], check=True)


if __name__ == "__main__":
    main()
