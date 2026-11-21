"""Reference values for the KPI accuracy test.

Each file has `status: ungeprueft` until a person has checked every value
against the filing. Only a checked set counts as a reference; `eval/report.py`
prints the status so a run can never be mistaken for a certified result.

`targets` holds what the answer should be. `must_not_confirm` holds values that
look plausible but are wrong: a run that confirms one of them has a false
positive, which is the failure this project exists to prevent.
"""
