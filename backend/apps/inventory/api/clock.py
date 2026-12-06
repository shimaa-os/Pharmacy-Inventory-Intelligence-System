"""The only place that reads the system clock (ADR-0013: the server decides the evaluation time)."""

from datetime import UTC, datetime

from ..config import InventoryConfig


def system_now() -> datetime:
    return datetime.now(UTC)


def evaluation_time(config: InventoryConfig) -> datetime:
    """Normal mode: the system clock. Demo mode: the fixed demo constant. Never the client."""
    if config.mode == "demo":
        assert config.demo_evaluation_time is not None  # guaranteed by load_inventory_config
        return config.demo_evaluation_time
    return system_now()
