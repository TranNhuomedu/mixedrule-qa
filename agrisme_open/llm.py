"""LLM client for any OpenAI-compatible endpoint (Ollama, vLLM, OpenAI), plus an offline mock.

Environment variables:
  LLM_BASE_URL   default http://localhost:11434/v1 (Ollama)
  LLM_API_KEY    any string for local servers
  LLM_MODEL      generator/router model, e.g. qwen2.5:7b-instruct
  SQL_MODEL      optional separate model for text-to-SQL, e.g. the fine-tuned adapter served as `t2sql-7b`
  LLM_BACKEND=hf run a local HF model directly with transformers (LLM_MODEL = hub id or local dir; LLM_4BIT=1 default)
  LLM_MOCK=1     offline MockLLM (pipeline smoke test only; answers are not meaningful)
  LLM_TEMPERATURE / LLM_SEED   sampling temperature (0 = greedy, default) and seed for multi-seed evaluation
"""
import json
import os
import re
import time


class LLM:
    def __init__(self, model=None, temperature=None, seed=None):
        from openai import OpenAI
        self.model = model or os.environ.get("LLM_MODEL", "qwen2.5:7b-instruct")
        self.client = OpenAI(base_url=os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1"),
                             api_key=os.environ.get("LLM_API_KEY", "ollama"))
        self.temperature = float(os.environ.get("LLM_TEMPERATURE", 0.0)) if temperature is None else temperature
        self.seed = int(os.environ["LLM_SEED"]) if seed is None and os.environ.get("LLM_SEED") else seed
        self.tokens_in = self.tokens_out = 0

    def chat(self, system, user, max_tokens=800, adapter=False):
        kw = {"seed": self.seed} if self.seed is not None else {}
        r = self.client.chat.completions.create(model=self.model, temperature=self.temperature, max_tokens=max_tokens,
                                                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **kw)
        if r.usage:
            self.tokens_in += r.usage.prompt_tokens
            self.tokens_out += r.usage.completion_tokens
        return r.choices[0].message.content or ""


class HFLLM:
    """Run a local Hugging Face model directly (no server). Set LLM_BACKEND=hf and LLM_MODEL=<hub id or local dir>.
    LLM_4BIT=1 (default) loads in 4-bit NF4 so a 7B model needs ~5 GB VRAM."""

    def __init__(self, model=None, temperature=None, seed=None):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        self.model = model or os.environ.get("LLM_MODEL")
        self.temperature = float(os.environ.get("LLM_TEMPERATURE", 0.0)) if temperature is None else temperature
        self.seed = int(os.environ["LLM_SEED"]) if seed is None and os.environ.get("LLM_SEED") else seed
        if self.seed is not None:
            torch.manual_seed(self.seed)
        self.tok = AutoTokenizer.from_pretrained(self.model)
        quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16) \
            if os.environ.get("LLM_4BIT", "1") == "1" else None
        kw = dict(quantization_config=quant, device_map={"": 0})
        try:
            self.net = AutoModelForCausalLM.from_pretrained(self.model, dtype=torch.bfloat16, **kw)
        except TypeError:  # transformers < 5 uses torch_dtype
            self.net = AutoModelForCausalLM.from_pretrained(self.model, torch_dtype=torch.bfloat16, **kw)
        self.net.eval()
        self.tokens_in = self.tokens_out = 0
        # EXTRACT_ADAPTER=<dir>: a LoRA adapter (round 18, fine-tuned extractor) applied ONLY to the calls that ask for it
        # (extract_rule); router, generator and every other call run the base weights, so the comparison with the
        # untuned extractor changes nothing but the extractor.
        self.adapter = os.environ.get("EXTRACT_ADAPTER") or None
        if self.adapter:
            from peft import PeftModel
            self.net = PeftModel.from_pretrained(self.net, self.adapter)
            self.net.eval()

    def chat(self, system, user, max_tokens=800, adapter=False):
        import torch
        if self.adapter and not adapter:
            with self.net.disable_adapter():
                return self._chat(system, user, max_tokens)
        return self._chat(system, user, max_tokens)

    def _chat(self, system, user, max_tokens=800):
        import torch
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        # transformers>=5 returns a BatchEncoding here, older versions a tensor: handle both
        text = self.tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False)
        enc = self.tok(text, return_tensors="pt").to(self.net.device)
        ids = enc["input_ids"]
        with torch.no_grad():
            if self.temperature and self.temperature > 0:  # LLM_TEMPERATURE>0: sampling (multi-seed runs)
                out = self.net.generate(**enc, max_new_tokens=max_tokens, do_sample=True, temperature=self.temperature,
                                        top_p=0.9, pad_token_id=self.tok.eos_token_id)
            else:
                out = self.net.generate(**enc, max_new_tokens=max_tokens, do_sample=False, pad_token_id=self.tok.eos_token_id)
        gen = out[0, ids.shape[1]:]
        self.tokens_in += ids.shape[1]
        self.tokens_out += gen.shape[0]
        return self.tok.decode(gen, skip_special_tokens=True)


class MockLLM:
    model = "mock"
    tokens_in = tokens_out = 0

    def chat(self, system, user, max_tokens=800, adapter=False):
        time.sleep(0.001)
        u = user.lower()
        if "ROUTER" in system:
            if "expect" in u or "forecast" in u or "next month" in u:
                return "predictive"
            doc = any(w in u for w in ("policy", "rule", "flag", "unit", "wholesale", "certificate", "threshold", "heat treatment", "payment", "horizon", "classified", "imputed", "labelled"))
            num = any(w in u for w in ("average", "how many", "percent", "which market", "highest", "cheapest", "change", "budget"))
            return "mixed" if doc and num else "unstructured" if doc else "structured"
        if "translate" in system.lower():
            return "SELECT COUNT(*) FROM markets"
        if "JUDGE" in system:
            return '{"faithfulness": 1.0, "relevancy": 1.0}'
        if "Write three such questions" in system:
            return "Is a market expensive for this commodity?\nHow many markets are expensive?\nDoes the price change require approval?"
        if "extract ONE quantitative business rule" in system:
            if "percent" in u and "budget" not in u:
                return ('{"metric": "avg_price", "entity": "market", "window": {"length": 12, "unit": "month", "anchor": "latest"}, '
                        '"reference": {"scope": "national"}, "operator": ">", "threshold": {"value": 8, "unit": "percent", "relative_to": "reference"}, '
                        '"verdict_labels": {"true": "expensive", "false": "not expensive"}, "coverage": "full", "unsupported": null}')
            return '{"note": "no rule"}'
        if "REACT" in system:
            if "Observation" not in user:
                return "Thought: I need the data.\nAction: sql[SELECT AVG(price) FROM prices]"
            return "Thought: done.\nAction: finish[Mock agent answer: yes, expensive | 1]"
        if "PROGRAM" in system:
            return "```python\ndef solve(conn):\n    v = conn.execute('SELECT AVG(price) FROM prices').fetchone()[0]\n    return {'answer': 'Mock program answer %.1f' % v, 'value': v}\n```"
        if "DECOMPOSE" in system and "template will turn into SQL" in system:
            return ('{"reference_month": null, "quantities": [{"name": "market_avg", "kind": "window_average", "commodity": "Rice", "market": "An Giang", "months": 12, "anchor": "latest"}, '
                    '{"name": "national_avg", "kind": "window_average", "commodity": "Rice", "market": null, "months": 12, "anchor": "latest"}, '
                    '{"name": "prev", "kind": "point_value", "commodity": "Rice", "market": null, "months": 3, "anchor": "latest"}], "comparison": "market_avg vs national_avg"}')
        if "DECOMPOSE" in system:
            return '{"quantities": [{"name": "q1", "description": "average price of rice in the last 12 months"}], "comparison": "q1 vs threshold"}'
        return json.dumps({"answer": "Mock answer [SQL].", "value": None})


def get_llm(model_env="LLM_MODEL"):
    if os.environ.get("LLM_MOCK") == "1":
        return MockLLM()
    if os.environ.get("LLM_BACKEND", "openai") == "hf":
        return HFLLM(model=os.environ.get(model_env) or None)
    return LLM(model=os.environ.get(model_env) or None)


def parse_json(text):
    text = re.sub(r"```(?:json)?", "", text).strip().strip("`")
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {"answer": text, "value": None}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"answer": text, "value": None}
