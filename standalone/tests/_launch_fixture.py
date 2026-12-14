"""Test-only subprocess entry point; no external GitHub dependency in launcher tests."""
import runpy
import os
from pathlib import Path
import sys
from unittest.mock import patch

entry = sys.argv.pop(1)
sys.path.insert(0, str(Path(entry).parent))
sys.argv[0] = entry
with patch('ge_wine_control.fetch_switch', return_value=int(os.environ.get('GE_WINE_FIXTURE_SWITCH', '0'))):
    runpy.run_path(entry, run_name='__main__')
