# Encoding of the independent rule set (docs_human)

human_policy.md and human_rules_spec.md were written by an independent author who had not seen docs/, docs_ext/ or the
manuscript (18 Oct 2026). rules.json encodes the author's own specifications into reference IRs; the authors of the
paper did the encoding and changed nothing in the wording.

Expressible as written (10 of 11): R1, R3, R4 (count of R1), R5, R6, R7, R9 (ceiling price), R10, R11, and R2 after
adding the anchor `previous_calendar_quarter` (last completed calendar quarter) to the IR; R10 needed a `scope: subject`
marker on formula quantities (the quantity is taken at the market the question names). Both extensions were made
before any model was run on this set and are general, not specific to these rules.

Not expressible: R8 (an increase above 10% in two consecutive months) - a condition over consecutive periods, which
the validator flags as unsupported; it is evaluated as an out-of-template item (oot_human.jsonl), where the correct
behaviour is to say so.

Second-level conditions on a computed number (R4: "3 markets or more -> report"; R5: "fewer than 2 -> no low-cost
source"; R9: "unit price above the ceiling"; R10: "index above 120 / below 90") are not in the IR: the module returns
the count or the number, and the question is scored on that number. The answers are therefore right on the number and
may be silent on the second-level verdict, which is reported as a limitation.
