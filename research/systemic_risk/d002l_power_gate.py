"""Compatibility import for the packaged D-002L power gate."""

import sys

from geosync_research.lines.d002l import d002l_power_gate as _implementation

sys.modules[__name__] = _implementation
