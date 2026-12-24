"""Uvicorn worker"""

from uvicorn.workers import UvicornWorker


class DjangoUvicornWorker(UvicornWorker):
    """Custom configured Uvicorn Worker without lifespan"""

    CONFIG_KWARGS = {
        "loop": "zuvloop",
        "http": "zttp",
        "lifespan": "off",
        "ws": "wsproto",
    }

    _worker_id: int
