"""Where the app keeps its files: next to the .exe, or next to the source files."""

import os
import sys

if getattr(sys, "frozen", False):   # running as the packaged .exe
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
