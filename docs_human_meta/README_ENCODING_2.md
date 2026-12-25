# Encoding of the second independent rule set (docs_human2)

Source: `docs_human2/human_policy_2.md` (the only file indexed as a document) and the author's specification
`docs_human_meta/human_rules_spec_2.md` (not indexed). The passages were not changed.

| Author's rule | Reference IR id | Encoding | Questions used (kind) |
|---|---|---|---|
| R1 | g1_vung_gia_dat | avg 12 m vs national, >= +8 % | q1, q3 (verdict); q2 (numeric) |
| R2 | g2_diem_thu_mua | Retail, avg 6 m vs national, < -12 % | q1, q3 (verdict); q2 (numeric) |
| R3 | g3_countersign | avg 3 m vs national, > +1500 VND/kg (absolute) | q1, q3 (verdict); q2 (numeric) |
| R4 | g4_nguon_hang_on_dinh | previous calendar quarter vs national, < -5 % | q1, q3 (verdict); q2 (numeric, ratio in %) |
| R5 | g5_dem_khan_hiem | Retail, 1 m vs national, >= +10 %, count over markets | q1, q3 (count); q2 (second level: count >= 5) |
| R6 | g6_narrow_supply | avg 12 m vs national, < -5 %, count over markets | q2 (count); q1, q3 (second level: count <= 2) |
| R7 | g7_canh_bao_do | pct_change 1 m point to point, > +15 % (the red tier; the yellow tier is not encoded) | q3 (verdict); q2 (numeric); q1 -> out of template (three-valued) |
| R8 | g8_nang_chi_tieu | pct_change, 3-m average vs previous 3-m average, <= -10 % | q1, q3 (verdict); q2 (numeric) |
| R9 | g9_budget_revision | pct_change, 6-m average vs same 6 m previous year, > +20 % | q1, q3 (verdict); q2 (numeric) |
| R10 | g10_gia_mua_ke_hoach | formula 0.6 * market 3 m + 0.4 * national 12 m | q1 (formula); q2 -> out of template; q3 not used (asks for the two inputs) |
| R11 | g11_coefficient, g11c_high_cost | formula market 6 m / national 6 m; and compare > +10 % (high-cost) | q1 (formula); q2 (verdict); q3 -> out of template (three-valued) |
| R12 | (none) | consecutive months with a calendar exception: not expressible | q1-q3 -> out of template |

Second-level questions ask for a condition on the computed count; they are scored on the count, as in round 15.
Numeric questions are scored on the computed number (sign-free when the question asks "above or below").

General extensions of the code made for this set, before any model was run:
- change rules compare window averages with the preceding window or with the same window one year earlier
  (`change_mode: window_average` + reference scope), in the planner and in the independent oracle;
- a rule may name its price type (Retail / Wholesale); the pipeline reads it from the rule table or from the question
  ("retail"/"bán lẻ", "wholesale"/"bán buôn"); the extracted IR does not carry it (reported as a limitation);
- a count rule stays a count unless the question names one market (the question "is maize a narrow-supply
  commodity?" has no count cue);
- the templated answer states the computed number with the verdict (deviation or change in percent, and the
  subject as a percentage of the reference);
- one extraction per reference rule when a passage states two rules (R11).
Questions of the author that were not used: R10 q3 (1 of 36).
