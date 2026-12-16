import asyncio
from pathlib import Path

from fundterm.kpi.extract import (
    CHUNK_CHARACTERS,
    Extraction,
    KpiValue,
    chunk,
    extract,
    instructions_for,
)
from fundterm.kpi.text import parse

FIXTURES = Path(__file__).parents[1] / "fixtures" / "filings"


class ScriptedModel:
    """A provider that answers from a table instead of calling a model.

    Keys are (KPI, chunk index) so a test can prove that a KPI missing from the
    first chunk is found in a later one.
    """

    name = "Skript"

    def __init__(self, answers: dict[str, Extraction], *, fail: set[str] | None = None) -> None:
        self.answers = answers
        self.fail = fail or set()
        self.calls: list[str] = []

    async def complete(self, *, instructions, text, schema, context=""):
        name = instructions.splitlines()[-1].removeprefix("- ").strip()
        self.calls.append(name)
        if name in self.fail:
            raise RuntimeError("model down")
        return self.answers.get(name, Extraction(found=False))


def nflx_document():
    return parse((FIXTURES / "nflx_ex991.htm").read_text(encoding="utf-8"))


def test_chunks_cover_the_document_and_stay_small():
    document = nflx_document()
    spans = chunk(document, limit=2000)
    assert spans[0][0] == 0
    assert spans[-1][1] == len(document.text)
    assert all(end - start <= 2000 for start, end in spans)
    assert all(spans[index][1] == spans[index + 1][0] for index in range(len(spans) - 1))


def test_chunk_is_smaller_than_the_filing_by_default():
    document = nflx_document()
    assert len(chunk(document)) > 1
    assert len(document.text) > CHUNK_CHARACTERS


def test_answer_is_taken_as_reported():
    document = parse("<p>Revenue was 12,874 million.</p>")
    model = ScriptedModel(
        {
            "Revenue": Extraction(
                found=True,
                value="12874000000",
                unit="USD",
                row="Revenue",
                column="Q3'26",
            )
        }
    )
    result = asyncio.run(extract(model, document, ["Revenue"], "2026-Q3"))
    assert result == [
        KpiValue(
            name="Revenue",
            found=True,
            value=12_874_000_000,
            unit="USD",
            period="2026-Q3",
            column="Q3'26",
            row="Revenue",
        )
    ]


def test_a_later_chunk_is_used_when_the_first_has_no_answer():
    filler = "<p>Filler text for the first chunk.</p>" * (CHUNK_CHARACTERS // 20)
    document = parse("<p>Intro only.</p>" + filler + "<p>Trips 4,061 million.</p>")
    # The first chunk answers "not found"; the next one finds it.
    answers = iter(
        [
            Extraction(found=False),
            Extraction(found=True, value="4061000000", row="Trips"),
        ]
    )

    class Sequenced(ScriptedModel):
        async def complete(self, **kwargs):
            return next(answers)

    result = asyncio.run(extract(Sequenced({}), document, ["Trips"], "2026-Q3"))
    assert result[0].found and result[0].value == 4_061_000_000


def test_a_kpi_absent_from_the_document_is_not_reported_not_zero():
    document = parse("<p>Revenue only.</p>")
    result = asyncio.run(extract(ScriptedModel({}), document, ["Trips"], "2026-Q3"))
    assert result[0].found is False
    assert result[0].value is None


def test_a_failing_kpi_does_not_discard_the_others():
    document = parse("<p>Revenue 1,000 and Trips 5.</p>")
    model = ScriptedModel(
        {
            "Revenue": Extraction(found=True, value="1000", row="Revenue"),
            "Trips": Extraction(found=True, value="5", row="Trips"),
        },
        fail={"Trips"},
    )
    result = asyncio.run(extract(model, document, ["Revenue", "Trips"], "2026-Q3"))
    assert result[0].found and result[0].value == 1_000
    # A provider failure is not "not reported": the cell must be retried.
    assert result[1].found is False
    assert result[1].error


def test_a_model_failure_on_every_chunk_is_reported_as_a_failure():
    document = parse("<p>Revenue only.</p>")
    result = asyncio.run(
        extract(ScriptedModel({}, fail={"Revenue"}), document, ["Revenue"], "2026-Q3")
    )
    assert result[0].found is False
    assert result[0].error
    assert "model down" in result[0].error


def test_a_hit_from_a_later_chunk_is_merged_with_the_first_answer():
    filler = "<p>Filler text for the first chunk.</p>" * (CHUNK_CHARACTERS // 20)
    document = parse("<p>Intro only.</p>" + filler + "<p>Trips 4,061 million.</p>")
    answers = iter(
        [
            Extraction(found=True, value="", row="Trips"),
            Extraction(found=True, value="4061000000", row="Trips"),
        ]
    )

    class Sequenced(ScriptedModel):
        async def complete(self, **kwargs):
            return next(answers)

    result = asyncio.run(extract(Sequenced({}), document, ["Trips"], "2026-Q3"))
    # The first chunk claimed the row but gave no figure; the later chunk has
    # the value. Neither alone is usable, the merged answer is.
    assert result[0].found and result[0].value == 4_061_000_000


def test_a_failed_chunk_does_not_hide_a_hit_in_a_later_chunk():
    filler = "<p>Filler text for the first chunk.</p>" * (CHUNK_CHARACTERS // 20)
    document = parse("<p>Intro only.</p>" + filler + "<p>Trips 4,061 million.</p>")
    answers = iter([RuntimeError("model down"), Extraction(found=True, value="4061000000")])

    class Sequenced(ScriptedModel):
        async def complete(self, **kwargs):
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer

    result = asyncio.run(extract(Sequenced({}), document, ["Trips"], "2026-Q3"))
    assert result[0].found and result[0].value == 4_061_000_000
    assert result[0].error == ""


def test_each_kpi_is_requested_separately():
    document = parse("<p>x</p>")
    model = ScriptedModel({})
    asyncio.run(extract(model, document, ["Revenue", "Trips"], "2026-Q3"))
    assert model.calls == ["Revenue", "Trips"]


def test_instructions_name_the_period_and_the_kpi():
    text = instructions_for(["Gross Bookings"], "2026-Q3")
    assert "2026-Q3" in text
    assert "Gross Bookings" in text
    assert "in millions" in text


def test_batched_response_matches_names_and_still_reads_every_section():
    from fundterm.llm.openai_compat import strict_schema

    document = parse("<p>Revenue 20 USD, Trips 4.</p><p>" + "x" * CHUNK_CHARACTERS + "</p>")
    calls = []

    class Model:
        async def complete(self, *, instructions, text, schema):
            strict_schema(schema)
            calls.append(text)
            return schema(
                values=[
                    {"name": "Trips", "found": True, "value": 4},
                    {"name": "Unrequested", "found": True, "value": 99},
                    {"name": "Revenue", "found": True, "value": 20, "unit": "USD"},
                ]
                if len(calls) == 1
                else [],
            )

    values = asyncio.run(
        extract(
            Model(),
            document,
            ["Revenue", "Trips", "Absent"],
            "2026-Q3",
            batch_size=8,
            scan_all=True,
        )
    )
    assert [(value.name, value.value, value.found) for value in values] == [
        ("Revenue", 20, True),
        ("Trips", 4, True),
        ("Absent", None, False),
    ]
    assert len(calls) == len(chunk(document))


def test_parallel_scan_overlaps_calls_and_keeps_document_order():
    document = parse("".join(f"<p>{'x' * CHUNK_CHARACTERS}</p>" for _ in range(4)))
    spans = chunk(document)
    active = peak = 0

    class Model:
        async def complete(self, *, instructions, text, schema):
            nonlocal active, peak
            index = next(
                i for i, (start, end) in enumerate(spans) if document.text[start:end] == text
            )
            active += 1
            peak = max(peak, active)
            # Later sections answer first, so a merge by arrival would pick them.
            await asyncio.sleep(0.01 * (len(spans) - index))
            active -= 1
            return Extraction(found=True, value=str(index))

    values = asyncio.run(
        extract(Model(), document, ["Trips"], "2026-Q3", scan_all=True, concurrency=3)
    )
    assert values[0].value == 0
    assert peak == 3
