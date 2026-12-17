"""Shared semantic infrastructure: text embedding models and providers.

`semantic` holds no tables, no migrations and no domain rules, and imports no
Django and no product module. News (Story Engine) and Opinions (Opinion Engine)
depend on it; it depends on neither.
"""
