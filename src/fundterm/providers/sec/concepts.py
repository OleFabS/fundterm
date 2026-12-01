from dataclasses import dataclass


@dataclass(frozen=True)
class Concept:
    metric: str
    statement: str
    kind: str
    gaap: tuple[str, ...]
    ifrs: tuple[str, ...]


CONCEPTS = (
    Concept(
        "revenue",
        "income",
        "flow",
        (
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
        ),
        ("Revenue", "RevenueFromContractsWithCustomers"),
    ),
    Concept(
        "cost_of_revenue",
        "income",
        "flow",
        ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
        ("CostOfSales",),
    ),
    Concept("gross_profit", "income", "flow", ("GrossProfit",), ("GrossProfit",)),
    Concept(
        "operating_income",
        "income",
        "flow",
        ("OperatingIncomeLoss",),
        ("ProfitLossFromOperatingActivities",),
    ),
    Concept(
        "net_income",
        "income",
        "flow",
        ("NetIncomeLoss", "ProfitLoss"),
        ("ProfitLoss", "ProfitLossAttributableToOwnersOfParent"),
    ),
    Concept(
        "eps_basic", "income", "eps", ("EarningsPerShareBasic",), ("BasicEarningsLossPerShare",)
    ),
    Concept(
        "eps_diluted",
        "income",
        "eps",
        ("EarningsPerShareDiluted",),
        ("DilutedEarningsLossPerShare",),
    ),
    Concept("assets", "balance", "instant", ("Assets",), ("Assets",)),
    Concept("current_assets", "balance", "instant", ("AssetsCurrent",), ("CurrentAssets",)),
    Concept("liabilities", "balance", "instant", ("Liabilities",), ("Liabilities",)),
    Concept(
        "current_liabilities",
        "balance",
        "instant",
        ("LiabilitiesCurrent",),
        ("CurrentLiabilities",),
    ),
    Concept(
        "equity",
        "balance",
        "instant",
        (
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        ),
        ("Equity",),
    ),
    Concept(
        "cash",
        "balance",
        "instant",
        ("CashAndCashEquivalentsAtCarryingValue",),
        ("CashAndCashEquivalents",),
    ),
    Concept(
        "operating_cash_flow",
        "cashflow",
        "flow",
        ("NetCashProvidedByUsedInOperatingActivities",),
        ("CashFlowsFromUsedInOperatingActivities",),
    ),
    Concept(
        "investing_cash_flow",
        "cashflow",
        "flow",
        ("NetCashProvidedByUsedInInvestingActivities",),
        ("CashFlowsFromUsedInInvestingActivities",),
    ),
    Concept(
        "financing_cash_flow",
        "cashflow",
        "flow",
        ("NetCashProvidedByUsedInFinancingActivities",),
        ("CashFlowsFromUsedInFinancingActivities",),
    ),
    Concept(
        "capital_expenditure",
        "cashflow",
        "flow",
        ("PaymentsToAcquirePropertyPlantAndEquipment",),
        ("PurchaseOfPropertyPlantAndEquipment", "PaymentsToAcquirePropertyPlantAndEquipment"),
    ),
)
