"""Compatibility import for the packaged D-002L exposure registry."""

import sys

from geosync_research.lines.d002l import d002l_exposure_registry as _implementation

sys.modules[__name__] = _implementation
