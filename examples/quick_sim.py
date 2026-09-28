#!/usr/bin/env python3
"""
Quick script to run one season with verbose logging to test win probability.
"""

import os
import subprocess
import sys

# Run floosball with fresh start and fast timing
result = subprocess.run(
    [sys.executable, 'floosball.py', '--refactored', '--fresh', '--timing=fast'],
    cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    capture_output=False
)

sys.exit(result.returncode)
