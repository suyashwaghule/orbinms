"""
Joitex IVM - OLT Device Manager & Conflict Resolver CLI
========================================================
Lists, inspects, or purges OLT devices by IP address across SQLite and PostgreSQL.

Usage:
    python backend/reset_olt_device.py --list
    python backend/reset_olt_device.py --delete 103.153.167.66
"""

import sys
import os
import argparse

# Add backend directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app, db
from app.models_network import NetworkDevice, OLTCredential, OLTOnu, OLTPonPort, OLTAlarm

def main():
    parser = argparse.ArgumentParser(description="Joitex IVM OLT Device Manager CLI")
    parser.add_argument('--list', action='store_true', help="List all registered network devices and OLTs")
    parser.add_argument('--delete', type=str, help="Delete an OLT by IP address")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        if args.delete:
            target_ip = args.delete.strip()
            dev = NetworkDevice.query.filter(
                (NetworkDevice.ip_address == target_ip) | 
                (db.func.trim(NetworkDevice.ip_address) == target_ip)
            ).first()

            if not dev:
                print(f"[NOT FOUND] No device registered with IP: {target_ip}")
                return

            dev_id = dev.id
            dev_name = dev.name
            print(f"[DELETING] Found device #{dev_id}: '{dev_name}' ({dev.ip_address}). Performing cascading cleanup...")
            
            # Cascade delete
            db.session.delete(dev)
            try:
                db.session.commit()
                print(f"[SUCCESS] Device #{dev_id} '{dev_name}' ({target_ip}) was completely removed.")
            except Exception as e:
                db.session.rollback()
                print(f"[ERROR] Failed to delete device: {e}")
                sys.exit(1)
            return

        # Default: list all devices
        devices = NetworkDevice.query.all()
        print(f"\n========================================================")
        print(f"  Registered Network Devices (Total: {len(devices)})")
        print(f"========================================================")
        if not devices:
            print("  (No devices registered in database)")
        for d in devices:
            print(f"  [ID {d.id}] {d.name}")
            print(f"    - IP Address:   {d.ip_address}")
            print(f"    - Type:         {d.device_type}")
            print(f"    - Vendor/Model: {d.vendor or 'N/A'} / {d.model or 'N/A'}")
            print(f"    - Status:       {d.status}")
            print(f"    - Location:     {d.location or 'N/A'}")
            print("--------------------------------------------------------")

if __name__ == '__main__':
    main()
