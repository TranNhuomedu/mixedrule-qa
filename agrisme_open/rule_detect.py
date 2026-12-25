"""Rule discovery and dense rule detection without a hand-written rule table (paper 2, revision).

The baseline module decides that a question is a rule question, and which passage governs it, with a small table of
topics, keywords and question cues (docs/rules.json). This module replaces the table:

  offline  every chunk of the corpus is passed once through the LLM extractor; the chunks that yield a valid Rule IR
           with a threshold or a formula are the rules of the corpus (rule DISCOVERY). The result is cached.
  online   the question is embedded with the retriever's model and compared with every discovered rule passage; the
           most similar passage is the candidate and the question is a rule question when the cosine similarity is
           at least tau (DETECTION). Whether the rule is applied to one entity or counted over all of them is still
           read from the question by the planner ("how many ...").

Reference IRs (docs/rules.json) are used only in the "table" setting, to look up the hand-checked IR of a discovered
passage; in the "llm" setting nothing from the table is used.

  RULE_DETECT=dense  RULE_TAU=0.55  python -m agrisme_open.run_experiments --modes hybrid_rules ...
"""
import json
import os
import re

from .rules import extract_rule, validate_rule

MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december|"
          "tháng|as of|tính đến|currently|right now|today|hiện|hiện nay")
NUMBERISH = re.compile(r"\b(?:19|20)\d\d\b|\b\d+(?:[.,/]\d+)?\b")


def neutralise(question, entities):
    """The question without the names of commodities and markets, dates and numbers: what remains is the rule it
    refers to ('is X an expensive market for Y as of March 2019' -> 'is an expensive market for'), so that the
    similarity to a rule passage is not dominated by the commodity name shared with an unrelated passage."""
    q = question
    for e in sorted(entities, key=len, reverse=True):
        q = re.sub(r"(?<!\w)" + re.escape(e) + r"(?!\w)", " ", q, flags=re.I)
        base = e.split(" (")[0]
        if base != e:
            q = re.sub(r"(?<!\w)" + re.escape(base) + r"(?!\w)", " ", q, flags=re.I)
    q = re.sub(MONTHS, " ", q, flags=re.I)
    q = NUMBERISH.sub(" ", q)
    return re.sub(r"\s+", " ", q).strip(" ,?.") or question


PARAPHRASE_SYSTEM = """A manager will ask questions that require applying the business rule in the passage to a specific commodity
or market. Write three such questions, one per line, short, WITHOUT naming any commodity, market, month or year (write
"this commodity" / "a market" instead). Return only the three lines."""


def strip_title(chunk):
    """Corpus chunks carry 'Document title: - sentence'; the title is shared by every rule of a document and dilutes
    the similarity, so the sentence alone is embedded."""
    return chunk.split(": ", 1)[1].lstrip("- ").strip() if ": " in chunk[:120] else chunk


NUMBER = re.compile(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|half|quarter)\b", re.I)
QUANT_CUE = re.compile(r"percent|%|\bratio\b|\bscaled\b|\badjusted\b|\bmultiplied\b|\btimes\b|\bbelow\b|\babove\b|"
                       r"\bexceeds?\b|\bmore than\b|\bless than\b|\bat least\b|\bat most\b", re.I)


class RuleIndex:
    def __init__(self, docs, llm, cache_path=None, ref_rules=None, tau=None, entities=()):
        self.docs, self.llm, self.entities = docs, llm, list(entities)
        self.tau = float(os.environ.get("RULE_TAU", 0.55)) if tau is None else tau
        self.ref_rules = ref_rules or {}
        self.entries = []
        if cache_path and os.path.exists(cache_path):
            self.entries = [e for e in json.load(open(cache_path, encoding="utf-8"))
                            if NUMBER.search(e["passage"]) and QUANT_CUE.search(e["passage"])]
        else:
            self.discover()
            if cache_path:
                os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
                json.dump(self.entries, open(cache_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        self._embed()

    # ------------------------------------------------------------------ offline
    def discover(self):
        """One extractor call per corpus chunk; keep the chunks that read as a quantitative rule."""
        for src, chunk in zip(self.docs.sources, self.docs.chunks):
            ir = extract_rule(self.llm, chunk)
            if not ir:
                continue
            ir, fixes = validate_rule(ir, chunk)
            th = ir.get("threshold") or {}
            if not (ir.get("formula") or th.get("value") is not None):
                continue
            if not (NUMBER.search(chunk) and QUANT_CUE.search(chunk)):
                continue  # a quantitative rule states a number (digits or words) and a comparison or an operation on it
            paras = [l.strip(" -*0123456789.)") for l in self.llm.chat(PARAPHRASE_SYSTEM, f"PASSAGE:\n{strip_title(chunk)}", max_tokens=150).splitlines()]
            paras = [x for x in paras if len(x) > 10][:3]
            self.entries.append({"source": src, "passage": chunk, "ir": ir, "repairs": fixes,
                                 "ref_rule_id": self._ref_id(chunk, src), "paraphrases": paras})

    def _ref_id(self, chunk, src):
        """Reference rule whose passage keywords occur in the chunk (table setting only); None otherwise."""
        best, best_key = None, (0, 0)
        for rid, r in self.ref_rules.items():
            kws = [k.lower() for k in r.get("passage_keywords", r.get("keywords", []))]
            n = sum(1 for k in kws if k in chunk.lower())
            # the count variant of a rule usually shares the passage of its compare variant, which the planner derives
            # from the question; prefer the non-aggregate entry on a tie, but accept a count-only rule (revision 2)
            key = (n, 0 if r.get("aggregate_over") else 1)
            if n > 0 and key > best_key and r.get("source", src) == src:
                best, best_key = rid, key
        return best

    # ------------------------------------------------------------------ online
    def _embed(self):
        """One vector per text of every entry: the rule sentence (title stripped) and the example questions written
        for it at discovery time; an entry's score is the maximum over its texts."""
        self.owner, texts = [], []
        for i, e in enumerate(self.entries):
            for x in [strip_title(e["passage"])] + list(e.get("paraphrases") or []):
                texts.append(x); self.owner.append(i)
        if not texts:
            self.emb = None
            return
        if self.docs.backend == "dense":
            self.emb = self.docs.model.encode(texts, normalize_embeddings=True)
        else:
            self.emb = self.docs.vec.transform(texts)

    def _sims(self, text):
        if self.emb is None:
            return []
        if self.docs.backend == "dense":
            q = self.docs.model.encode([text], normalize_embeddings=True)[0]
            raw = [float(s) for s in self.emb @ q]
        else:
            q = self.docs.vec.transform([text])
            raw = [float(s) for s in (self.emb @ q.T).toarray().ravel()]
        out = [-1.0] * len(self.entries)
        for s, i in zip(raw, self.owner):
            out[i] = max(out[i], s)
        return out

    def similarity(self, question, passage):
        """Cosine similarity between a question and one passage (used for passages supplied with a benchmark item)."""
        passage = strip_title(passage)
        if self.docs.backend == "dense":
            a, b = self.docs.model.encode([question, passage], normalize_embeddings=True)
            return float(a @ b)
        a, b = self.docs.vec.transform([question, passage])
        return float((a @ b.T).toarray()[0, 0])

    def detect(self, question, passage=None):
        """-> dict(passage, ir, ref_rule_id, score, is_rule, query) for the best candidate, or None when the corpus
        has no rules. The question is neutralised (entity names, dates and numbers removed) before embedding. A
        passage supplied with the question (rewritten rule of a benchmark item) is the candidate itself; its reference
        IR is that of the discovered passage most similar to it (passage-to-passage, not question-to-passage)."""
        q = neutralise(question, self.entities)
        sims = self._sims(q)
        if not sims:
            return None
        i = max(range(len(sims)), key=lambda k: sims[k])
        best = dict(self.entries[i])
        best["score"], best["query"] = sims[i], q
        if passage:
            psims = self._sims(strip_title(passage))
            j = max(range(len(psims)), key=lambda k: psims[k])
            best = dict(self.entries[j])
            best["passage"], best["query"] = passage, q
            best["score"] = max(sims[i], self.similarity(q, passage))
            best["ir"] = None  # extracted (llm) or patched from the reference IR (table) by the pipeline
        best["is_rule"] = best["score"] >= self.tau
        return best
