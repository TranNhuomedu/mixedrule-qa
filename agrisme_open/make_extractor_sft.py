"""Training data for a fine-tuned rule extractor (round 18).

Pairs (passage -> Rule IR JSON) are built ONLY from the corpora written by the authors (docs, docs_ken, docs_ext):
  1. the original passage of every rule (located by its keywords, as eval_rule_ir does);
  2. counterfactual variants: threshold / window / direction rewritten with the templates of build_mixedrule_qa, so the
     target IR changes with the text;
  3. optional LLM paraphrases of 1. and 2. in English and Vietnamese (--paraphrase N, with the model of LLM_MODEL),
     kept only when every number of the source passage survives verbatim, so the target IR is unchanged.
The Vietnamese corpus (docs_vi) and the two independent sets (docs_human, docs_human2) are never used: they are the
held-out test of the fine-tuned extractor. The output has the format train_text2sql.py expects (messages per line),
with the SAME system prompt as the untuned extractor, so the comparison changes nothing but the weights.

  python -m agrisme_open.make_extractor_sft --out data/sft_extract --variants 6 --paraphrase 4 --seed 18
"""
import argparse
import copy
import json
import os
import random
import re

from .build_mixedrule_qa import passage_for, perturb
from .eval_rule_ir import corpus_passage
from .rules import RULE_EXTRACT_SYSTEM

TARGET_FIELDS = ["metric", "entity", "window", "reference", "operator", "threshold", "aggregate_over", "formula",
                 "quantities", "verdict_labels"]

PARAPHRASE_SYSTEM = {
    "en": "Rewrite the policy sentence below as a different internal policy sentence in English. Keep every number, "
          "unit, time window, direction (above/below, rises/falls) and the meaning exactly; change the wording and the "
          "sentence structure freely; you may add one short procedural clause (who approves, when it is reviewed). "
          "Return only the rewritten sentence.",
    "vi": "Viết lại câu quy định dưới đây thành một câu quy định nội bộ khác bằng tiếng Việt. Giữ nguyên mọi con số, "
          "đơn vị, khoảng thời gian, chiều (cao hơn/thấp hơn, tăng/giảm) và ý nghĩa; thay đổi cách diễn đạt và cấu trúc "
          "câu; có thể thêm một mệnh đề thủ tục ngắn (ai phê duyệt, khi nào rà soát). Chỉ trả về câu đã viết lại.",
}


def target_ir(rule):
    ir = {k: copy.deepcopy(rule.get(k)) for k in TARGET_FIELDS if rule.get(k) is not None or k in ("reference", "aggregate_over", "formula")}
    if rule.get("formula"):
        ir["operator"] = None
        ir.pop("threshold", None)
    ir["coverage"] = "full"
    ir["unsupported"] = None
    return ir


def numbers(text):
    return sorted(set(re.findall(r"\d+(?:[.,]\d+)?", text or "")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpora", nargs="+", default=["docs", "docs_ken", "docs_ext"])
    ap.add_argument("--out", default="data/sft_extract")
    ap.add_argument("--variants", type=int, default=6, help="rewritten variants per rule and perturbation kind")
    ap.add_argument("--paraphrase", type=int, default=0, help="LLM paraphrases per passage (en and vi alternate); 0 = none")
    ap.add_argument("--seed", type=int, default=18)
    ap.add_argument("--dev_frac", type=float, default=0.1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    pairs = []   # (corpus, rule_id, kind, passage, ir)
    for d in a.corpora:
        rules = json.load(open(os.path.join(d, "rules.json"), encoding="utf-8"))
        for rid, rule in rules.items():
            orig = corpus_passage(rule, d)
            if orig:
                pairs.append((d, rid, "original", orig, target_ir(rule)))
            if rule.get("formula") or rule.get("perturb") is False:
                continue
            pt = "Wholesale"
            seen = set()
            for kind in ("threshold", "window", "operator"):
                for _ in range(a.variants):
                    r = perturb(rule, kind, rng)
                    if not r:
                        continue
                    text = passage_for(rid, r, pt)
                    if not text or text in seen:
                        continue
                    seen.add(text)
                    pairs.append((d, rid, kind, text, target_ir(r)))
    print(f"{len(pairs)} passages from the authors' corpora (originals and rewritten variants)")
    if a.paraphrase > 0:
        from .llm import get_llm
        llm = get_llm()
        extra, kept = [], 0
        for i, (d, rid, kind, text, ir) in enumerate(list(pairs)):
            for k in range(a.paraphrase):
                lang = "en" if k % 2 == 0 else "vi"
                out = llm.chat(PARAPHRASE_SYSTEM[lang], text, max_tokens=300).strip().strip('"')
                if out and numbers(out) == numbers(text) and out.lower() != text.lower():
                    extra.append((d, rid, f"paraphrase_{lang}", out, ir)); kept += 1
            if i % 20 == 0:
                print(f"  paraphrased {i + 1}/{len(pairs)} passages, kept {kept}")
        pairs += extra
        print(f"{len(extra)} paraphrases kept (numbers preserved)")
    rng.shuffle(pairs)
    n_dev = max(1, int(len(pairs) * a.dev_frac))
    os.makedirs(a.out, exist_ok=True)
    for name, chunk in (("dev", pairs[:n_dev]), ("train", pairs[n_dev:])):
        with open(os.path.join(a.out, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for d, rid, kind, text, ir in chunk:
                f.write(json.dumps({"messages": [
                    {"role": "system", "content": RULE_EXTRACT_SYSTEM},
                    {"role": "user", "content": f"PASSAGE:\n{text}"},
                    {"role": "assistant", "content": json.dumps(ir, ensure_ascii=False)}],
                    "corpus": d, "rule_id": rid, "kind": kind}, ensure_ascii=False) + "\n")
        print(f"{name}: {len(chunk)} examples")
    from collections import Counter
    json.dump({"n": len(pairs), "by_corpus": dict(Counter(p[0] for p in pairs)), "by_kind": dict(Counter(p[2] for p in pairs)),
               "rules": sorted(set(p[1] for p in pairs))}, open(os.path.join(a.out, "stats.json"), "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
