"""Tests for config module."""

import os
import pytest


def test_config_validate_config_requires_bot_token():
    """Test that validate_config raises RuntimeError without BOT_TOKEN."""
    import importlib
    import config
    importlib.reload(config)
    
    # Temporarily unset BOT_TOKEN
    original_token = os.environ.get("BOT_TOKEN")
    if "BOT_TOKEN" in os.environ:
        del os.environ["BOT_TOKEN"]
    
    try:
        with pytest.raises(RuntimeError, match="BOT_TOKEN is not set"):
            config.validate_config()
    finally:
        # Restore original token
        if original_token:
            os.environ["BOT_TOKEN"] = original_token


def test_config_validate_config_succeeds_with_bot_token():
    """Test that validate_config succeeds with BOT_TOKEN set."""
    import importlib
    import config
    importlib.reload(config)
    
    # Set a test token
    os.environ["BOT_TOKEN"] = "test_token_12345"
    
    try:
        config.validate_config()
        assert config.BOT_TOKEN == "test_token_12345"
    finally:
        del os.environ["BOT_TOKEN"]
