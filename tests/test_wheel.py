import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

import pytest


def test_wheel_assets_exclusions_and_runtime_pins():
    wheels = list(Path("dist").glob("fundterm-*.whl"))
    if not wheels:
        pytest.skip("Build the wheel before running the packaging contract test")
    lock = tomllib.loads(Path("uv.lock").read_text())
    packages = {row["name"]: row for row in lock["package"]}
    project = tomllib.loads(Path("pyproject.toml").read_text())
    pending = [pin.split("==")[0] for pin in project["tool"]["fundterm"]["runtime"]]
    expected = set()
    while pending:
        package = packages[pending.pop()]
        requirement = f"{package['name']}=={package['version']}"
        if requirement in expected:
            continue
        expected.add(requirement)
        pending.extend(row["name"] for row in package.get("dependencies", []))
    with ZipFile(max(wheels, key=lambda path: path.stat().st_mtime)) as wheel:
        names = wheel.namelist()
        assert "fundterm/web/dist/index.html" in names
        metadata = BytesParser().parsebytes(
            wheel.read(next(name for name in names if name.endswith(".dist-info/METADATA")))
        )
        requires = metadata.get_all("Requires-Dist", [])
        assert set(requires) == expected
