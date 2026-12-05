"""Local API runner with JSON request logs and raw access logging disabled."""

import logging
import os

import uvicorn

from .main import app


def main() -> None:
    logger = logging.getLogger("evinexus.http")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(logging.INFO)
    uvicorn.run(
        app,
        host=os.getenv("EVINEXUS_API_HOST", "127.0.0.1"),
        port=int(os.getenv("EVINEXUS_API_PORT", "8000")),
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
