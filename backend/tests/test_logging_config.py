"""The project's own loggers are configured (audit F10). Database-free."""

import logging

from django.conf import settings


def test_logging_settings_keep_existing_loggers_enabled():
    assert settings.LOGGING["version"] == 1
    assert settings.LOGGING["disable_existing_loggers"] is False


def test_application_loggers_log_to_the_console_at_info():
    for name in ("config", "apps"):
        logger = logging.getLogger(name)
        assert logger.level == logging.INFO
        assert any(isinstance(handler, logging.StreamHandler) for handler in logger.handlers)


def test_the_health_logger_inherits_the_configuration():
    logger = logging.getLogger("config.health")
    assert not logger.disabled
    assert logger.getEffectiveLevel() == logging.INFO
