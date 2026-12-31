import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    host: str = "127.0.0.1"
    port: int = 8782
    data_path: str = "data/finance.json"
    max_body_bytes: int = 262144

    def __post_init__(self):
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("host must be a non-empty string")
        if isinstance(self.port, bool) or not isinstance(self.port, int) \
                or not 0 <= self.port <= 65535:
            raise ValueError("port must be between 0 and 65535")
        if not isinstance(self.data_path, str) or not self.data_path.strip():
            raise ValueError("data_path must be a non-empty string")
        if isinstance(self.max_body_bytes, bool) \
                or not isinstance(self.max_body_bytes, int) \
                or self.max_body_bytes <= 0:
            raise ValueError("max_body_bytes must be a positive integer")

    @classmethod
    def from_env(cls):
        raw = os.getenv("FINANCE_PORT")
        try:
            port = int(raw) if raw is not None else 8782
        except ValueError as exc:
            raise ValueError(f"FINANCE_PORT must be an integer, got {raw!r}") from exc
        return cls(host=os.getenv("FINANCE_HOST", "127.0.0.1"), port=port,
                   data_path=os.getenv("FINANCE_DATA", "data/finance.json"))
