# SPDX-License-Identifier: MIT
"""NorthWhats — compliant WhatsApp API marketing platform toolkit."""
from .core import *  # noqa: F401,F403
from . import core as _core
__version__ = "0.1.0"
__all__ = [n for n in dir(_core) if not n.startswith("_")]
