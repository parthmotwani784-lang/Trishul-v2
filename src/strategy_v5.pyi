from typing import Literal

class Approval:
    strategy_id: str
    configuration_digest: str
    reviewer: str
    evidence_digest: str
    deployment: Literal["shadow", "active", "suspended"]
    def __init__(
        self,
        strategy_id: str,
        configuration_digest: str,
        reviewer: str,
        evidence_digest: str,
        deployment: Literal["shadow", "active", "suspended"],
    ) -> None: ...
