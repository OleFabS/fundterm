"""LLM provider configuration.

Lives beside the SEC identity in the local config file so a single atomic write
covers both. The API key never leaves the process: it is not returned by the
settings endpoint and never written to logs.
"""
