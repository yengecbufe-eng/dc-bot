import os

from dotenv import load_dotenv

load_dotenv()


def optional_int(name: str) -> int | None:
    value = os.getenv(name)
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        raise RuntimeError(f"{name} gecerli bir Discord kanal/sunucu ID'si olmali.")


TOKEN = os.getenv("DISCORD_BOT_TOKEN", "").strip()
GUILD_ID = optional_int("GUILD_ID")
PROGRAMCI_KANAL_ID = optional_int("PROGRAMCI_KANAL_ID")
SATIS_KANAL_ID = optional_int("SATIS_KANAL_ID")
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "tiny")
