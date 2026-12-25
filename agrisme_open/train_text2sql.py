"""QLoRA fine-tuning of an open-weight LLM for domain text-to-SQL, sized for one RTX 5080 (16 GB).

Usage:
  python -m agrisme_open.train_text2sql --base Qwen/Qwen2.5-Coder-7B-Instruct --data data/sft --out models/t2sql-7b-qlora
  python -m agrisme_open.train_text2sql --base Qwen/Qwen2.5-3B-Instruct --out models/t2sql-3b-qlora --no_4bit   # LoRA in bf16

Memory budget (measured values to be reported in the paper):
  7B, 4-bit NF4 weights ~4.5 GB + LoRA r=16 + gradient checkpointing, seq 1024, batch 4 x grad-accum 4  ->  ~9-11 GB
  3B, bf16 weights ~6 GB + LoRA                                                                        ->  ~10 GB
Requirements: torch>=2.7 with CUDA 12.8 (Blackwell/RTX 50 series), transformers, peft, trl, bitsandbytes>=0.45, datasets.

Evaluation of the adapter is done by run_experiments.py (execution accuracy on the benchmark) and by
eval_text2sql.py on dev.jsonl / heldout_families.jsonl.
"""
import argparse
import json
import os
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    ap.add_argument("--data", default="data/sft")
    ap.add_argument("--out", default="models/t2sql-7b-qlora")
    ap.add_argument("--epochs", type=float, default=2.0)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--r", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--max_len", type=int, default=1024)
    ap.add_argument("--bs", type=int, default=4)
    ap.add_argument("--grad_accum", type=int, default=4)
    ap.add_argument("--no_4bit", action="store_true")
    ap.add_argument("--merge", action="store_true", help="also save merged fp16 weights (needed for Ollama/vLLM serving)")
    a = ap.parse_args()

    import torch
    from datasets import load_dataset
    from peft import LoraConfig, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    tok = AutoTokenizer.from_pretrained(a.base)
    tok.pad_token = tok.pad_token or tok.eos_token
    quant = None if a.no_4bit else BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                       bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(a.base, quantization_config=quant, torch_dtype=torch.bfloat16,
                                                 device_map={"": 0}, attn_implementation="sdpa")
    if not a.no_4bit:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    lora = LoraConfig(r=a.r, lora_alpha=a.alpha, lora_dropout=0.05, bias="none", task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])

    ds = load_dataset("json", data_files={"train": f"{a.data}/train.jsonl", "dev": f"{a.data}/dev.jsonl"})
    ds = ds.remove_columns([c for c in ds["train"].column_names if c != "messages"])

    # Build the config defensively: transformers/TRL rename or drop arguments between releases
    # (e.g. transformers 5 removed warmup_ratio; older TRL used max_seq_length instead of max_length).
    import dataclasses
    supported = {f.name for f in dataclasses.fields(SFTConfig)}
    wanted = dict(output_dir=a.out, num_train_epochs=a.epochs, per_device_train_batch_size=a.bs,
                  gradient_accumulation_steps=a.grad_accum, learning_rate=a.lr, lr_scheduler_type="cosine",
                  warmup_ratio=0.03, warmup_steps=0.03, logging_steps=10, eval_strategy="epoch", evaluation_strategy="epoch",
                  save_strategy="epoch", bf16=True, gradient_checkpointing=True, max_length=a.max_len,
                  max_seq_length=a.max_len, assistant_only_loss=True, packing=False, report_to="none", seed=0)
    if "warmup_ratio" in supported:
        wanted.pop("warmup_steps")
    if "eval_strategy" in supported:
        wanted.pop("evaluation_strategy")
    if "max_length" in supported:
        wanted.pop("max_seq_length")
    dropped = [k for k in wanted if k not in supported]
    cfg = SFTConfig(**{k: v for k, v in wanted.items() if k in supported})
    if dropped:
        print("SFTConfig: ignored unsupported arguments", dropped)
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["dev"], processing_class=tok, peft_config=lora)
    t0 = time.time()
    trainer.train()
    stats = {"base": a.base, "train_minutes": round((time.time() - t0) / 60, 1), "n_train": len(ds["train"]),
             "peak_vram_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2), "gpu": torch.cuda.get_device_name(0)}
    trainer.save_model(a.out)
    json.dump(stats, open(os.path.join(a.out, "train_stats.json"), "w", encoding="utf-8"), indent=2)
    print(stats)
    if a.merge:
        from peft import PeftModel
        base = AutoModelForCausalLM.from_pretrained(a.base, torch_dtype=torch.bfloat16, device_map="cpu")
        merged = PeftModel.from_pretrained(base, a.out).merge_and_unload()
        merged.save_pretrained(a.out + "-merged"); tok.save_pretrained(a.out + "-merged")
        print("merged weights saved to", a.out + "-merged", "-> convert with `ollama create` or serve with vLLM")


if __name__ == "__main__":
    main()
