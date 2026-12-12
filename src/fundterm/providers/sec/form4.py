"""Parse SEC Form 4 insider ownership XML filings."""

import xml.etree.ElementTree as ET
from typing import Any

from fundterm.providers.sec.client import SecClient, SecError

TRANSACTION_LABELS: dict[str, str] = {
    "P": "Purchase",
    "S": "Sale",
    "A": "Grant / Award",
    "M": "Option Exercise",
    "F": "Tax Withholding",
    "G": "Gift",
    "D": "Disposition to Issuer",
    "C": "Conversion",
    "J": "Other",
}


def raw_form4_url(cik: str, accession: str, primary_document: str) -> str:
    """Resolve the raw XML URL for a Form 4 filing, stripping SEC's XSLT viewer prefix."""
    doc = primary_document.strip().lstrip("/")
    if "/" in doc and doc.split("/", 1)[0].lower().startswith("xsl"):
        doc = doc.split("/", 1)[1]
    nodash = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{nodash}/{doc}"


def _text(node: ET.Element | None, path: str) -> str:
    if node is None:
        return ""
    found = node.find(path)
    if found is None or found.text is None:
        return ""
    return found.text.strip()


def _float(raw: str) -> float | None:
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _owner_role(owner: ET.Element | None) -> str:
    if owner is None:
        return ""
    rel = owner.find("reportingOwnerRelationship")
    if rel is None:
        return ""
    title = _text(rel, "officerTitle")
    if title:
        return title
    roles: list[str] = []
    if _text(rel, "isOfficer") in {"1", "true", "True"}:
        roles.append("Officer")
    if _text(rel, "isDirector") in {"1", "true", "True"}:
        roles.append("Director")
    if _text(rel, "isTenPercentOwner") in {"1", "true", "True"}:
        roles.append("10% Owner")
    return ", ".join(roles)


def parse_form4(
    xml_text: str, *, accession: str, filing_date: str, url: str
) -> list[dict[str, Any]]:
    """Extract non-derivative insider transactions from a Form 4 XML document."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    owner = root.find("reportingOwner")
    insider = _text(owner, "reportingOwnerId/rptOwnerName") or "Unknown"
    role = _owner_role(owner)

    transactions: list[dict[str, Any]] = []
    for txn in root.findall(".//nonDerivativeTransaction"):
        tx_date = _text(txn, "transactionDate/value") or filing_date
        code = _text(txn, "transactionCoding/transactionCode").upper()
        shares = _float(_text(txn, "transactionAmounts/transactionShares/value"))
        price = _float(_text(txn, "transactionAmounts/transactionPricePerShare/value"))
        ad_code = _text(txn, "transactionAmounts/transactionAcquiredDisposedCode/value").upper()
        shares_after = _float(
            _text(txn, "postTransactionAmounts/sharesOwnedFollowingTransaction/value")
        )
        value = round(shares * price, 2) if (shares is not None and price is not None) else None
        transactions.append(
            {
                "date": tx_date,
                "filing_date": filing_date,
                "insider": insider,
                "role": role,
                "code": code,
                "action": TRANSACTION_LABELS.get(code, code or "Transaction"),
                "acquired_disposed": ad_code,
                "shares": shares,
                "price": price,
                "value": value,
                "shares_after": shares_after,
                "accession": accession,
                "url": url,
            }
        )
    return transactions


async def fetch_insider_transactions(
    sec: SecClient, cik: str, filings: list[dict], *, limit: int = 12
) -> list[dict[str, Any]]:
    """Fetch and parse recent Form 4 filings for an issuer."""
    form4s = [
        f
        for f in filings
        if str(f.get("form", "")).upper() in {"4", "4/A"}
        and f.get("accessionNumber")
        and f.get("primaryDocument")
    ][:limit]

    all_txns: list[dict[str, Any]] = []
    for filing in form4s:
        accession = str(filing["accessionNumber"])
        filing_date = str(filing.get("filingDate") or "")
        primary = str(filing["primaryDocument"])
        url = raw_form4_url(cik, accession, primary)
        try:
            response = await sec.get(url)
        except SecError:
            continue
        all_txns.extend(
            parse_form4(response.text, accession=accession, filing_date=filing_date, url=url)
        )

    all_txns.sort(
        key=lambda item: (item.get("date") or "", item.get("filing_date") or ""), reverse=True
    )
    return all_txns
