"""Portable file logging, isolated from GUI and CUI."""
import logging
import os
import tempfile
from pathlib import Path

log_directory = Path(os.environ.get('BVE_LOG_DIR') or (r'C:\temp' if os.name == 'nt' else tempfile.gettempdir()))
logger = logging.getLogger('my_app')
logger.setLevel(logging.DEBUG)
if not logger.handlers:
    try:
        log_directory.mkdir(parents=True, exist_ok=True)
        # Separate process logs avoid truncating another running GUI/CUI log.
        file_handler = logging.FileHandler(log_directory / f'OpenBveforPythonLog-{os.getpid()}.csv', mode='w', encoding='utf-8')
    except OSError:
        file_handler = logging.StreamHandler()
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter('%(asctime)s,%(levelname)s,%(message)s', datefmt='%H:%M:%S'))
    logger.addHandler(file_handler)
