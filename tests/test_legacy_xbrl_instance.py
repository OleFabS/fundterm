from fundterm.providers.sec.instances import instance_name


def test_periodic_filing_uses_standalone_instance_matching_taxonomy() -> None:
    index = {
        "directory": {
            "item": [
                {"name": name}
                for name in (
                    "FilingSummary.xml",
                    "nflx-20181231.xml",
                    "nflx-20181231.xsd",
                    "nflx-20181231_lab.xml",
                    "nflx-20181231_pre.xml",
                )
            ]
        }
    }
    assert instance_name(index, "form10k_q418.htm", "10-K") == "nflx-20181231.xml"
