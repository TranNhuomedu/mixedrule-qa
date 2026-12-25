"""Hybrid RAG pipeline: router -> {text-to-SQL, dense document retrieval, forecast tool} -> grounded generation.

Modes: llm_only, text_rag, sql_rag, hybrid (router + all tools), hybrid_norouter (always all tools).
"""
import glob
import json
import os
import re
import sqlite3
import time

from .llm import parse_json
from .prompts import GEN_SYSTEM, ROUTER_SYSTEM, SQL_SYSTEM


_EMBED_CACHE = {}


class DocRetriever:
    def __init__(self, doc_dir, model_name=None):
        self.chunks, self.sources = [], []
        for path in sorted(glob.glob(os.path.join(doc_dir, "*.md"))):
            text = open(path, encoding="utf-8").read()
            fname, title = os.path.basename(path), text.splitlines()[0].lstrip("# ")
            for p in re.split(r"\n(?=- )|\n\n", text):
                p = p.strip()
                if p and not p.startswith("#"):
                    self.chunks.append(f"{title}: {p}")
                    self.sources.append(fname)
        self.backend = "tfidf"
        if os.environ.get("EMBED_DISABLE") != "1":
            try:
                name = model_name or os.environ.get("EMBED_MODEL", "BAAI/bge-m3")
                if name not in _EMBED_CACHE:  # one copy per process: several modes in one run must not reload it
                    from sentence_transformers import SentenceTransformer
                    _EMBED_CACHE[name] = SentenceTransformer(name)
                self.model = _EMBED_CACHE[name]
                self.emb = self.model.encode(self.chunks, normalize_embeddings=True)
                self.backend = "dense"
            except Exception as e:  # noqa: BLE001
                print("dense embeddings unavailable, using TF-IDF:", e)
        if self.backend == "tfidf":
            from sklearn.feature_extraction.text import TfidfVectorizer
            self.vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit(self.chunks)
            self.mat = self.vec.transform(self.chunks)

    def retrieve(self, query, k=4):
        if self.backend == "dense":
            scores = self.emb @ self.model.encode([query], normalize_embeddings=True)[0]
        else:
            scores = (self.mat @ self.vec.transform([query]).T).toarray().ravel()
        idx = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [(self.sources[i], self.chunks[i], float(scores[i])) for i in idx]


class SQLRetriever:
    def __init__(self, db_path, llm, max_retries=2):
        self.conn, self.llm, self.max_retries = sqlite3.connect(db_path, check_same_thread=False), llm, max_retries

    def retrieve(self, question):
        prompt, sql, error = question, None, None
        for attempt in range(self.max_retries + 1):
            sql = re.sub(r"```(?:sql)?", "", self.llm.chat(SQL_SYSTEM, prompt, max_tokens=400)).strip().rstrip(";")
            if not sql.lower().startswith(("select", "with")):
                error = "Only SELECT/WITH statements are allowed"
            else:
                try:
                    cur = self.conn.execute(sql)
                    cols = [d[0] for d in cur.description]
                    return {"sql": sql, "columns": cols, "rows": cur.fetchmany(60), "error": None, "attempts": attempt + 1}
                except sqlite3.Error as e:
                    error = str(e)
            prompt = f"{question}\n\nYour previous SQL:\n{sql}\nfailed with error: {error}\nWrite a corrected query."
        return {"sql": sql, "columns": [], "rows": [], "error": error, "attempts": self.max_retries + 1}


def resolve_entity(names, text):
    """Name of the database entity (commodity or market) mentioned in `text`: the longest full name that occurs as a
    whole word wins ("Beans (dry)" over "Beans"); only if no full name occurs is the part before a parenthesis tried
    ("maize" for "Maize (white)"). Whole-word matching: "rice" must not match "price"."""
    tl = text.lower()

    def hit(n):
        return re.search(r"(?<!\w)" + re.escape(n.lower()) + r"(?!\w)", tl) is not None
    full = [n for n in names if hit(n)]
    if full:
        return max(full, key=len)
    base = [n for n in names if " (" in n and hit(n.split(" (")[0])]
    return max(base, key=len) if base else None


class ForecastTool:
    """Resolves commodity/market names mentioned in the question and calls the forecaster."""

    def __init__(self, db_path):
        from .forecast import Forecaster
        self.f = Forecaster(db_path)
        self.commodities = [r[0] for r in self.f.conn.execute("SELECT commodity FROM commodities")]
        self.markets = [r[0] for r in self.f.conn.execute("SELECT market FROM markets")]

    def run(self, question, horizon=3):
        ql = question.lower()
        c = resolve_entity(self.commodities, question)
        m = resolve_entity(self.markets, question)
        if not c:
            return {"error": "could not identify the commodity in the question"}
        if not m:
            m = self.markets[0]
        return self.f.forecast(c, m, horizon)


class HybridRAG:
    def __init__(self, db_path, doc_dir, llm, sql_llm=None, mode="hybrid", k_docs=4):
        assert mode in ("llm_only", "text_rag", "sql_rag", "hybrid", "hybrid_norouter", "hybrid_rules")
        self.mode, self.llm, self.k = mode, llm, k_docs
        self.docs = DocRetriever(doc_dir) if mode in ("text_rag", "hybrid", "hybrid_norouter", "hybrid_rules") else None
        self.sql = SQLRetriever(db_path, sql_llm or llm) if mode in ("sql_rag", "hybrid", "hybrid_norouter", "hybrid_rules") else None
        self.fc = ForecastTool(db_path) if mode in ("hybrid", "hybrid_norouter", "hybrid_rules") else None
        # paper 2: rule-grounded evaluation of mixed questions (rules.py). RULE_SOURCE=table uses the hand-written
        # Rule IRs in docs/rules.json (reference); RULE_SOURCE=llm extracts the IR from the retrieved passage.
        self.rules = None
        if mode == "hybrid_rules":
            from .rules import RuleTable
            self.rules = RuleTable(os.path.join(doc_dir, "rules.json"))
            self.rule_conn = sqlite3.connect(db_path, check_same_thread=False)
            self.rule_source = os.environ.get("RULE_SOURCE", "table")
            self.rule_llm_sql = os.environ.get("RULE_LLM_SQL", "0") == "1"
            # RULE_DETECT=dense: no keyword table; rules are discovered in the corpus by the extractor and matched to the
            # question by embedding similarity (rule_detect.py). The cache is keyed by corpus and extractor model.
            self.rule_detect = os.environ.get("RULE_DETECT", "keyword")
            self.rule_index = None
            if self.rule_detect in ("dense", "dense_router"):
                from .rule_detect import RuleIndex
                tag = re.sub(r"[^A-Za-z0-9]+", "_", f"{os.path.basename(os.path.normpath(doc_dir))}_{getattr(llm, 'model', 'llm')}")
                cache = os.environ.get("RULE_INDEX_CACHE") or os.path.join("results", "rule_index", tag + "_v3.json")
                self.rule_index = RuleIndex(self.docs, llm, cache_path=cache, ref_rules=self.rules.rules,
                                            entities=self.fc.commodities + self.fc.markets if self.fc else [])

    def route(self, question):
        r = self.llm.chat(ROUTER_SYSTEM, question, max_tokens=5).strip().lower().strip(".")
        return r if r in ("structured", "unstructured", "mixed", "predictive") else "mixed"

    def answer(self, question, passage=None):
        """passage: optional rule text that overrides the corpus (MixedRule-QA perturbed items); it is shown to the
        generator as a document chunk and used by the rule module instead of the retrieved passage."""
        t0 = time.time()
        route, sql_res, doc_res, fc_res, evidence = None, None, None, None, []
        if self.mode in ("hybrid", "hybrid_rules"):
            route = self.route(question)
        rule_res = None
        rule_cue = any(w in question.lower() for w in ("policy", "rule", "approval", "budget", "classified", "threshold",
                                                       "quy tắc", "chính sách", "xếp loại", "phê duyệt", "ngân sách", "tài liệu",
                                                       "quy định", "regulation"))
        if self.rules is not None and self.rule_detect == "dense":
            # the detector decides alone: no route condition and no cue list
            rule_res = self._apply_rule(question, passage, strict=False) if self._is_application(question) else None
        elif self.rules is not None and self.rule_detect == "dense_router":
            # the LLM router decides that the question applies a rule (mixed); the detector locates the passage
            rule_res = self._apply_rule(question, passage, strict=False) if (route == "mixed" and self._is_application(question)) else None
        elif self.rules is not None and (route == "mixed" or rule_cue) and self._is_application(question):
            rule_res = self._apply_rule(question, passage, strict=(route != "mixed"))
        if rule_res is not None:
            from .rules import verbalize
            evidence.append("[RULE] " + (str(rule_res) if os.environ.get("RULE_EVIDENCE") == "raw" else verbalize(rule_res)))
        use_sql = self.sql and (self.mode in ("sql_rag", "hybrid_norouter") or (route in ("structured", "mixed") and rule_res is None))
        use_docs = self.docs and (self.mode in ("text_rag", "hybrid_norouter") or route in ("unstructured", "mixed"))
        use_fc = self.fc and (self.mode == "hybrid_norouter" or route == "predictive")
        if use_sql:
            sql_res = self.sql.retrieve(question)
            evidence.append(f"[SQL] query: {sql_res['sql']}\ncolumns: {sql_res['columns']}\nrows: {sql_res['rows']}" if sql_res["error"] is None
                            else f"[SQL] query failed: {sql_res['error']}")
        if use_docs:
            doc_res = self.docs.retrieve(question, self.k)
            if passage:
                doc_res = [("policy_override.md", passage, 1.0)] + list(doc_res)[: max(self.k - 1, 0)]
            evidence += [f"[DOC:{src}] {chunk}" for src, chunk, _ in doc_res]
        if use_fc:
            fc_res = self.fc.run(question)
            evidence.append(f"[FORECAST] {fc_res}")
        user = (f"Question: {question}\n(No evidence available; answer from general knowledge and say if you cannot know.)"
                if self.mode == "llm_only" else "Evidence:\n" + "\n\n".join(evidence) + f"\n\nQuestion: {question}")
        if rule_res is not None and os.environ.get("RULE_DIRECT") == "1" and not (rule_res.get("result") or {}).get("error"):
            # ablation: the answer is the code-verbalised RESULT itself, no LLM generation (isolates generator errors)
            from .rules import direct_answer
            out = direct_answer(rule_res)
        else:
            out = parse_json(self.llm.chat(GEN_SYSTEM, user))
        ans = out.get("answer")
        if ans is not None and not isinstance(ans, str):
            ans = json.dumps(ans, ensure_ascii=False) if isinstance(ans, (dict, list)) else str(ans)
        return {"question": question, "mode": self.mode, "route": route, "answer": ans, "value": out.get("value"),
                "evidence": evidence, "sql": sql_res, "docs": doc_res, "forecast": fc_res, "rule": rule_res,
                "latency_s": round(time.time() - t0, 3)}

    def _is_application(self, question):
        """A rule is applied only when the question asks to apply it to a concrete entity (a commodity or market of the
        database is named) and is not a definition question ("how is a market classified ...")."""
        ql = question.lower()
        if re.match(r"^\s*(how is|how are|what is|what does|what are|when do|when does|define|explain|which document|according to which)", ql):
            return False
        names = [c.lower().split(" (")[0] for c in self.fc.commodities] + [m.lower() for m in self.fc.markets] if self.fc else []
        return any(re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", ql) for n in names)

    MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                           "september", "october", "november", "december"], 1)}

    def _as_of(self, ql):
        """Reference month named in the question ('as of March 2019', 'tính đến tháng 3/2019') -> the last date in the
        table within that month, or None (= latest)."""
        y = mo = None
        m = re.search(r"as of (" + "|".join(self.MONTHS) + r")\s+(\d{4})", ql)
        if m:
            mo, y = self.MONTHS[m.group(1)], int(m.group(2))
        else:
            m = re.search(r"(?:tính đến |đến |vào )?tháng\s*(\d{1,2})\s*[/\-]\s*(\d{4})", ql)
            if m:
                mo, y = int(m.group(1)), int(m.group(2))
        if not y:
            return None
        r = self.rule_conn.execute("SELECT MAX(date) FROM prices WHERE strftime('%Y-%m', date)=?", (f"{y:04d}-{mo:02d}",)).fetchone()
        return r[0] if r and r[0] else f"{y:04d}-{mo:02d}-28"

    def _apply_rule(self, question, passage=None, strict=False):
        """Retrieve the governing passage, obtain its Rule IR, compute both sides in SQL and compare in code.
        RULE_SOURCE=table: reference IR from docs/rules.json (passage numbers re-read when a rewritten passage is given).
        RULE_SOURCE=llm  : the IR is extracted by the LLM from the passage alone; nothing from rules.json is used
                           except that rules.json decides whether the question is a rule question at all."""
        from .rules import answer_mixed, apply_question_scope, extract_rule, validate_rule
        hits = self.docs.retrieve(question, self.k)
        if passage:
            hits = [("policy_override.md", passage, 1.0)] + list(hits)
        rid, rule, chunk, detection = None, None, None, None
        if self.rule_index is not None:
            det = self.rule_index.detect(question, passage)
            if not det or not det["is_rule"]:
                return None
            detection = {"score": round(det["score"], 4), "source": det["source"], "ref_rule_id": det["ref_rule_id"]}
            chunk = det["passage"]
            if self.rule_source == "llm":
                rid, rule = "dense", det.get("ir") or {}  # extracted below from the detected passage
            else:
                rid = det["ref_rule_id"]
                rule = self.rules.rules.get(rid) if rid else None
                if rule is None:  # discovered rule without a reference entry: use the IR discovered offline
                    rid, rule = "discovered", det["ir"] or extract_rule(self.llm, chunk)
                    if rule is None:
                        return None
        else:
            for src, c, _ in hits:
                rid, rule = self.rules.match(c, question)
                if rule:
                    chunk = c
                    break
            if rule is None:  # no retrieved chunk carries the rule: fall back to the question cues alone
                rid, rule = self.rules.match("", question)
            if rule is None:
                return None
            if strict and not any(k.lower() in question.lower() for k in rule.get("question_cues", [])):
                return None  # off-route questions must name the rule explicitly
        extraction = None
        if self.rule_source == "llm":
            # the passage is the retrieved chunk whose keywords matched the rule (rules.json only names the rule, the
            # numbers are read from the text); a supplied (rewritten) passage overrides it
            if self.rule_index is not None:
                pass  # chunk is the detected passage
            elif not passage and os.environ.get("RULE_CHUNK") == "top1":
                chunk = hits[0][1] if hits else ""  # ablation: the top-ranked retrieved chunk, no keyword selection
            elif not passage:
                best = self.rules.best_passage(rule, hits)
                if best is None:  # governing passage not in the top-k: widen to the whole corpus (same keyword test)
                    best = self.rules.best_passage(rule, [(src, c, 0.0) for src, c in zip(self.docs.sources, self.docs.chunks)])
                chunk = best or chunk or (hits[0][1] if hits else "")
            else:
                chunk = passage
            chunk_ext = chunk
            if os.environ.get("RULE_STRIP_TITLE") == "1":
                # ablation (round 17): drop the document-title prefix of the chunk ("Procurement policy - summary: - ")
                # so that the extractor reads the same bare sentence as in the extraction benchmark
                import re as _re
                chunk_ext = _re.sub(r"^[^\n:]{0,160}:\s*(?:-\s*)?", "", chunk, count=1)
            ir, raws = extract_rule(self.llm, chunk_ext, return_raw=True)
            fixes = []
            if ir and os.environ.get("RULE_VALIDATE", "1") == "1":
                ir, fixes = validate_rule(ir, chunk)
            extraction = {"passage": chunk, "raw": raws, "repairs": fixes}
            if ir is None:
                return {"rule_id": "llm", "rule": {}, "quantities": [], "extraction": extraction,
                        "result": {"verdict": None, "error": "rule extraction failed"}}
            rule, rid = ir, "llm:" + str(rid)
        elif passage:
            from .rules import patch_rule_from_text
            rule = patch_rule_from_text(rule, passage)
        ql = question.lower()
        rule = apply_question_scope(rule, question, resolve_entity(self.fc.markets, question))
        slots = {"commodity": resolve_entity(self.fc.commodities, question) or self.fc.commodities[0],
                 "market": resolve_entity(self.fc.markets, question),
                 # the price type named by the rule table entry, else by the question, else the database default
                 "pricetype": rule.get("pricetype") or ("Retail" if ("retail" in ql or "bán lẻ" in ql) else
                              "Wholesale" if ("wholesale" in ql or "bán buôn" in ql) else
                              self.rule_conn.execute("SELECT pricetype FROM prices GROUP BY 1 ORDER BY COUNT(*) DESC").fetchone()[0])}
        as_of = self._as_of(ql)
        if as_of:
            slots["as_of"] = as_of
        try:
            res = answer_mixed(self.rule_conn, rule, slots, sql_llm=self.sql.llm if self.sql else None, use_llm_sql=self.rule_llm_sql)
        except Exception as e:  # noqa: BLE001  (a malformed extracted IR must not stop the run)
            res = {"rule": rule, "quantities": [], "result": {"verdict": None, "error": f"rule execution failed: {e}"}}
        if extraction:
            res["extraction"] = extraction
        if detection:
            res["detection"] = detection
        res["rule_id"] = rid
        return res
