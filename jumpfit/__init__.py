"""jumpfit: deterministic gap reachability for 2D platformers."""

from .model import (
    ConfigError,
    DISCLAIMER_ZH,
    JumpConfig,
    MAX_SWEEP_SAMPLES,
    MODEL_ID,
    MODES,
    VERSION,
    evaluate,
    sweep_gap,
)

__all__ = [
    "ConfigError",
    "DISCLAIMER_ZH",
    "JumpConfig",
    "MAX_SWEEP_SAMPLES",
    "MODEL_ID",
    "MODES",
    "VERSION",
    "evaluate",
    "sweep_gap",
]
