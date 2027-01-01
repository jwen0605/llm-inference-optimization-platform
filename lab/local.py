"""Measure generation with and without the per-request Transformers KV cache."""
import argparse
import statistics
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="Qwen/Qwen2.5-3B-Instruct")
    args = parser.parse_args()
    import torch
    import transformers
    if not torch.cuda.is_available():
        parser.error("A CUDA GPU is required")
    print(args.model, torch.cuda.get_device_name(), torch.__version__, transformers.__version__)
    tokenizer = transformers.AutoTokenizer.from_pretrained(args.model)
    model = transformers.AutoModelForCausalLM.from_pretrained(
        args.model, torch_dtype=torch.float16).to("cuda").eval()
    print("Revision", getattr(model.config, "_commit_hash", None))
    tokens = tokenizer.encode("Employees request sick leave through the HR portal. ",
                              add_special_tokens=False)
    for size in (128, 512, 1024):
        ids = torch.tensor([(tokens * (size // len(tokens) + 1))[:size]], device="cuda")
        mask = torch.ones_like(ids)
        samples = {False: [], True: []}
        for trial in range(4):
            for enabled in ([False, True] if trial % 2 == 0 else [True, False]):
                torch.cuda.synchronize()
                start = time.perf_counter()
                with torch.inference_mode():
                    output = model.generate(input_ids=ids, attention_mask=mask,
                                            max_new_tokens=100, min_new_tokens=100,
                                            use_cache=enabled, do_sample=False,
                                            pad_token_id=tokenizer.eos_token_id)
                torch.cuda.synchronize()
                elapsed = time.perf_counter() - start
                if output.shape[-1] != size + 100:
                    raise RuntimeError("Unexpected generation length")
                if trial:
                    samples[enabled].append(elapsed)
        off, on = (statistics.median(samples[k]) for k in (False, True))
        print(size, samples, flush=True)
        print(f"Median off {off:.3f}s | on {on:.3f}s | {off/on:.2f}x | reduction {1-on/off:.2%}")


if __name__ == "__main__":
    main()
