import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

import pytest

pytest.importorskip("hatchling")
from hatchling.builders.wheel import WheelBuilder

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    index = ROOT / "src/fundterm/web/dist/index.html"
    if not index.exists():
        pytest.skip("Frontend assets not built (run npm --prefix frontend run build first)")
    out_dir = tmp_path_factory.mktemp("release-wheel")
    return Path(next(WheelBuilder(str(ROOT)).build(directory=str(out_dir))))


def test_release_wheel_excludes_dev_claude_and_includes_frontend(built_wheel: Path) -> None:
    with ZipFile(built_wheel) as wheel:
        names = wheel.namelist()
    assert "fundterm/web/dist/index.html" in names
    assert not any("dev_claude" in name for name in names)

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    sdist_exclude = pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["exclude"]
    assert any("dev_claude" in entry for entry in sdist_exclude)


def test_release_wheel_pins_every_locked_runtime_dependency(built_wheel: Path) -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    direct = pyproject["tool"]["fundterm"]["runtime"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    packages = {pkg["name"]: pkg for pkg in lock["package"]}

    expected: dict[str, str] = {}
    pending = [req.split("==")[0] for req in direct]
    while pending:
        name = pending.pop()
        if name in expected:
            continue
        pkg = packages[name]
        expected[name] = f"{name}=={pkg['version']}"
        pending.extend(dep["name"] for dep in pkg.get("dependencies", []))

    with ZipFile(built_wheel) as wheel:
        metadata_files = [n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")]
        assert len(metadata_files) == 1
        metadata = BytesParser().parsebytes(wheel.read(metadata_files[0]))
        requires = set(metadata.get_all("Requires-Dist") or [])

    assert requires == set(expected.values())
    assert all("==" in req for req in requires)
    for dev_only in ("pytest", "ruff", "mypy"):
        assert not any(req.startswith(f"{dev_only}==") for req in requires)


def test_release_notice_license_readme_and_yahoo_disclaimer() -> None:
    assert (ROOT / "LICENSE").is_file()
    notice = (ROOT / "NOTICE").read_text()
    assert "fundterm" in notice
    assert "OpenBB" in notice

    readme = (ROOT / "README.md").read_text()
    assert "Yahoo" in readme and "personal use" in readme.lower()
    assert "Claude" in readme and "not" in readme.lower()
    assert "uvx" in readme

    # Verify any file adopting OpenBB source carries a copyright & modification notice.
    for py_file in (ROOT / "src").rglob("*.py"):
        content = py_file.read_text()
        if "openbb" in content.lower():
            assert "copyright" in content.lower()
            assert "modified" in content.lower()

    frontend_text = (ROOT / "frontend/src/text.ts").read_text()
    assert "Yahoo data is for personal use only" in frontend_text
