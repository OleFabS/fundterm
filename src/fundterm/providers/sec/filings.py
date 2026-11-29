from collections.abc import Awaitable, Callable
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit


def archive_dir(cik: str, accession: str) -> str:
    folder = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{folder}"


def filing_rows(data: dict, cik: str) -> list[dict]:
    accessions = data.get("accessionNumber", [])
    rows = []
    for index, accession in enumerate(accessions):
        row = {
            key: values[index]
            for key, values in data.items()
            if isinstance(values, list) and index < len(values)
        }
        document = row.get("primaryDocument", "")
        row["url"] = f"{archive_dir(cik, accession)}/{document}"
        row["source"] = "SEC"
        rows.append(row)
    return rows


async def expand_filings(data: dict, load_page: Callable[[str], Awaitable[dict]]) -> dict:
    cik = str(data["cik"])
    rows = filing_rows(data["filings"]["recent"], cik)
    for page in data["filings"].get("files", []):
        name = page["name"]
        if "/" in name or "\\" in name or not name.endswith(".json"):
            raise ValueError("Invalid SEC submissions page")
        rows.extend(filing_rows(await load_page(name), cik))
    unique = {row["accessionNumber"]: row for row in rows}
    data["all_filings"] = sorted(
        unique.values(),
        key=lambda row: (row.get("filingDate", ""), row["accessionNumber"]),
        reverse=True,
    )
    return data


class IndexParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []
        self.cells: list[str] = []
        self.current: list[str] | None = None
        self.href = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.cells, self.href = [], ""
        elif tag == "td":
            self.current = []
        elif tag == "a" and self.current is not None:
            href = dict(attrs).get("href") or ""
            url = urlsplit(href)
            if url.path == "/ix":
                href = parse_qs(url.query).get("doc", [""])[0]
            if href.startswith("/Archives/"):
                self.href = href

    def handle_data(self, data: str) -> None:
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self.current is not None:
            self.cells.append("".join(self.current).strip())
            self.current = None
        elif tag == "tr" and len(self.cells) >= 4 and self.href:
            self.rows.append(
                {
                    "type": self.cells[3],
                    "name": self.href.rsplit("/", 1)[-1],
                    "url": urljoin("https://www.sec.gov", self.href),
                }
            )


def parse_index(html: str) -> list[dict]:
    parser = IndexParser()
    parser.feed(html)
    return parser.rows
