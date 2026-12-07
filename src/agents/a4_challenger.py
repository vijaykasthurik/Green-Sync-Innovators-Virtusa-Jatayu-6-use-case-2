import json
from pathlib import Path

from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.contracts.obligation import Obligation

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "a4_challenger.md"


class A4Challenger:
    """Layer 4 A4 Challenger: sees A3's argument and argues why it may not apply."""

    name = "A4 · Challenger"
    slot = "a4"

    def __init__(self, client: LLMClient | None = None) -> None:
        if client is not None:
            self.client = client
        else:
            configs = load_model_configs()
            cfg = configs.get("a4") or configs["mid"]
            self.client = LLMClient(slot="a4", config=cfg)
        self.last_model_used: str = self.client.config.model
        self._system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def run(
        self,
        ob: Obligation,
        advocate_argument: str,
        profile_values: dict[str, object],
    ) -> str:
        user_msg = (
            f"OBLIGATION:\n{ob.model_dump_json()}\n\n"
            f"A3 ADVOCATE ARGUMENT:\n{advocate_argument}\n\n"
            f"PROFILE VALUES:\n{json.dumps(profile_values, sort_keys=True, default=str)}"
        )
        out, usage = self.client.complete(self._system_prompt, user_msg)
        self.last_model_used = usage.model or self.client.config.model
        return str(out).strip()
