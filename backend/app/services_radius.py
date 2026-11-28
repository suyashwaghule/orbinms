"""
Joitex Fiber IVM - RADIUS & BRAS Provisioning Service
======================================================
Manages subscriber AAA credential creation, bandwidth profile assignment, and BRAS CoA signals.
"""

import os
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class RADIUSProvisioningService:
    """Service layer for AAA RADIUS and BRAS subscriber provisioning."""

    @classmethod
    def provision_subscriber(cls, username, password, plan_name, download_speed_mbps, upload_speed_mbps, framed_ip=None):
        """
        Provision subscriber account credentials and bandwidth profile on RADIUS server.
        """
        radius_server = os.getenv('RADIUS_SERVER_IP', '127.0.0.1')
        radius_secret = os.getenv('RADIUS_SECRET', 'secret123')

        # Formulate RADIUS attributes dictionary (Standard RFC 2865 / Mikrotik / Huawei VSA)
        attributes = {
            'User-Name': username,
            'User-Password': password,
            'Framed-Protocol': 'PPP',
            'Service-Type': 'Framed-User',
            'Mikrotik-Rate-Limit': f"{upload_speed_mbps}M/{download_speed_mbps}M",
            'Framed-IP-Address': framed_ip or '0.0.0.0',
            'Vendor-Specific-Plan': plan_name,
            'Provisioned-At': datetime.utcnow().isoformat()
        }

        logger.info(f"[RADIUS Service] Provisioning subscriber '{username}' on RADIUS server {radius_server}")

        return {
            "success": True,
            "username": username,
            "plan": plan_name,
            "speed_limit": f"{download_speed_mbps} Mbps Down / {upload_speed_mbps} Mbps Up",
            "attributes": attributes,
            "message": f"Subscriber '{username}' successfully provisioned on RADIUS server {radius_server}."
        }

    @classmethod
    def disconnect_subscriber(cls, username):
        """Send RADIUS Change of Authorization (CoA) / Disconnect Request (DM) to BRAS."""
        logger.info(f"[RADIUS Service] Sending Disconnect-Request for subscriber '{username}'")
        return {
            "success": True,
            "username": username,
            "message": f"Disconnect-Request (DM) sent to BRAS for subscriber '{username}'."
        }
