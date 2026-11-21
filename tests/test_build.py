import shutil
import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

import pytest

pytest.importorskip("hatchling")
from hatchling.builders.wheel import WheelBuilder


@pytest.fixture
def project(tmp_path):
    shutil.copyfile(Path(__file__).parents[1] / "hatch_build.py", tmp_path / "hatch_build.py")
    (tmp_path / "pyproject.toml").write_text("""
[project]
name = "fundterm"
version = "0.1.0"
dynamic = ["dependencies"]
[tool.fundterm]
runtime = ["alpha==1.0"]
[tool.hatch.metadata.hooks.custom]
path = "hatch_build.py"
[tool.hatch.build.hooks.custom]
path = "hatch_build.py"
[tool.hatch.build.targets.wheel]
packages = ["src/fundterm"]
""")
    package = tmp_path / "src/fundterm"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    return tmp_path


def test_wheel_metadata_pins_transitive_but_not_dev_dependencies(project):
    (project / "uv.lock").write_text("""
[[package]]
name = "alpha"
version = "1.0"
dependencies = [{ name = "beta" }]
[[package]]
name = "beta"
version = "2.0"
dependencies = [{ name = "gamma" }]
[[package]]
name = "gamma"
version = "3.0"
[[package]]
name = "dev-only"
version = "4.0"
""")
    dist = project / "src/fundterm/web/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Packaging test</title>")
    path = next(WheelBuilder(str(project)).build(directory=str(project / "output")))
    with ZipFile(path) as wheel:
        assert "fundterm/web/dist/index.html" in wheel.namelist()
        metadata = BytesParser().parsebytes(wheel.read("fundterm-0.1.0.dist-info/METADATA"))
        assert set(metadata.get_all("Requires-Dist")) == {"alpha==1.0", "beta==2.0", "gamma==3.0"}


def test_wheel_excludes_dev_adapter_per_shipped_config(project):
    shipped = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    excludes = shipped["tool"]["hatch"]["build"]["targets"]["wheel"]["exclude"]
    pyproject = project / "pyproject.toml"
    pyproject.write_text(pyproject.read_text() + f"exclude = {excludes!r}\n")
    (project / "uv.lock").write_text('[[package]]\nname="alpha"\nversion="1.0"\n')
    dist = project / "src/fundterm/web/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    adapter = project / "src/fundterm/llm/dev_claude"
    adapter.mkdir(parents=True)
    (adapter / "agent.py").write_text("")
    path = next(WheelBuilder(str(project)).build(directory=str(project / "output")))
    with ZipFile(path) as wheel:
        names = wheel.namelist()
    assert "fundterm/web/dist/index.html" in names
    assert not any("dev_claude" in name for name in names)


def test_editable_bootstrap_needs_neither_frontend_nor_lock(project):
    path = next(
        WheelBuilder(str(project)).build(directory=str(project / "output"), versions=["editable"])
    )
    assert Path(path).is_file()


def test_distribution_rejects_missing_assets(project):
    (project / "uv.lock").write_text('[[package]]\nname="alpha"\nversion="1.0"\n')
    with pytest.raises(RuntimeError, match="Build frontend first"):
        next(WheelBuilder(str(project)).build(directory=str(project / "output")))
