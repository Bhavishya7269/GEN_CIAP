import os
from pathlib import Path
from secrets import token_urlsafe

root = Path(__file__).resolve().parents[1]
try:
    with os.fdopen(
        os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as file:
        config = (
            (root / ".env.example")
            .read_text()
            .replace("DJANGO_SECRET_KEY=\n", f"DJANGO_SECRET_KEY={token_urlsafe(48)}\n")
        )
        for name in ("WEBHOOK_SECRET", "CRON_SECRET"):
            config = config.replace(f"{name}=\n", f"{name}={token_urlsafe(48)}\n")
        file.write(config)
    print("Created .env with a random local secret.")
except FileExistsError:
    print("Using existing .env.")
