"""Load editable KPI templates and match the issuer's SEC industry first."""

import re
from importlib.resources import files

import yaml  # type: ignore[import-untyped]

_TEMPLATES = yaml.safe_load(files(__package__).joinpath("industries.yaml").read_text("utf-8"))


def industry_for(sic_description: str | None, company: str = "") -> str:
    for text in (sic_description, company):
        if text:
            for industry, template in _TEMPLATES.items():
                if template.get("match") and re.search(template["match"], text, re.I):
                    return industry
    return "default"


def template_for(sic_description: str | None, company: str = "") -> list[tuple[str, str]]:
    return list(_TEMPLATES[industry_for(sic_description, company)]["entries"].items())
