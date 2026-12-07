"""CI check: the studio's Java downloader works on this operating system.

    python tools/check_java_download.py 21
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(major: int) -> int:
    os.environ["MODSTUDIO_CACHE_DIR"] = tempfile.mkdtemp(prefix="studio-java-")
    from modstudio.core import java_installer, jdk

    seen = set()

    def progress(done: int, total: int, label: str) -> None:
        if label not in seen:
            seen.add(label)
            print(label, flush=True)

    home = java_installer.install_java(major, progress)
    print("Installed at", home)
    info = jdk.probe_jdk(home)
    print("Probe:", info)
    if not info or info["major"] != major:
        print("WRONG JAVA")
        return 1
    # A second call must reuse the install, not download again.
    assert java_installer.install_java(major) == home
    print(subprocess.run([str(jdk.java_executable(home)), "-version"], capture_output=True, text=True).stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 21))
