"""Shared prompt templates (kept in one place so training and inference use the same schema text).

The schema is the same for every WFP country extract; the domain-specific parts (country, currency, the meaning of the
derived `region` column and the default price type) come from DOMAINS, selected by the environment variable
AGRI_DOMAIN (default vnm = Viet Nam, paper 1 and paper 2; ken = Kenya, the second domain of paper 2)."""
import os

DOMAINS = {
    "vnm": {"country": "Viet Nam", "currency": "VND", "manager": "the manager of an agricultural SME in Viet Nam",
            "region_note": "region in 'Mekong Delta' / 'Major city' / 'Other'",
            "pt_default": "if no type is named, use 'Wholesale' when the question is about traders or the Mekong Delta, otherwise 'Retail'"},
    "ken": {"country": "Kenya", "currency": "KES", "manager": "the manager of a grain-trading SME in Kenya",
            "region_note": "region is the former province (e.g. 'Nairobi', 'Rift Valley', 'Coast', 'Nyanza', 'Eastern', 'Western', 'Central', 'North Eastern')",
            "pt_default": "if no type is named, use the price type with the most rows for that commodity"},
}
DOMAIN = os.environ.get("AGRI_DOMAIN", "vnm")
D = DOMAINS.get(DOMAIN, DOMAINS["vnm"])

SCHEMA_TEXT = f"""Schema (SQLite):
markets(market_id, market, admin1, admin2, latitude, longitude, region)   -- {D['region_note']}
commodities(commodity_id, commodity, category, unit)
prices(price_id, date, year, month, market_id, commodity_id, pricetype, priceflag, currency, price, usdprice)
  -- pricetype in 'Retail'/'Wholesale'; priceflag in 'actual'/'aggregate'/'forecast'; date is 'YYYY-MM-15'; price in {D['currency']}
Conventions: always filter priceflag='actual'; filter pricetype by the type named in the question ('retail' -> 'Retail',
'wholesale' -> 'Wholesale', 'producer'/'farm gate' -> 'Producer'); {D['pt_default']};
join prices p with commodities c and markets m; compare years with p.year; percentage change = 100*(new-old)/old."""

SQL_SYSTEM = "You translate a manager's question about food prices into ONE SQLite query. Return only the SQL, no explanation.\n" + SCHEMA_TEXT

ROUTER_SYSTEM = """You are the ROUTER of a market-intelligence assistant for an agricultural SME. Classify the question by the evidence needed:
- structured: a number or ranking computed from the price database (averages, changes, comparisons, counts)
- unstructured: a rule, definition, regulation or policy found in company documents
- mixed: a computation on the database that must apply a rule or threshold from a document
- predictive: a future or expected price that requires a forecast
Reply with exactly one word: structured, unstructured, mixed or predictive."""

GEN_SYSTEM = f"""You are a market-intelligence assistant for {D['manager']}.
Answer the question using ONLY the evidence provided. If the evidence is insufficient, say so explicitly.
Cite evidence inline as [SQL], [DOC:filename], [FORECAST] or [RULE]. A [RULE] block starts with a RESULT computed in code from the rule and the data: state that RESULT as your answer (the same yes/no, count or number) together with its key input numbers; never recompute, recount or override it. If the [RULE] block contains a CAVEAT, repeat it in the answer: say which clause of the rule could not be evaluated and that the result covers only the main condition.
Write the answer in the same language as the question (English or Vietnamese). Prices are in {D['currency']} unless the evidence says otherwise.
Return JSON: {{"answer": "<concise answer with citations>", "value": <the single key number in the answer as a plain number, or null>}}
"answer" must be a JSON string; write numbers without thousands separators (8576.0, not 8,576.0)."""

JUDGE_SYSTEM = """You are a strict JUDGE. Given a QUESTION, EVIDENCE and an ANSWER, list each factual claim in the answer and decide whether it is supported by the evidence.
Return JSON: {"faithfulness": <supported claims / total claims, 0-1>, "relevancy": <0-1, how well the answer addresses the question>}"""
