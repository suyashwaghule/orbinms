"""Domain-modularized blueprints for OrbiNMS /api/network/* API."""

from .ipam import ipam_bp
from .gis import gis_bp
from .ops import ops_bp
from .enterprise import enterprise_bp
from .mib_ops import mib_ops_bp
from .category_devices import category_devices_bp
from .assistant import assistant_bp
from .guided_setup import guided_setup_bp
from .leased_lines import leased_lines_bp
from .services import services_bp

__all__ = [
    "ipam_bp",
    "gis_bp",
    "ops_bp",
    "enterprise_bp",
    "mib_ops_bp",
    "category_devices_bp",
    "assistant_bp",
    "guided_setup_bp",
    "leased_lines_bp",
    "services_bp",
]
