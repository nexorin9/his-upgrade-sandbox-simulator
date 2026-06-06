"""Configuration loader for HIS Upgrade Sandbox Simulator.

Loads settings from .env file and config.yaml with sensible defaults.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

# Default values
DEFAULT_PORT = 8000
DEFAULT_HOST = "0.0.0.0"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_DB_PATH = "./data/sandbox_history.db"
DEFAULT_IMPACT_THRESHOLD = 3
DEFAULT_PROPAGATION_TIMEOUT_MS = 5000


class Config:
    """Application configuration loaded from environment and YAML file."""

    def __init__(self, env_path: str | Path | None = None, config_path: str | Path | None = None):
        """Initialize configuration.

        Args:
            env_path: Path to .env file. Defaults to project root .env.example.
            config_path: Path to config.yaml. Defaults to project root config.yaml.
        """
        self._env: dict[str, str] = {}
        self._yaml: dict[str, Any] = {}

        if env_path is None:
            env_path = self._find_env_file()
        if config_path is None:
            config_path = self._find_config_file()

        self._load_env(env_path)
        self._load_yaml(config_path)

    def _find_env_file(self) -> Path:
        """Find .env.example in project root."""
        return Path(__file__).parent.parent / ".env.example"

    def _find_config_file(self) -> Path:
        """Find config.yaml in project root."""
        return Path(__file__).parent.parent / "config.yaml"

    def _load_env(self, env_path: Path) -> None:
        """Load environment variables from .env file."""
        if not env_path.exists():
            return

        with open(env_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, value = line.split("=", 1)
                    self._env[key.strip()] = value.strip()

    def _load_yaml(self, config_path: Path) -> None:
        """Load YAML configuration file."""
        if not config_path.exists():
            return

        with open(config_path, encoding="utf-8") as f:
            self._yaml = yaml.safe_load(f) or {}

    # Server settings
    @property
    def port(self) -> int:
        """HTTP server port."""
        val = self._env.get("PORT")
        return int(val) if val else DEFAULT_PORT

    @property
    def host(self) -> str:
        """HTTP server host."""
        return self._env.get("HOST", DEFAULT_HOST)

    @property
    def log_level(self) -> str:
        """Logging level."""
        return self._env.get("LOG_LEVEL", DEFAULT_LOG_LEVEL)

    # Database settings
    @property
    def db_path(self) -> str:
        """SQLite database path."""
        return self._env.get("DB_PATH", DEFAULT_DB_PATH)

    # Impact threshold settings
    @property
    def default_impact_threshold(self) -> int:
        """Default impact threshold for classification."""
        val = self._env.get("DEFAULT_IMPACT_THRESHOLD")
        return int(val) if val else DEFAULT_IMPACT_THRESHOLD

    @property
    def api_key(self) -> str | None:
        """API authentication key. Empty string means not configured."""
        return self._env.get("API_KEY", "") or None

    # YAML-based settings
    @property
    def impact_thresholds(self) -> dict[str, Any]:
        """Impact threshold configuration (green/yellow/red ranges)."""
        return self._yaml.get("impact_thresholds", {
            "green": "0-1",
            "yellow": "2-3",
            "red": "4+"
        })

    @property
    def default_module_categories(self) -> list[str]:
        """Default HIS module categories."""
        return self._yaml.get("default_module_categories", [])

    @property
    def propagation_timeout_ms(self) -> int:
        """Propagation timeout in milliseconds."""
        return self._yaml.get("propagation_timeout_ms", DEFAULT_PROPAGATION_TIMEOUT_MS)

    @property
    def output_formats(self) -> list[str]:
        """Supported output formats."""
        return self._yaml.get("output_formats", ["json", "html"])

    def get(self, key: str, default: Any = None) -> Any:
        """Get configuration value by key with dot notation support.

        Args:
            key: Configuration key in dot notation (e.g., 'impact_thresholds.green')
            default: Default value if key not found

        Returns:
            Configuration value or default
        """
        parts = key.split(".")
        value = self._yaml
        for part in parts:
            if isinstance(value, dict):
                value = value.get(part)
            else:
                return default
            if value is None:
                return default
        return value


# Global config instance
_config: Config | None = None


def get_config() -> Config:
    """Get global configuration instance (lazy initialization)."""
    global _config
    if _config is None:
        _config = Config()
    return _config


def reload_config(env_path: str | Path | None = None, config_path: str | Path | None = None) -> Config:
    """Reload configuration from files.

    Args:
        env_path: Optional path to .env file
        config_path: Optional path to config.yaml

    Returns:
        New Config instance
    """
    global _config
    _config = Config(env_path=env_path, config_path=config_path)
    return _config