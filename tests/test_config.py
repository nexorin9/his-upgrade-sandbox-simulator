"""Tests for src.config configuration module."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from src.config import (
    Config,
    DEFAULT_DB_PATH,
    DEFAULT_HOST,
    DEFAULT_IMPACT_THRESHOLD,
    DEFAULT_LOG_LEVEL,
    DEFAULT_PORT,
    DEFAULT_PROPAGATION_TIMEOUT_MS,
    get_config,
    reload_config,
)


class TestConfigDefaults:
    """Test configuration default values."""

    def test_default_port(self):
        """Test default port when not specified."""
        cfg = Config(env_path=Path("/nonexistent/.env"))
        assert cfg.port == DEFAULT_PORT

    def test_default_host(self):
        """Test default host when not specified."""
        cfg = Config(env_path=Path("/nonexistent/.env"))
        assert cfg.host == DEFAULT_HOST

    def test_default_log_level(self):
        """Test default log level when not specified."""
        cfg = Config(env_path=Path("/nonexistent/.env"))
        assert cfg.log_level == DEFAULT_LOG_LEVEL

    def test_default_db_path(self):
        """Test default database path when not specified."""
        cfg = Config(env_path=Path("/nonexistent/.env"))
        assert cfg.db_path == DEFAULT_DB_PATH

    def test_default_impact_threshold(self):
        """Test default impact threshold when not specified."""
        cfg = Config(env_path=Path("/nonexistent/.env"))
        assert cfg.default_impact_threshold == DEFAULT_IMPACT_THRESHOLD

    def test_default_propagation_timeout(self):
        """Test default propagation timeout when config.yaml missing."""
        cfg = Config(config_path=Path("/nonexistent/config.yaml"))
        assert cfg.propagation_timeout_ms == DEFAULT_PROPAGATION_TIMEOUT_MS

    def test_default_output_formats(self):
        """Test default output formats when config.yaml missing."""
        cfg = Config(config_path=Path("/nonexistent/config.yaml"))
        assert cfg.output_formats == ["json", "html"]

    def test_default_module_categories_empty(self):
        """Test default module categories is empty list when config.yaml missing."""
        cfg = Config(config_path=Path("/nonexistent/config.yaml"))
        assert cfg.default_module_categories == []


class TestConfigEnvLoading:
    """Test loading configuration from .env file."""

    def test_load_port_from_env(self):
        """Test PORT is loaded from .env file."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("PORT=9000\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.port == 9000

    def test_load_host_from_env(self):
        """Test HOST is loaded from .env file."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("HOST=127.0.0.1\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.host == "127.0.0.1"

    def test_load_log_level_from_env(self):
        """Test LOG_LEVEL is loaded from .env file."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("LOG_LEVEL=DEBUG\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.log_level == "DEBUG"

    def test_load_db_path_from_env(self):
        """Test DB_PATH is loaded from .env file."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("DB_PATH=/custom/path.db\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.db_path == "/custom/path.db"

    def test_load_impact_threshold_from_env(self):
        """Test DEFAULT_IMPACT_THRESHOLD is loaded from .env file."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("DEFAULT_IMPACT_THRESHOLD=5\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.default_impact_threshold == 5

    def test_load_api_key_from_env(self):
        """Test API_KEY is loaded from .env file."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("API_KEY=secret-key-123\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.api_key == "secret-key-123"

    def test_api_key_empty_returns_none(self):
        """Test API_KEY empty string returns None."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("API_KEY=\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.api_key is None

    def test_missing_api_key_returns_none(self):
        """Test missing API_KEY returns None."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("PORT=8000\n")
            f.flush()
            cfg = Config(env_path=Path(f.name))
            assert cfg.api_key is None


class TestConfigYamlLoading:
    """Test loading configuration from config.yaml."""

    def test_load_impact_thresholds_from_yaml(self):
        """Test impact_thresholds is loaded from config.yaml."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("impact_thresholds:\n  green: 0-1\n  yellow: 2-3\n  red: 4+\n")
            f.flush()
            cfg = Config(config_path=Path(f.name))
            assert cfg.impact_thresholds["green"] == "0-1"
            assert cfg.impact_thresholds["yellow"] == "2-3"
            assert cfg.impact_thresholds["red"] == "4+"

    def test_load_module_categories_from_yaml(self):
        """Test module categories is loaded from config.yaml."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False, encoding="utf-8") as f:
            f.write("default_module_categories:\n  - 挂号\n  - 收费\n  - 医嘱\n")
            f.flush()
            cfg = Config(config_path=Path(f.name))
            assert cfg.default_module_categories == ["挂号", "收费", "医嘱"]

    def test_load_propagation_timeout_from_yaml(self):
        """Test propagation_timeout_ms is loaded from config.yaml."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("propagation_timeout_ms: 3000\n")
            f.flush()
            cfg = Config(config_path=Path(f.name))
            assert cfg.propagation_timeout_ms == 3000

    def test_load_output_formats_from_yaml(self):
        """Test output_formats is loaded from config.yaml."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("output_formats:\n  - json\n  - html\n  - csv\n")
            f.flush()
            cfg = Config(config_path=Path(f.name))
            assert cfg.output_formats == ["json", "html", "csv"]


class TestConfigGetMethod:
    """Test Config.get() method with dot notation."""

    def test_get_simple_key(self):
        """Test getting a simple key."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("value: test\n")
            f.flush()
            cfg = Config(config_path=Path(f.name))
            assert cfg.get("value") == "test"

    def test_get_nested_key(self):
        """Test getting a nested key with dot notation."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("impact_thresholds:\n  green: 0-1\n")
            f.flush()
            cfg = Config(config_path=Path(f.name))
            assert cfg.get("impact_thresholds.green") == "0-1"

    def test_get_nonexistent_key_returns_default(self):
        """Test getting nonexistent key returns default."""
        cfg = Config(config_path=Path("/nonexistent/config.yaml"))
        assert cfg.get("nonexistent.key", "default") == "default"

    def test_get_with_default_none(self):
        """Test getting nonexistent key with None default."""
        cfg = Config(config_path=Path("/nonexistent/config.yaml"))
        assert cfg.get("nonexistent.key") is None


class TestConfigGlobalInstance:
    """Test global configuration instance."""

    def test_get_config_returns_same_instance(self):
        """Test get_config() returns singleton."""
        reload_config(env_path=Path("/nonexistent/.env"), config_path=Path("/nonexistent/config.yaml"))
        cfg1 = get_config()
        cfg2 = get_config()
        assert cfg1 is cfg2

    def test_reload_config_creates_new_instance(self):
        """Test reload_config() creates new instance."""
        reload_config(env_path=Path("/nonexistent/.env"), config_path=Path("/nonexistent/config.yaml"))
        cfg1 = get_config()
        cfg2 = reload_config()
        assert cfg1 is not cfg2