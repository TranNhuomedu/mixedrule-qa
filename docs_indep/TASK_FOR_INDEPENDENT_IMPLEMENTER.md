# Task: apply written price rules to a price table (independent implementation)

Thank you for helping. You are asked to **write your own program** that applies quantitative rules stated in policy
text to a table of monthly prices, and to answer a list of questions with it. The people who built the system under
study must not help you with the interpretation of the rules; the point of the exercise is that your reading of the
text is independent of theirs. Please do **not** look at any code or paper from the project.

You receive, in this folder:

| File | Content |
|---|---|
| `items.jsonl` | one question per line (see below) |
| `prices.csv` | the price table: `date, commodity, pricetype, market, price`; one row per observed monthly price (the 15th of each month) |
| `policy/*.md` | the policy documents the questions refer to (context only; the sentence that governs each question is given in the item itself) |

Nothing in the folder contains an expected answer.

## One item

```json
{"id": "MR0001",
 "question": "Is Bac Lieu classified as expensive for Rice under the policy in our documents, as of April 2022?",
 "slots": {"commodity": "Rice", "market": "Bac Lieu", "pricetype": "Wholesale", "as_of": "2022-04-15"},
 "policy_document": "procurement_policy.md",
 "governing_passage": "A market is classified as \"expensive\" for a commodity when its average wholesale price over the last 12 months is more than 1.0 percent above the national average over the same period.",
 "answer_kind": "verdict",
 "verdict_labels": {"true": "expensive", "false": "not expensive"}}
```

* `slots` resolves the question for you: the commodity, the market (absent for questions about all markets), the price
  type, and the reference month `as_of` (the 15th of the month the question says "as of"; use only prices dated on or
  before it).
* `governing_passage` is the sentence of the policy that the question applies. **Use this sentence, not the one in the
  `policy/` file**: in many items the numbers of the sentence (threshold, window, direction) were deliberately changed
  from the original policy, and the question is about the sentence as given.
* `answer_kind` tells you what kind of answer is expected:
  * `verdict`: does the rule hold for this market/commodity at the reference month? (true / false)
  * `count`: how many markets satisfy the rule at the reference month?
  * `number`: the value of the formula or ratio the passage defines.

## What you have to decide yourself

Read each governing passage and decide, from the text alone, what it asks you to compute:

* which quantity (an average over a period, the price at one point in time, a change in percent, a ratio...),
* over **which period** ("the last 12 months", "the previous quarter", "the same quarter of the previous year", "six
  months earlier"), and where that period starts and ends relative to the reference month,
* compared with **what** (the national average over the same period, the previous period, a fixed number),
* with which comparison (strictly above, at least, below...) and in which unit (percent of the reference, or a
  difference in currency),
* what to do when a period contains no price (we suggest: report the item as not evaluable; see the output format).

Write down the choices you made in a short note (`SEMANTICS.md`, half a page is enough), for instance how you
interpreted "the same quarter of the previous year" or "the last 12 months", and whether the national average is the
mean of all rows or the mean of the market means. **There is no right answer we are checking you against**: when your
reading differs from the system's, that difference is the finding.

## Output

Write one line per item to `outputs.jsonl`:

```json
{"id": "MR0001", "outcome": {"holds": true},  "quantities": {"market_avg": 8847.33, "national_avg": 8721.51}, "note": ""}
{"id": "MR0042", "outcome": {"count": 2, "matched": ["An Giang", "Bac Lieu"]}, "quantities": {"national_avg": 8721.51}, "note": ""}
{"id": "MR0100", "outcome": {"number": 1.0432}, "quantities": {"a": 9000.0, "b": 8627.4}, "note": ""}
{"id": "MR0120", "outcome": {"holds": null}, "quantities": {}, "note": "no price in the 6 months before 2010-03-15"}
```

* `outcome` has exactly one of `holds` (true / false / null for "not evaluable"), `count` (integer, optionally with
  `matched`, the market names) or `number` (float, or null).
* `quantities`: the intermediate numbers you computed, under names of your choosing (they are compared by value).
* `note`: anything you want to say about the item (ambiguity, missing data).

Any language is fine (Python, R, SQL, a spreadsheet exported to JSON...). Please send back `outputs.jsonl`,
`SEMANTICS.md` and your code or spreadsheet. Expected effort: 3–6 hours. Your name will be acknowledged in the paper
if you agree; the comparison (agreements and disagreements, by rule) will be reported as it comes out.
