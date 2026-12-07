class PipelineError(Exception):
    """Base exception for the pipeline."""


class DocIntelError(PipelineError):
    """Track A: the document cannot be processed. Carries .stage and .detail."""

    def __init__(self, stage: str, detail: str) -> None:
        self.stage = stage
        self.detail = detail
        super().__init__(f"[{stage}] {detail}")


class AgentError(PipelineError):
    """Track B: an agent call failed. Carries .agent, .retry_index, .detail."""

    def __init__(self, agent: str, retry_index: int, detail: str) -> None:
        self.agent = agent
        self.retry_index = retry_index
        self.detail = detail
        super().__init__(f"[{agent} retry={retry_index}] {detail}")


class CheckFailed(PipelineError):
    """Track B: a code check rejected the output. Carries .check, .reason."""

    def __init__(self, check: str, reason: str) -> None:
        self.check = check
        self.reason = reason
        super().__init__(f"[{check}] {reason}")
