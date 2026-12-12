"""English display labels and messages."""

import json

ACCOUNTS_PAYABLE = "Accounts Payable"
ACCOUNTS_PAYABLE_MULTIPLIED_BY_365_DIVIDED_BY_COST_OF_REVENUES = (
    "Accounts payable multiplied by 365, divided by cost of revenues"
)
ACCOUNTS_RECEIVABLE = "Accounts Receivable"
ACCOUNTS_RECEIVABLE_MULTIPLIED_BY_365_DIVIDED_BY_REVENUE = (
    "Accounts receivable multiplied by 365, divided by revenue"
)
ACQUISITIONS = "Acquisitions"
ADJUSTED_FOR_SPLITS_THROUGH_THE_VALUATION_DATE = "Adjusted for splits through the valuation date"
ADR_RATIO_UNAVAILABLE = "ADR ratio unavailable"
AND = " and "
ASSET_TURNOVER = "Asset Turnover"
AVAILABLE_FROM_GAAP_ITEMS_IN_FINANCIALS = " Available from GAAP items in Financials: "
AVAILABLE_FROM_XBRL = " Available from XBRL: "
AVERAGE_WEIGHTED_BY_DAYS_IN_EACH_QUARTER = "Average weighted by days in each quarter"
BASIC_EPS = "Basic EPS"
BASIC_WEIGHTED_AVERAGE_SHARES = "Basic Weighted Average Shares"
CAPITAL_EXPENDITURES = "Capital Expenditures"
CASH_AND_CASH_EQUIVALENTS = "Cash and Cash Equivalents"
CASH_AND_SHORT_TERM_INVESTMENTS = "Cash and Short-Term Investments"
CASH_PLUS_SHORT_TERM_INVESTMENTS = "Cash plus short-term investments"
CHATGPT_SESSION_EXPIRED = "ChatGPT session expired. Sign in again."
CHATGPT_USAGE_LIMIT_REACHED = "ChatGPT subscription usage limit reached."
CHANGE_IN_CASH = "Change in Cash"
CHANGE_IN_WORKING_CAPITAL = "Change in Working Capital"
CLAUDE_CLI_MISSING = (
    "Install the Claude CLI so the `claude` command is available, or choose another provider."
)
CLAUDE_CODE_IS_AVAILABLE_ONLY_IN_THE_DEVELOPMENT_CHECKOUT = (
    "Claude Code is available only in the development checkout."
)
CLAUDE_COULD_NOT_START = "Claude could not start."
CLAUDE_DEV_DISABLED = "Claude Code is saved. Start the server with FUNDTERM_DEV=1 to use it."
CLAUDE_FAILED = "Claude request failed: {}"
CLAUDE_RETURNED_AN_EMPTY_RESPONSE = "Claude returned an empty response."
CLAUDE_RETURNED_AN_INVALID_JSON_RESPONSE = "Claude returned an invalid JSON response."
CLAUDE_RETURNED_INVALID_JSON = "Claude returned invalid JSON."
CLAUDE_TIMED_OUT = "Claude timed out."
CLOSING_PRICE_IN_TRADING_CURRENCY = "Closing Price in Trading Currency"
CONFIRM_THE_KPI_LIST_FIRST = "Confirm the KPI list first."
CONNECT_OPENROUTER_FIRST = "Connect OpenRouter or enter an API key first."
CONSENSUS_EPS_GROWTH_FROM_THE_CURRENT_FISCAL_YEAR_TO_THE_NEXT = (
    "Consensus EPS growth from the current fiscal year to the next"
)
CONSOLIDATED_REVENUE_MINUS_OTHER_MEMBERS = "Consolidated revenue minus other members"
CONSOLIDATED_TOTAL = "Consolidated Total"
CONVERSION_TEMPORARILY_UNAVAILABLE = "Conversion temporarily unavailable."
CONVERSION_TO_REPORTING_CURRENCY_PER_ORDINARY_SHARE = (
    "Conversion to reporting currency per ordinary share"
)
COST_OF_REVENUES = "Cost of Revenues"
CUBE_ROOT_OF_CURRENT_VALUE_DIVIDED_BY_THE_VALUE_THREE_YEARS = (
    "Cube root of current value divided by the value three years ago, minus one"
)
CURRENCY = "Currency"
CURRENT_ASSETS = "Current Assets"
CURRENT_ASSETS_DIVIDED_BY_CURRENT_LIABILITIES = "Current assets divided by current liabilities"
CURRENT_PORTION_PLUS_SHORT_TERM_BORROWINGS = "Current portion plus short-term borrowings"
CURRENT_SHARE_COUNT_MINUS_PRIOR_YEAR_COUNT_DIVIDED_BY_PRIOR = (
    "Current share count minus prior-year count, divided by prior-year count"
)
CURRENT_VALUE_MINUS_PRIOR_YEAR_VALUE_DIVIDED_BY_PRIOR_YEAR = (
    "Current value minus prior-year value, divided by prior-year value"
)
DAYS = "Days"
DEBT = "Debt"
DEBT_DIVIDED_BY_EQUITY = "Debt divided by equity"
DEBT_EQUITY = "Debt / Equity"
DEBT_ISSUANCE = "Debt Issuance"
DEBT_MINUS_CASH_AND_SHORT_TERM_INVESTMENTS = "Debt minus cash and short-term investments"
DEBT_REPAYMENT = "Debt Repayment"
DEFERRED_REVENUE = "Deferred Revenue"
DEFERRED_TAXES = "Deferred Taxes"
DENOMINATOR_IS_ZERO = "Denominator is zero."
DENOMINATOR_IS_ZERO_OR_NEGATIVE = "Denominator is zero or negative."
DEPOSITS = "Deposits"
DEPRECIATION_AND_AMORTIZATION = "Depreciation and Amortization"
DILUTED_EPS = "Diluted EPS"
DILUTED_SHARES = "Diluted Shares"
DILUTED_SHARES_OUTSTANDING = "Diluted Shares Outstanding"
DILUTED_SHARES_YEAR_OVER_YEAR = "Diluted Shares · Year over Year"
DILUTED_SHARE_COUNT_UNAVAILABLE_FOR_THE_SAME_PERIOD = (
    "Diluted share count unavailable for the same period"
)
DILUTED_WEIGHTED_AVERAGE_SHARES = "Diluted Weighted Average Shares"
DIVIDENDS_PAID = "Dividends Paid"
DIVIDENDS_PAID_DIVIDED_BY_NET_INCOME = "Dividends paid divided by net income"
DIVIDENDS_PER_TRADED_SHARE_LTM = "Dividends per Traded Share (LTM)"
DIVIDEND_PER_SHARE = "Dividend per Share"
DIVIDEND_YIELD = "Dividend Yield"
DOCUMENT_IS_NOT_STORED = "Document is not stored."
EARNINGS_REPORT_SELECTION = "Selected from the earnings report ({}, {})."
EARNINGS_REPORT_UNAVAILABLE = "No earnings report for {}."
EBITDA_DIVIDED_BY_REVENUE = "EBITDA divided by revenue"
EBITDA_MARGIN = "EBITDA Margin"
EFFECTIVE_TAX_RATE = "Effective Tax Rate"
EFFECT_OF_EXCHANGE_RATES = "Effect of Exchange Rates"
EFFICIENCY = "Efficiency"
ENDING_VALUE_IS_NEGATIVE = "Ending value is negative."
ENTERPRISE_VALUE_DIVIDED_BY_REPORTED_LTM_EBITDA = "Enterprise value divided by reported LTM EBITDA"
ENTERPRISE_VALUE_DIVIDED_BY_REPORTED_LTM_REVENUE = (
    "Enterprise value divided by reported LTM revenue"
)
ENTERPRISE_VALUE_DIVIDED_BY_TIME_WEIGHTED_REVENUE_CONSENSUS = (
    "Enterprise value divided by time-weighted revenue consensus for the next twelve months"
)
ENTER_A_VALID_EMAIL_ADDRESS = "Enter a valid email address"
ENTER_AN_API_KEY_FOR_THE_PROVIDER = "Enter an API key for the provider."
EPS_GROWTH_FROM_THE_CURRENT_FISCAL_YEAR_TO_THE_NEXT = (
    "EPS growth from the current fiscal year to the next"
)
EQUITY_PLUS_NET_DEBT = "Equity plus net debt"
EV_SALES = "EV/Sales"
EXCHANGE_RATE = "Exchange Rate"
EXCHANGE_RATE_UNAVAILABLE = "Exchange rate {}/{} unavailable"
FCF_MARGIN = "FCF Margin"
FCF_YIELD = "FCF Yield"
FEE_EXPENSE = "Fee Expense"
FEE_INCOME = "Fee Income"
FEE_INCOME_MINUS_FEE_EXPENSE = "Fee income minus fee expense"
FINANCING_CASH_FLOW = "Financing Cash Flow"
FISCAL_YEAR = "FY {}"
FISCAL_YEAR_ENDING = "Fiscal year ended {}"
FISCAL_YEAR_PLUS_CURRENT_YEAR_TO_DATE_MINUS_COMPARABLE_PRIOR = (
    "Fiscal year plus current year to date minus comparable prior year to date"
)
FORM_6_K_WITH_QUARTERLY_RESULTS_FILED = "Form 6-K with quarterly results filed"
FORWARD_EV_SALES = "Forward EV/Sales"
FORWARD_P_E = "Forward P/E"
FORWARD_P_E_DIVIDED_BY_ESTIMATED_EPS_GROWTH_IN_PERCENT = (
    "Forward P/E divided by estimated EPS growth in percent"
)
FOUR_CONSECUTIVE_QUARTERLY_VALUES_ARE_REQUIRED = "Four consecutive quarterly values are required."
FREE_CASH_FLOW = "Free Cash Flow"
FREE_CASH_FLOW_DIVIDED_BY_REVENUE = "Free cash flow divided by revenue"
GENERAL_AND_ADMINISTRATIVE = "General and Administrative"
GOODWILL = "Goodwill"
GROSS_MARGIN = "Gross Margin"
GROSS_PROFIT = "Gross Profit"
GROSS_PROFIT_DIVIDED_BY_REVENUE = "Gross profit divided by revenue"
GROSS_PROFIT_MINUS_OPERATING_PROFIT = "Gross profit minus operating profit"
GROWTH = "Growth"
HISTORICAL_CLOSING_PRICE_UNAVAILABLE = "Historical closing price unavailable"
INCOME_BEFORE_TAXES = "Income Before Taxes"
INCOME_TAXES = "Income Taxes"
INCOME_TAXES_DIVIDED_BY_PRETAX_INCOME = "Income taxes divided by pretax income"
INCOMPLETE_SEGMENT_BREAKDOWN = "The company does not report a complete breakdown for {}."
INTANGIBLE_ASSETS = "Intangible Assets"
INTEREST_COVERAGE = "Interest Coverage"
INTEREST_EXPENSE = "Interest Expense"
INTEREST_INCOME = "Interest Income"
INVALID_BASE_URL = "Invalid base URL"
INVALID_CLAUDE_EFFORT = "FUNDTERM_CLAUDE_EFFORT must be low, medium, high, xhigh, or max."
INVALID_JSON_RESPONSE_FROM_THE_SEC = "Invalid JSON response from the SEC."
INVALID_SERIES_VALUE = "Invalid series value"
INVALID_TICKER = "Invalid ticker"
INVALID_XBRL_FILE_FROM_THE_SEC = "Invalid XBRL file from the SEC."
INVALID_XBRL_INSTANCE_FROM_THE_SEC = "Invalid XBRL instance from the SEC."
INVENTORY = "Inventory"
INVENTORY_MULTIPLIED_BY_365_DIVIDED_BY_COST_OF_REVENUES = (
    "Inventory multiplied by 365, divided by cost of revenues"
)
INVESTED_CAPITAL = "Invested Capital"
INVESTING_CASH_FLOW = "Investing Cash Flow"
KPI_COLUMN_PERIOD_MISMATCH = "The “{}” column header does not refer to {}."
KPI_EVIDENCE_MISSING = "Missing from KPI evidence: {}."
KPI_HEADER_QUARTERS = "Found {} of {} quarters in document headers."
KPI_LIST_LIMIT = "The KPI list can contain up to {} metrics."
KPI_LIST_TEMPORARILY_UNAVAILABLE = "KPI list temporarily unavailable."
KPI_MODEL_VALUE_MISSING = "{} · {}: The model returned no value."
KPI_PROPOSAL_TRUNCATED = " The proposal was shortened from {} to {} metrics."
KPI_SECTION_ROW_MISMATCH = "The section and row do not appear together in the document."
KPI_SECTION_UNAVAILABLE = "{}: No usable section found."
KPI_VALUES_TEMPORARILY_UNAVAILABLE = "KPI values temporarily unavailable."
KPI_VALUE_COLUMN_MISMATCH = "The value does not appear under “{}” for {}."
LATEST_QUARTERLY_SHARE_COUNT = "Latest quarterly share count"
LATEST_QUARTERLY_SHARE_COUNT_UNAVAILABLE = "Latest quarterly share count unavailable."
LEASE_LIABILITIES = "Lease Liabilities"
LEVERAGE_AND_LIQUIDITY = "Leverage and Liquidity"
LOANS = "Loans"
LONG_TERM_DEBT = "Long-Term Debt"
LONG_TERM_DEBT_INCLUDING_CURRENT_PORTION = "Long-Term Debt Including Current Portion"
LONG_TERM_DEBT_PLUS_SHORT_TERM_BORROWINGS = "Long-term debt plus short-term borrowings"
LONG_TERM_INVESTMENTS = "Long-Term Investments"
LONG_TERM_LOANS_PLUS_LONG_TERM_BONDS = "Long-term loans plus long-term bonds"
LTM_BRIDGE = "FY {} + {}M {} − {}M {}"
LTM_THROUGH = "LTM through {}"
MARGIN_REQUIRES_A_MONETARY_VALUE = "Margin requires a monetary value"
MARKET_CAP = "Market Cap"
MARKET_CAP_DIVIDED_BY_LATEST_REPORTED_EQUITY = "Market cap divided by latest reported equity"
MARKET_CAP_DIVIDED_BY_REPORTED_LTM_REVENUE = "Market cap divided by reported LTM revenue"
MARKET_CAP_PLUS_DEBT_MINUS_CASH_AND_SHORT_TERM_INVESTMENTS = (
    "Market cap plus debt minus cash and short-term investments"
)
METRIC_BY_SEGMENT = "{} by Segment"
MODEL_EMPTY_RESPONSE = "{} returned an empty response."
MODEL_EMPTY_RESPONSE_REASON = "{} returned an empty response ({})."
MODEL_INVALID_JSON = "{} returned invalid JSON."
MODEL_SCHEMA_MISMATCH = "{} returned a response that does not match the expected schema."
MODEL_TIMEOUT = "{} timed out."
MODEL_UNREACHABLE = "{} is unreachable: {}"
NEGATIVE_EARNINGS = "Negative earnings"
NET_DEBT = "Net Debt"
NET_DEBT_DIVIDED_BY_EBITDA = "Net debt divided by EBITDA"
NET_DEBT_EBITDA = "Net Debt / EBITDA"
NET_FEE_INCOME = "Net Fee Income"
NET_INCOME = "Net Income"
NET_INCOME_ATTRIBUTABLE_TO_SHAREHOLDERS = "Net Income Attributable to Shareholders"
NET_INCOME_DIVIDED_BY_EQUITY_AT_PERIOD_END = "Net income divided by equity at period end"
NET_INCOME_DIVIDED_BY_REVENUE = "Net income divided by revenue"
NET_INCOME_DIVIDED_BY_TOTAL_ASSETS_AT_PERIOD_END = (
    "Net income divided by total assets at period end"
)
NET_INTEREST_INCOME = "Net Interest Income"
NET_INTEREST_INCOME_PLUS_NONINTEREST_INCOME = "Net interest income plus noninterest income"
NET_MARGIN = "Net Margin"
NONCONTROLLING_INTERESTS = "Noncontrolling Interests"
NONINTEREST_EXPENSE = "Noninterest Expense"
NONINTEREST_INCOME = "Noninterest Income"
NOT_APPLICABLE_TO_BANKS = "Not applicable to banks"
NO_DOCUMENT_IN_THE_FILING_INDEX = "No document in the filing index."
NO_EARNINGS_REPORT_FOUND = "No earnings report found."
NO_LANGUAGE_MODEL_CONFIGURED = "No language model configured."
NO_MATCHING_FORM_6_K_FOUND_PERIOD_END_PLUS_60_DAYS = (
    "No matching Form 6-K found · period end plus 60 days"
)
NO_MATCHING_METRIC_IN_THE_KPI_LIST = "No matching metric in the KPI list."
NO_PROVIDER_CONFIGURED = "No provider configured."
NO_QUARTERLY_DATA = "Quarterly values from Yahoo or Form 6-K are unavailable."
NO_QUARTERLY_VALUES_FROM_YAHOO = "No quarterly values from Yahoo."
NO_USABLE_XBRL_FINANCIAL_DATA_FROM_THE_SEC = "No usable XBRL financial data from the SEC."
NO_VALUE_FOR_THIS_PERIOD = "No value for this period"
OPERATING_CASH_FLOW = "Operating Cash Flow"
OPERATING_CASH_FLOW_MINUS_ABSOLUTE_CAPITAL_EXPENDITURES = (
    "Operating cash flow minus absolute capital expenditures"
)
OPERATING_CASH_FLOW_MINUS_CAPITAL_EXPENDITURES = "Operating cash flow minus capital expenditures"
OPERATING_LEASE_RIGHT_OF_USE_ASSETS = "Operating Lease Right-of-Use Assets"
OPERATING_MARGIN = "Operating Margin"
OPERATING_PROFIT = "Operating Profit"
OPERATING_PROFIT_AFTER_EFFECTIVE_TAXES_DIVIDED_BY_INVESTED = (
    "Operating profit after effective taxes divided by invested capital at period end"
)
OPERATING_PROFIT_BY_SEGMENT = "Operating Profit by Segment"
OPERATING_PROFIT_DIVIDED_BY_INTEREST_EXPENSE = "Operating profit divided by interest expense"
OPERATING_PROFIT_DIVIDED_BY_REVENUE = "Operating profit divided by revenue"
OPERATING_PROFIT_PLUS_DEPRECIATION_AND_AMORTIZATION = (
    "Operating profit plus depreciation and amortization"
)
ORDINARY_SHARES_OUTSTANDING = "Ordinary Shares Outstanding"
ORDINARY_SHARES_PER_TRADED_SHARE = "Ordinary Shares per Traded Share"
OTHER_CURRENT_ASSETS = "Other Current Assets"
OTHER_CURRENT_LIABILITIES = "Other Current Liabilities"
OTHER_FINANCING_CASH_FLOW = "Other Financing Cash Flow"
OTHER_INCOME = "Other Income"
OTHER_INVESTING_CASH_FLOW = "Other Investing Cash Flow"
OTHER_NONCURRENT_ASSETS = "Other Noncurrent Assets"
OTHER_NONCURRENT_LIABILITIES = "Other Noncurrent Liabilities"
OTHER_OPERATING_CASH_FLOW = "Other Operating Cash Flow"
OTHER_OPERATING_EXPENSES = "Other Operating Expenses"
OTHER_RECONCILIATION = "Other (Reconciliation)"
PAYMENTS_FOR_SHARE_REPURCHASES_IN_REPORTING_CURRENCY = (
    "Payments for share repurchases in reporting currency"
)
PAYOUT_RATIO = "Payout Ratio"
PDF_AND_IMAGE_DOCUMENTS_ARE_UNSUPPORTED = "PDF and image documents are unsupported."
PERIOD_MISMATCH = "{}: The document reports {}, while the financial data reports {} for {}."
PER_SHARE_CONVERSION_REQUIRES_A_MONETARY_VALUE = "Per-share conversion requires a monetary value"
PRETAX_INCOME = "Pretax Income"
PRICE_DIVIDED_BY_TIME_WEIGHTED_EPS_CONSENSUS_FOR_THE_NEXT = (
    "Price divided by time-weighted EPS consensus for the next twelve months"
)
PRICE_ON_THE_CONSENSUS_SHARE_BASIS = "Price on the consensus share basis"
PRICE_PER_ORDINARY_SHARE_DIVIDED_BY_REPORTED_DILUTED_LTM_EPS = (
    "Price per ordinary share divided by reported diluted LTM EPS"
)
PRICE_PER_ORDINARY_SHARE_IN_REPORTING_CURRENCY = "Price per ordinary share in reporting currency"
PRICE_PER_ORDINARY_SHARE_MULTIPLIED_BY_ORDINARY_SHARES = (
    "Price per ordinary share multiplied by ordinary shares outstanding"
)
PRICE_PER_UNIT_OF_EPS_CONSENSUS = "Price per unit of EPS consensus"
PRIOR_QUARTER_VALUE_UNAVAILABLE = "Prior-quarter value unavailable"
PRIOR_YEAR = " (prior year)"
PRIOR_YEAR_VALUE_UNAVAILABLE = "Prior-year value unavailable"
PROFITABILITY = "Profitability"
PROPERTY_PLANT_AND_EQUIPMENT = "Property, Plant and Equipment"
PROVIDER_HTTP_STATUS = "The provider returned HTTP {}."
PROVISION_FOR_CREDIT_LOSSES = "Provision for Credit Losses"
PURCHASES_OF_INVESTMENTS = "Purchases of Investments"
P_B = "P/B"
P_E = "P/E"
P_S = "P/S"
QUARTERLY_DATA_FROM_YAHOO_IS_UNAVAILABLE = "Quarterly data from Yahoo is unavailable."
QUARTER_ENDING = "Quarter ended {}"
QUOTE_NOT_FOUND_IN_THE_DOCUMENT = "Quote not found in the document."
RATIOS = "Ratios"
RATIOS_TEMPORARILY_UNAVAILABLE = "Ratios temporarily unavailable."
RECONCILIATION = "Reconciliation"
REPORTED_FISCAL_YEAR_VALUE = "Reported fiscal-year value"
REPORTED_LTM_FREE_CASH_FLOW_DIVIDED_BY_MARKET_CAP = (
    "Reported LTM free cash flow divided by market cap"
)
REPORTING_CURRENCY_UNAVAILABLE = "Reporting currency unavailable"
RESEARCH_AND_DEVELOPMENT = "Research and Development"
RESULT_IS_NOT_FINITE = "Result is not finite."
RETURNS = "Returns"
REVENUE_BY_COUNTRY = "Revenue by Country"
REVENUE_BY_GEOGRAPHY = "Revenue by Geography"
REVENUE_BY_PRODUCT_OR_PLATFORM = "Revenue by Product or Platform"
REVENUE_BY_SEGMENT = "Revenue by Segment"
REVENUE_CONSENSUS_CURRENCY_DIFFERS_FROM_REPORTING_CURRENCY = (
    "Revenue consensus currency differs from reporting currency"
)
REVENUE_DIVIDED_BY_TOTAL_ASSETS_AT_PERIOD_END = "Revenue divided by total assets at period end"
REVENUE_MINUS_COST_OF_REVENUES = "Revenue minus cost of revenues"
REVENUE_UNAVAILABLE_FOR_THE_SAME_PERIOD_AND_CURRENCY = (
    "Revenue unavailable for the same period and currency"
)
ROUNDED_WITH_A_MORE_PRECISE_VALUE_IN_THE_DOCUMENT = (
    "Rounded, with a more precise value in the document"
)
RUN_CLAUDE_IN_YOUR_TERMINAL_AND_SIGN_IN = "Run `claude` in your terminal and sign in."
SALES_AND_MARKETING = "Sales and Marketing"
SALES_OF_INVESTMENTS = "Sales of Investments"
SECTION_PARTIALLY_UNAVAILABLE = "Some {} are unavailable."
SEC_DOCUMENT_UNAVAILABLE = "SEC document unavailable ({})"
SECONDARY_BREAKDOWN = "Secondary breakdown"
SEGMENT_TOTAL = "{} Total"
SEGMENTS = "Segments"
SEGMENTS_EXCLUDED = "Segment facts were excluded for a period with a derived reconciliation."
SEGMENTS_TEMPORARILY_UNAVAILABLE = "Segments temporarily unavailable."
SEGMENT_LIMIT_EXCEEDED = "More than 14 members. Breakdowns could not be verified."
SELECT_A_MODEL_FOR_THE_PROVIDER = "Select a model for the provider."
SELECT_A_MODEL_PROVIDER_FIRST = "Select a model provider first."
SIGN_IN_WITH_CHATGPT_FIRST = "Sign in with ChatGPT first."
SELLING_GENERAL_AND_ADMINISTRATIVE = "Selling, General and Administrative"
SERIES_CONVERSION_UNAVAILABLE = "Some conversions for {} are unavailable."
SERIES_MUST_BE_UNIQUE = "Series must be unique"
SERIES_SETTINGS_REQUIRE_A_SELECTED_COMPANY = "Series settings require a selected company"
SET_UP_SEC_ACCESS_FIRST = "Set up SEC access first."
SHARE = "Share"
SHAREHOLDERS = "Shareholders"
SHAREHOLDERS_EQUITY = "Shareholders' Equity"
SHARES = "Shares"
SHARE_REPURCHASES = "Share Repurchases"
SHORT_TERM_BORROWINGS = "Short-Term Borrowings"
SHORT_TERM_DEBT = "Short-Term Debt"
SHORT_TERM_INVESTMENTS = "Short-Term Investments"
SHORT_TERM_INVESTMENTS_BY_IFRS_MEASUREMENT_CATEGORY = (
    "Short-term investments by IFRS measurement category"
)
SHORT_TERM_PLUS_LONG_TERM_DEBT = "Short-term plus long-term debt"
START_DATE_IS_AFTER_END_DATE = "Start date is after end date"
STOCK_BASED_COMPENSATION = "Stock-Based Compensation"
SUBSCRIPTION_LIMIT_REACHED_TRY_AGAIN_LATER = "Subscription limit reached. Try again later."
SUBSEQUENT_SPLITS = "Subsequent Splits"
SUM_OF_FOUR_QUARTERS = "Sum of four quarters"
SUM_OF_THE_LAST_FOUR_QUARTERS = "Sum of the last four quarters"
THERE_IS_NO_COLUMN_EVIDENCE_FOR_THE_ADJACENT_NUMBERS = (
    "There is no column evidence for the adjacent numbers."
)
THE_ANNUAL_REPORT_DOES_NOT_IDENTIFY_THE_QUARTER = "The annual report does not identify the quarter."
THE_CLAUDE_ADAPTER_REQUIRES_FUNDTERM_DEV_1 = "The Claude adapter requires FUNDTERM_DEV=1."
THE_CLAUDE_CLI_DOES_NOT_RECOGNIZE_THIS_MODEL_SET_FUNDTERM = (
    "The Claude CLI does not recognize this model. Set FUNDTERM_CLAUDE_MODEL to a valid model."
)
THE_COLUMN_HEADER_REFERS_TO_ANOTHER_QUARTER = "The column header refers to another quarter."
THE_COLUMN_HEADER_REFERS_TO_A_FISCAL_YEAR = "The column header refers to a fiscal year."
THE_EARNINGS_REPORT_CONTAINS_NO_USABLE_TEXT = "The earnings report contains no usable text."
THE_HEADER_DOES_NOT_IDENTIFY_THE_FX_NEUTRAL_QUARTER_COLUMN = (
    "The header does not identify the FX-neutral quarter column."
)
THE_MODEL_DID_NOT_SUGGEST_ANY_OPERATING_METRICS = "The model did not suggest any operating metrics."
THE_NUMBER_APPEARS_IN_A_FORECAST = "The number appears in a forecast."
THE_NUMBER_DOES_NOT_APPEAR_IN_THE_SOURCE_EXCERPT = (
    "The number does not appear in the source excerpt."
)
THE_NUMBER_IS_OUTSIDE_THE_FX_NEUTRAL_QUARTER_COLUMN = (
    "The number is outside the FX-neutral quarter column."
)
THE_NUMBER_IS_OUTSIDE_THE_QUARTER_COLUMN = "The number is outside the quarter column."
THE_NUMBER_REFERS_TO_A_FULL_YEAR_OR_A_PERIOD_SPANNING = (
    "The number refers to a full year or a period spanning multiple quarters."
)
THE_PROVIDER_IS_UNREACHABLE_OR_RETURNED_INVALID_JSON = (
    "The provider is unreachable or returned invalid JSON."
)
THE_PROVIDER_RETURNED_AN_INVALID_MODEL_LIST = "The provider returned an invalid model list."
THE_PROVIDER_RETURNED_AN_UNEXPECTED_RESPONSE_FORMAT = (
    "The provider returned an unexpected response format."
)
THE_PROVIDER_RETURNED_NO_MODEL_RESPONSE = "The provider returned no model response."
THE_PROVIDER_TIMED_OUT = "The provider timed out."
THE_QUOTE_DOES_NOT_IDENTIFY_A_UNIQUE_TABLE_ROW = "The quote does not identify a unique table row."
THE_QUOTE_IDENTIFIES_THE_NUMBER_AS_BELONGING_TO_A_COMPARISON = (
    "The quote identifies the number as belonging to a comparison period."
)
THE_QUOTE_SPANS_MORE_THAN_ONE_TABLE_ROW = "The quote spans more than one table row."
THE_RATE_USES_A_DIFFERENT_CURRENCY_BASIS = "The rate uses a different currency basis."
THE_ROW_WAS_NOT_FOUND_IN_THE_DOCUMENT = "The row was not found in the document."
THE_SECTION_OR_CURRENCY_BASIS_DOES_NOT_MATCH = "The section or currency basis does not match."
THE_SEC_IS_CURRENTLY_UNREACHABLE = "The SEC is currently unreachable."
THE_SEC_PAUSED_REQUESTS_FOR_TEN_MINUTES_TRY_AGAIN_LATER = (
    "The SEC paused requests for ten minutes. Try again later."
)
THE_SOURCE_DOES_NOT_IDENTIFY_A_UNIQUE_SECTION_AND_KPI_COLUMN = (
    "The source does not identify a unique section and KPI column."
)
THE_SOURCE_EXCERPT_CONTAINS_NO_NUMBER = "The source excerpt contains no number."
THE_SOURCE_EXCERPT_DESCRIBES_A_DECLINE = "The source excerpt describes a decline."
THE_TABLE_DOES_NOT_IDENTIFY_THE_REQUESTED_QUARTER = (
    "The table does not identify the requested quarter."
)
THE_TABLE_ROW_DOES_NOT_IDENTIFY_A_COLUMN = "The table row does not identify a column."
THE_UNIT_DIFFERS_FROM_THE_KPI_LIST = "The unit differs from the KPI list."
THE_VALUE_DIFFERS_FROM_THE_XBRL_VALUE_BY_MORE_THAN_0_5 = (
    "The value differs from the XBRL value by more than 0.5%."
)
THE_VALUE_IS_AMBIGUOUS_IN_THE_TABLE_CELL = "The value is ambiguous in the table cell."
THE_VALUE_IS_OUTSIDE_THE_REQUESTED_KPI_COLUMN = "The value is outside the requested KPI column."
THE_VALUE_IS_OUTSIDE_THE_REQUESTED_QUARTER_COLUMN = (
    "The value is outside the requested quarter column."
)
THREE_YEARS_AGO = " (three years ago)"
THREE_YEAR_CAGR = "3-Year CAGR"
TICKERS_MUST_BE_UNIQUE = "Tickers must be unique"
TIME_WEIGHTED_CONSENSUS_FOR_THE_CURRENT_AND_NEXT_FISCAL_YEARS = (
    "Time-weighted consensus for the current and next fiscal years"
)
TIME_WEIGHTED_EPS_CONSENSUS_FOR_THE_NEXT_TWELVE_MONTHS = (
    "Time-weighted EPS consensus for the next twelve months"
)
TIME_WEIGHTED_REVENUE_CONSENSUS_FOR_THE_NEXT_TWELVE_MONTHS = (
    "Time-weighted revenue consensus for the next twelve months"
)
TOTAL_ASSETS = "Total Assets"
TOTAL_ASSETS_UNAVAILABLE_FOR_THE_SAME_PERIOD_AND_CURRENCY = (
    "Total assets unavailable for the same period and currency"
)
TOTAL_CURRENT_ASSETS = "Total Current Assets"
TOTAL_CURRENT_LIABILITIES = "Total Current Liabilities"
TOTAL_LIABILITIES = "Total Liabilities"
TOTAL_LIABILITIES_AND_EQUITY = "Total Liabilities and Equity"
TOTAL_OPERATING_EXPENSES = "Total Operating Expenses"
TOTAL_REVENUES = "Total Revenues"
UNKNOWN = "Unknown"
UNKNOWN_HISTORICAL_MULTIPLE = "Unknown historical multiple"
UNKNOWN_LANGUAGE_MODEL_PROVIDER = "Unknown language model provider"
UNNAMED_SERIES = "Unnamed series"
VALUATION = "Valuation"
VALUE_AT_PERIOD_END = "Value at {}"
WEIGHTED_AVERAGE_DILUTED_SHARE_COUNT = "Weighted average diluted share count"
YAHOO_CLOSING_PRICE = "Yahoo Closing Price"
YAHOO_CLOSING_PRICE_MULTIPLIED_BY_SUBSEQUENT_SPLITS = (
    "Yahoo closing price multiplied by subsequent splits"
)
YAHOO_DIVIDENDS = "Yahoo · Dividends"
YAHOO_DIVIDENDS_PER_TRADED_SHARE_OVER_THE_LAST_TWELVE_MONTHS = (
    "Yahoo dividends per traded share over the last twelve months divided by closing price"
)
YEAR_OVER_YEAR = "Year over Year"

# Cached values and segment selection IDs may contain the original display labels.
_SEGMENT_LABELS = {
    "Umsatz nach Segment": REVENUE_BY_SEGMENT,
    "Umsatz nach Produkt/Plattform": REVENUE_BY_PRODUCT_OR_PLATFORM,
    "Umsatz nach Region": REVENUE_BY_GEOGRAPHY,
    "Umsatz nach Land": REVENUE_BY_COUNTRY,
    "Betriebsergebnis nach Segment": OPERATING_PROFIT_BY_SEGMENT,
    "Konzern gesamt": CONSOLIDATED_TOTAL,
    "Überleitung": RECONCILIATION,
}

_CACHED_TEXT = {
    "Cost Revenues": COST_OF_REVENUES,
    ("Quartalswerte aus Yahoo bzw. 6-K folgen in einem späteren Meilenstein."): NO_QUARTERLY_DATA,
    "Keine auswertbaren XBRL-Finanzdaten bei der SEC.": NO_USABLE_XBRL_FINANCIAL_DATA_FROM_THE_SEC,
    "Konzernumsatz − übrige Member": CONSOLIDATED_REVENUE_MINUS_OTHER_MEMBERS,
    "Mehr als 14 Member; Aufteilungen wurden nicht geprüft.": SEGMENT_LIMIT_EXCEEDED,
    ("Segmentfakten in einer Periode mit abgeleiteter Überleitung verworfen."): SEGMENTS_EXCLUDED,
}
_CACHED_STATEMENT_LABELS = {
    "Betriebsergebnis": OPERATING_PROFIT,
    "Nettoergebnis": NET_INCOME,
    "Vermögen gesamt": TOTAL_ASSETS,
    "Abgegrenzte Erlöse": DEFERRED_REVENUE,
    "Abschreibungen": DEPRECIATION_AND_AMORTIZATION,
    "Akquisitionen": ACQUISITIONS,
    "Aktienbasierte Vergütung": STOCK_BASED_COMPENSATION,
    "Aktienrückkäufe": SHARE_REPURCHASES,
    "Aktienzahl unverwässert": BASIC_WEIGHTED_AVERAGE_SHARES,
    "Aktienzahl verwässert": DILUTED_WEIGHTED_AVERAGE_SHARES,
    "Aufnahme von Schulden": DEBT_ISSUANCE,
    "Betriebliche Aufwendungen gesamt": TOTAL_OPERATING_EXPENSES,
    "Bilanzsumme": TOTAL_ASSETS,
    "Bruttoergebnis": GROSS_PROFIT,
    "Cashflow aus Finanzierung": FINANCING_CASH_FLOW,
    "Cashflow aus Investitionen": INVESTING_CASH_FLOW,
    "Dividende je Aktie": DIVIDEND_PER_SHARE,
    "EPS unverwässert": BASIC_EPS,
    "Eigenkapital": SHAREHOLDERS_EQUITY,
    "Einlagen": DEPOSITS,
    "Ergebnis vor Steuern": INCOME_BEFORE_TAXES,
    "Forderungen": ACCOUNTS_RECEIVABLE,
    "Forschung und Entwicklung": RESEARCH_AND_DEVELOPMENT,
    "Free Cashflow": FREE_CASH_FLOW,
    "Geschäfts- oder Firmenwert": GOODWILL,
    "Gezahlte Dividenden": DIVIDENDS_PAID,
    "Immaterielle Vermögenswerte": INTANGIBLE_ASSETS,
    "Investitionsausgaben": CAPITAL_EXPENDITURES,
    "Kauf von Wertpapieren": PURCHASES_OF_INVESTMENTS,
    "Kredite": LOANS,
    "Kurzfristige Anlagen": SHORT_TERM_INVESTMENTS,
    "Kurzfristige Finanzschulden": SHORT_TERM_DEBT,
    "Kurzfristige Verbindlichkeiten": TOTAL_CURRENT_LIABILITIES,
    "Kurzfristiges Vermögen": TOTAL_CURRENT_ASSETS,
    "Langfristige Finanzschulden": LONG_TERM_DEBT,
    "Langfristige Wertpapiere": LONG_TERM_INVESTMENTS,
    "Latente Steuern": DEFERRED_TAXES,
    "Leasingverbindlichkeiten": LEASE_LIABILITIES,
    "Lieferantenverbindlichkeiten": ACCOUNTS_PAYABLE,
    "Minderheiten": NONCONTROLLING_INTERESTS,
    "Nettoergebnis der Aktionäre": NET_INCOME_ATTRIBUTABLE_TO_SHAREHOLDERS,
    "Nettogewinn": NET_INCOME,
    "Nettoverschuldung": NET_DEBT,
    "Nutzungsrechte aus Leasing": OPERATING_LEASE_RIGHT_OF_USE_ASSETS,
    "Operativer Cashflow": OPERATING_CASH_FLOW,
    "Operatives Ergebnis": OPERATING_PROFIT,
    "Passiva gesamt": TOTAL_LIABILITIES_AND_EQUITY,
    "Provisionsaufwand": FEE_EXPENSE,
    "Provisionsergebnis": NET_FEE_INCOME,
    "Provisionserträge": FEE_INCOME,
    "Risikovorsorge": PROVISION_FOR_CREDIT_LOSSES,
    "Sachanlagen": PROPERTY_PLANT_AND_EQUIPMENT,
    "Sonstige (Überleitung)": OTHER_RECONCILIATION,
    "Sonstige betriebliche Aufwendungen": OTHER_OPERATING_EXPENSES,
    "Sonstige kurzfristige Verbindlichkeiten": OTHER_CURRENT_LIABILITIES,
    "Sonstige langfristige Verbindlichkeiten": OTHER_NONCURRENT_LIABILITIES,
    "Sonstiger Cashflow aus Finanzierung": OTHER_FINANCING_CASH_FLOW,
    "Sonstiger Cashflow aus Investitionen": OTHER_INVESTING_CASH_FLOW,
    "Sonstiger operativer Cashflow": OTHER_OPERATING_CASH_FLOW,
    "Sonstiges Ergebnis": OTHER_INCOME,
    "Sonstiges kurzfristiges Vermögen": OTHER_CURRENT_ASSETS,
    "Sonstiges langfristiges Vermögen": OTHER_NONCURRENT_ASSETS,
    "Steuern": INCOME_TAXES,
    "Tilgung von Schulden": DEBT_REPAYMENT,
    "Umsatz": TOTAL_REVENUES,
    "Umsatzkosten": COST_OF_REVENUES,
    "Verbindlichkeiten gesamt": TOTAL_LIABILITIES,
    "Verkauf von Wertpapieren": SALES_OF_INVESTMENTS,
    "Vertrieb und Marketing": SALES_AND_MARKETING,
    "Vertrieb und Verwaltung": SELLING_GENERAL_AND_ADMINISTRATIVE,
    "Verwaltung": GENERAL_AND_ADMINISTRATIVE,
    "Verwässertes EPS": DILUTED_EPS,
    "Veränderung der Zahlungsmittel": CHANGE_IN_CASH,
    "Veränderung des Working Capital": CHANGE_IN_WORKING_CAPITAL,
    "Vorräte": INVENTORY,
    "Wechselkurseffekt": EFFECT_OF_EXCHANGE_RATES,
    "Zahlungsmittel": CASH_AND_CASH_EQUIVALENTS,
    "Zinsaufwand": INTEREST_EXPENSE,
    "Zinsertrag": INTEREST_INCOME,
    "Zinsunabhängiger Aufwand": NONINTEREST_EXPENSE,
    "Zinsunabhängiger Ertrag": NONINTEREST_INCOME,
    "Zinsüberschuss": NET_INTEREST_INCOME,
}
_CACHED_STATEMENT_FORMULAS = dict(
    (
        ("Bruttoergebnis minus Betriebsergebnis", GROSS_PROFIT_MINUS_OPERATING_PROFIT),
        (
            "Finanzschulden minus Zahlungsmittel und kurzfristige Anlagen",
            DEBT_MINUS_CASH_AND_SHORT_TERM_INVESTMENTS,
        ),
        (
            "Kurzfristige Finanzanlagen nach IFRS-Bewertungskategorien",
            SHORT_TERM_INVESTMENTS_BY_IFRS_MEASUREMENT_CATEGORY,
        ),
        ("Kurzfristige plus langfristige Finanzschulden", SHORT_TERM_PLUS_LONG_TERM_DEBT),
        (
            "Langfristige Finanzschulden plus kurzfristige Kreditaufnahme",
            LONG_TERM_DEBT_PLUS_SHORT_TERM_BORROWINGS,
        ),
        ("Langfristige Kredite plus langfristige Anleihen", LONG_TERM_LOANS_PLUS_LONG_TERM_BONDS),
        (
            "Laufende Anteile plus kurzfristige Kreditaufnahme",
            CURRENT_PORTION_PLUS_SHORT_TERM_BORROWINGS,
        ),
        (
            "Nettozinsertrag plus zinsunabhängiger Ertrag",
            NET_INTEREST_INCOME_PLUS_NONINTEREST_INCOME,
        ),
        (
            "Operativer Cashflow minus Investitionsausgaben",
            OPERATING_CASH_FLOW_MINUS_CAPITAL_EXPENDITURES,
        ),
        (
            "Operativer Cashflow minus Investitionsausgaben (Betrag)",
            OPERATING_CASH_FLOW_MINUS_ABSOLUTE_CAPITAL_EXPENDITURES,
        ),
        (
            "Operatives Ergebnis plus Abschreibungen",
            OPERATING_PROFIT_PLUS_DEPRECIATION_AND_AMORTIZATION,
        ),
        ("Provisionserträge minus Provisionsaufwand", FEE_INCOME_MINUS_FEE_EXPENSE),
        ("Umsatz minus Umsatzkosten", REVENUE_MINUS_COST_OF_REVENUES),
        ("Zahlungsmittel plus kurzfristige Anlagen", CASH_PLUS_SHORT_TERM_INVESTMENTS),
    )
)
_CACHED_FORMULA_PREFIXES = {"GJ ": "FY ", "Stichtagswert ": "Value at "}
_DISPLAY_FIELDS = {"formula", "hint", "name", "quarterly_note", "warning"}


def segment_label(label: str) -> str:
    head, *scope = label.split(" · ")
    translated = _SEGMENT_LABELS.get(head, head)
    if translated.endswith(" nach Segment"):
        translated = METRIC_BY_SEGMENT.format(translated.removesuffix(" nach Segment"))
    if translated.endswith(" gesamt"):
        translated = SEGMENT_TOTAL.format(translated.removesuffix(" gesamt"))
    return " · ".join([translated, *map(_translate_segment_scope, scope)])


def _translate_segment_scope(scope: str) -> str:
    return SECONDARY_BREAKDOWN if scope == "zweite Aufteilung" else scope


def _translate_reconciliation(formula: str) -> str:
    total, *parts = formula.split(" − (")
    translated = _CACHED_STATEMENT_LABELS.get(total, total)
    for part in parts:
        name = part.removesuffix(")")
        sign = "−" if name.startswith("−") else ""
        name = name.removeprefix(sign) if sign else name
        translated += f" − ({sign}{_CACHED_STATEMENT_LABELS.get(name, name)})"
    return translated


def display_payload(payload: dict, *, segments: bool = False) -> dict:
    def display(value: object, field: str = "") -> object:
        if isinstance(value, dict):
            return {key: display(item, key) for key, item in value.items()}
        if isinstance(value, list):
            return [display(item) for item in value]
        if isinstance(value, str):
            if segments and field in {"title", "label"}:
                return segment_label(value)
            if field in _DISPLAY_FIELDS:
                if field == "formula":
                    if value in _CACHED_STATEMENT_FORMULAS:
                        return _CACHED_STATEMENT_FORMULAS[value]
                    if " − (" in value:
                        return _translate_reconciliation(value)
                    for old, new in _CACHED_FORMULA_PREFIXES.items():
                        if value.startswith(old):
                            return new + value.removeprefix(old)
                return _CACHED_TEXT.get(value, value)
        return value

    if segments:
        payload = {
            **payload,
            "blocks": [
                {
                    **block,
                    "group_key": json.dumps(
                        [
                            block.get(field) or ""
                            for field in ("tag", "axis", "fixed_axis", "fixed_member", "title")
                        ],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                }
                for block in payload.get("blocks", [])
            ],
        }
    return {key: display(value, key) for key, value in payload.items()}
