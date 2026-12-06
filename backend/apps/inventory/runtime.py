"""The loaded inventory dataset, validated at start-up (ADR-0013 owner decision 6).

``AppConfig.ready()`` calls ``build_runtime`` when the API is enabled. Any problem with the
configured dataset or its files raises ``ImproperlyConfigured`` with a clear message, so the process
does not start with a wrong profile, dataset or chain. Nothing falls back to something else.
"""

from dataclasses import dataclass

from django.core.exceptions import ImproperlyConfigured

from .config import SUPPORTED_PROFILE, InventoryConfig
from .repository import Dataset, DatasetError, load_dataset, read_manifest


@dataclass(frozen=True, slots=True)
class InventoryRuntime:
    config: InventoryConfig
    dataset: Dataset


_runtime: InventoryRuntime | None = None


def build_runtime(config: InventoryConfig) -> InventoryRuntime:
    """Validate the dataset files against the configuration and load them."""
    try:
        manifest = read_manifest(config.data_dir)
    except DatasetError as error:
        raise ImproperlyConfigured(str(error)) from None
    profile = manifest["profile"]
    if profile != SUPPORTED_PROFILE:
        raise ImproperlyConfigured(
            f"the manifest names the profile {profile!r}, but the configured profile is "
            f"{SUPPORTED_PROFILE!r}"
        )

    data_dir = config.data_dir
    dataset_dir = data_dir / "defective" if config.dataset == "defective" else data_dir
    try:
        dataset = load_dataset(dataset_dir, config.chain_id)
    except DatasetError as error:
        raise ImproperlyConfigured(
            f"the {config.dataset} dataset cannot be used: {error}"
        ) from None
    return InventoryRuntime(config=config, dataset=dataset)


def set_runtime(runtime: InventoryRuntime | None) -> None:
    global _runtime
    _runtime = runtime


def get_runtime() -> InventoryRuntime:
    if _runtime is None:
        raise ImproperlyConfigured(
            "the inventory API is not enabled (INVENTORY_DATA_DIR is not set)"
        )
    return _runtime
