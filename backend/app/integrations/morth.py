"""Manual connectivity probe for the synthetic service."""

from urllib.request import urlopen
import json
from app.core.config import settings


def health():
    with urlopen(
        settings.morth_api_base_url.rstrip("/") + "/health", timeout=3
    ) as response:
        return json.load(response)


if __name__ == "__main__":
    print(health())
