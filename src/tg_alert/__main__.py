import asyncio

from tg_alert.config import Settings
from tg_alert.worker import run_worker


def main() -> None:
    """Запускает worker доставки."""

    asyncio.run(run_worker(Settings()))


if __name__ == "__main__":
    main()
