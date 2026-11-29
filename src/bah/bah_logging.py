"""
BAH logging module
"""
import logging
import os

from bah.exceptions import BAHException


def setup_logger(name: str) -> logging.Logger:
    """
    Set up a logger

    :param name: Name of the logger
    :return:
    """
    # Get the correct log level
    match name:
        case 'bah-main':
            env_var_name = 'BAH_MAIN_LOG_LEVEL'
        case 'bah-audio-controller':
            env_var_name = 'BAH_AUDIO_LOG_LEVEL'
        case 'bah-battery-manager':
            env_var_name = 'BAH_BATT_LOG_LEVEL'
        case 'bah-display-controller':
            env_var_name = 'BAH_DISPLAY_LOG_LEVEL'
        case 'bah-network-sync':
            env_var_name = 'BAH_NETWORK_LOG_LEVEL'
        case 'bah-task-scheduler':
            env_var_name = 'BAH_TASK_LOG_LEVEL'
        case _:
            raise BAHException(f'Unexpected logger name {name}')

    level_name: str = os.getenv(env_var_name, '') or os.getenv('BAH_LOG_LEVEL', '') or 'INFO'
    level = logging.getLevelNamesMapping()[level_name]

    _logger = logging.getLogger(name)
    _logger.setLevel(level)

    handler = logging.StreamHandler()
    handler.setLevel(level)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    handler.setFormatter(formatter)
    _logger.addHandler(handler)
    _logger.propagate = False
    _logger.warning('Starting logger %s with level %s', name, logging.getLevelName(level))
    return _logger
