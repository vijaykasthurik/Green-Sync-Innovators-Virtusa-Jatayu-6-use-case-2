"""Verify NVIDIA NIM key and all four model slots with a real chat call."""

from src.agents.base import load_model_configs, model_family
from src.agents.client import LLMClient


def main() -> None:
    configs = load_model_configs()
    print(
        f"Resolved families: a1={configs['a1'].model} ({model_family(configs['a1'].model)}) | "
        f"a2={configs['a2'].model} ({model_family(configs['a2'].model)}) | "
        f"a3={configs['a3'].model} ({model_family(configs['a3'].model)}) | "
        f"a4={configs['a4'].model} ({model_family(configs['a4'].model)})"
    )
    for slot in ("a1", "a2", "a3", "a4", "a5", "mid"):
        cfg = configs[slot]
        client = LLMClient(slot=slot, config=cfg, use_cache=False)
        text, usage = client.complete(
            system="You are a concise assistant.",
            user="Reply with exactly: ok",
        )
        print(
            f"[{slot}] model={usage.model} latency_ms={usage.latency_ms} "
            f"tokens={usage.total_tokens} reply={text!r}"
        )


if __name__ == "__main__":
    main()
