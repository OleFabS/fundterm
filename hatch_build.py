import os
import subprocess
import tomllib
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface
from hatchling.metadata.plugin.interface import MetadataHookInterface


class CustomMetadataHook(MetadataHookInterface):
    def update(self, metadata):
        config = tomllib.loads((Path(self.root) / "pyproject.toml").read_text())
        metadata["dependencies"] = config["tool"]["fundterm"]["runtime"]


def runtime_pins(root):
    config = tomllib.loads((root / "pyproject.toml").read_text())
    direct = config["tool"]["fundterm"]["runtime"]
    lock = tomllib.loads((root / "uv.lock").read_text())
    packages = {}
    for package in lock["package"]:
        if package["name"] in packages:
            raise RuntimeError("Multiple locked versions need explicit marker handling")
        packages[package["name"]] = package
    pending = [requirement.split("==")[0] for requirement in direct]
    pins = {}
    while pending:
        name = pending.pop()
        if name in pins:
            continue
        package = packages[name]
        pins[name] = f"{name}=={package['version']}"
        pending.extend(dep["name"] for dep in package.get("dependencies", []))
    return sorted(set(pins.values()) - set(direct))


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if version == "editable":
            return
        if os.environ.get("FUNDTERM_BUILD_FRONTEND") == "1":
            subprocess.run(["npm", "ci", "--prefix", "frontend"], cwd=self.root, check=True)
            subprocess.run(
                ["npm", "run", "build", "--prefix", "frontend"], cwd=self.root, check=True
            )
        if self.target_name == "wheel":
            build_data["dependencies"].extend(runtime_pins(Path(self.root)))
            index = Path(self.root) / "src/fundterm/web/dist/index.html"
            if not index.exists():
                raise RuntimeError("Build frontend first: FUNDTERM_BUILD_FRONTEND=1 uv build")
