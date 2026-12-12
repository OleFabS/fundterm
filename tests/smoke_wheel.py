import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen


def main() -> None:
    python = sys.argv[1]
    with tempfile.TemporaryDirectory() as directory:
        env = {k: v for k, v in os.environ.items() if k != "FUNDTERM_DEV"}
        env.update({"PATH": "/usr/bin:/bin", "BROWSER": "true"})
        log = Path(directory) / "server.log"
        with log.open("w") as output:
            process = subprocess.Popen(
                [python, "-m", "fundterm"], env=env, stdout=output, stderr=output
            )
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError(log.read_text())
                match = re.search(r"http://127\.0\.0\.1:(\d+)", log.read_text())
                if match:
                    base = match.group(0)
                    with urlopen(base + "/api/health", timeout=5) as response:
                        assert response.status == 200
                    with urlopen(base + "/api/llm", timeout=5) as response:
                        assert response.status == 200
                        assert b'"claude"' not in response.read()
                    # Browser-style navigation: the SPA fallback needs an HTML Accept header.
                    navigation = Request(base + "/company/NFLX", headers={"Accept": "text/html"})
                    with urlopen(navigation, timeout=5) as response:
                        assert b"fundterm" in response.read()
                    return
                time.sleep(0.1)
            raise RuntimeError("Wheel startup timeout: " + log.read_text())
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
