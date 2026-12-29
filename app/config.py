import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    token: str
    max_file_mb: int = int(os.getenv("MAX_FILE_MB", "20"))
    max_seconds: int = int(os.getenv("MAX_SECONDS", "900"))
    max_output_mb: int = int(os.getenv("MAX_OUTPUT_MB", "49"))
    output_crf: int = int(os.getenv("OUTPUT_CRF", "23"))

    @classmethod
    def from_env(cls):
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise RuntimeError("متغیر BOT_TOKEN در Secrets تنظیم نشده است.")
        return cls(token=token)
