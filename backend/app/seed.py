import os
import bcrypt
from app import db
from app.models import User, Role, NotificationRule

DEFAULT_ADMIN_EMAIL = os.environ.get("ORBINMS_ADMIN_EMAIL", "admin@joitex.com").strip().lower()
DEFAULT_ADMIN_PASSWORD = os.environ.get("ORBINMS_ADMIN_PASSWORD", "admin123")
DEFAULT_SUPERADMIN_EMAIL = os.environ.get("ORBINMS_SUPERADMIN_EMAIL", "superadmin@orbinms.com").strip().lower()
DEFAULT_SUPERADMIN_PASSWORD = os.environ.get("ORBINMS_SUPERADMIN_PASSWORD", "superadmin123")

DEFAULT_USERS = [
    {
        "email": DEFAULT_ADMIN_EMAIL,
        "password": DEFAULT_ADMIN_PASSWORD,
        "name": "System Admin",
        "role": "admin",
        "permissions": ["all"],
        "portals": ["network"]
    },
    {
        "email": DEFAULT_SUPERADMIN_EMAIL,
        "password": DEFAULT_SUPERADMIN_PASSWORD,
        "name": "Orbi Super Admin",
        "role": "super_admin",
        "permissions": ["command_center:*"],
        "portals": ["command_center"]
    }
]

DEFAULT_ROLES = [
    {"name": "Super Admin", "description": "Orbi Command Center platform owner (no company tenant data access)", "color": "#7f03e5", "permissions": ["command_center:*"], "is_system": True},
    {"name": "Admin", "description": "Company Administrator with full permissions inside assigned tenant", "color": "#1976d2", "permissions": ["all"], "is_system": True},
    {"name": "Network Admin", "description": "Network Operations Center Admin for OLT, IPAM, GIS & monitoring", "color": "#16a34a", "permissions": ["network"], "is_system": True},
    {"name": "NOC Operator", "description": "Read-only NOC operator for dashboards, alerts, and GIS maps", "color": "#0d9488", "permissions": ["network:dashboard:read", "network:olt_details:read", "network:alerts:read", "network:downtime:read", "network:gis_map:read"], "is_system": True}
]

DEFAULT_NOTIFICATION_RULES = [
    {
        "event_key": "NET_OLT_DOWN",
        "event_name": "P0 OLT Core Offline Alert",
        "category": "NETWORK",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "NOC Operations Group",
        "target_roles": "admin,network",
        "target_emails": "noc@orbinms.local",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[ORBINMS NOC ALERT - P0 CRITICAL]\n"
            "Device: {device_name}\n"
            "IP Address: {ip_address}\n"
            "Site / POP: {site}\n"
            "Status: OFFLINE / UNREACHABLE\n"
            "Trigger Time: {timestamp_ist}\n"
            "Action Required: Immediate inspection of primary uplink, fiber feed, and site electrical status."
        )
    },
    {
        "event_key": "NET_OLT_RECOVERED",
        "event_name": "P0 OLT Core Restored Alert",
        "category": "NETWORK",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "NOC Operations Group",
        "target_roles": "admin,network",
        "target_emails": "noc@orbinms.local",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[ORBINMS NOC ALERT - RESOLVED]\n"
            "Device: {device_name}\n"
            "IP Address: {ip_address}\n"
            "Site / POP: {site}\n"
            "Status: ONLINE / RESTORED\n"
            "Downtime Duration: {downtime_duration}\n"
            "Restored At: {timestamp_ist}\n"
            "Notice: Reachability and subscriber communications verified."
        )
    },
    {
        "event_key": "NET_SWITCH_DOWN",
        "event_name": "Distribution Switch Offline",
        "category": "NETWORK",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "NOC Operations Group",
        "target_roles": "admin,network",
        "target_emails": "noc@orbinms.local",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[ORBINMS NOC ALERT - P1 WARNING]\n"
            "Device: {device_name}\n"
            "IP Address: {ip_address}\n"
            "Site / POP: {site}\n"
            "Status: OFFLINE\n"
            "Trigger Time: {timestamp_ist}\n"
            "Action: Verify switch management IP reachability and switch rack power."
        )
    },
    {
        "event_key": "NET_SWITCH_RECOVERED",
        "event_name": "Distribution Switch Restored",
        "category": "NETWORK",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "NOC Operations Group",
        "target_roles": "admin,network",
        "target_emails": "noc@orbinms.local",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[ORBINMS NOC ALERT - RESOLVED]\n"
            "Device: {device_name}\n"
            "IP Address: {ip_address}\n"
            "Site / POP: {site}\n"
            "Status: ONLINE / RESTORED\n"
            "Restored At: {timestamp_ist}\n"
            "Notice: Switch management IP communication verified."
        )
    },
    {
        "event_key": "SYS_BACKUP_COMPLETED",
        "event_name": "Nightly Database Backup Status",
        "category": "ADMIN",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "DevOps & Admin Group",
        "target_roles": "admin",
        "target_emails": "admin@orbinms.local",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[ORBINMS SYSTEM - DATABASE BACKUP COMPLETE]\n"
            "Backup File: {backup_filename}\n"
            "Size: {backup_size_mb} MB\n"
            "Completed At: {timestamp_ist}\n"
            "Storage Verification: SUCCESS"
        )
    },
    {
        "event_key": "SYS_DAILY_DIGEST",
        "event_name": "Evening NOC Operations Briefing",
        "category": "ADMIN",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "DevOps & Admin Group",
        "target_roles": "admin,network",
        "target_emails": "admin@orbinms.local",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[ORBINMS NOC - DAILY OPERATIONS BRIEFING]\n"
            "Date: {date_ist}\n"
            "Generated At: {timestamp_ist}\n"
            "--- Network Operations (NOC Ground Truth) ---\n"
            "Chassis Fleet Status: {online_chassis} / {total_chassis} Online ({chassis_online_pct}%)\n"
            "Avg CPU: {avg_cpu} | Avg Temp: {avg_temp}\n"
            "Subscriber ONUs: {online_onus} / {total_onus} Online ({onus_online_pct}%)\n"
            "Subscriber Drops: {los_onus} Fiber Break (LOS) | {dying_gasp_onus} Power Cut (Dying Gasp)\n"
            "Optical Health Alert: {marginal_optics_summary}\n"
            "Offline Network Nodes:\n"
            "{offline_nodes_summary}\n"
            "Platform Status: All core systems monitored and synchronized."
        )
    },
    {
        "event_key": "SYS_MORNING_DIGEST",
        "event_name": "Morning NOC Readiness Briefing",
        "category": "ADMIN",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "DevOps & Admin Group",
        "target_roles": "admin,network",
        "target_emails": "admin@orbinms.local",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[ORBINMS NOC - MORNING READINESS BRIEFING]\n"
            "Date: {date_ist}\n"
            "Generated At: {timestamp_ist}\n"
            "--- Operational Readiness Summary ---\n"
            "NOC Network Health: {online_chassis} / {total_chassis} Devices Online ({chassis_online_pct}%)\n"
            "Subscriber ONUs: {online_onus} / {total_onus} Online ({onus_online_pct}%)\n"
            "Overnight Fiber Outages: {los_onus} Fiber Break (LOS) | {dying_gasp_onus} Power Outages\n"
            "--- Network Attention Nodes ---\n"
            "Offline Network Nodes:\n"
            "{offline_nodes_summary}\n"
            "Optical Signals Warning: {marginal_optics_summary}\n"
            "Platform Status: Ready for NOC monitoring operations."
        )
    }
]

def seed_database():
    """
    Ensures standard RBAC system roles, the authoritative System Administrator account,
    and baseline system notification rules exist.
    Strictly ZERO dummy/mock/sample/seeded operational data is created.
    """
    try:
        # 1. Ensure standard RBAC system roles exist
        for r in DEFAULT_ROLES:
            existing = Role.query.filter_by(name=r["name"]).first()
            if not existing:
                role = Role(
                    name=r["name"],
                    description=r["description"],
                    color=r["color"],
                    permissions=r["permissions"],
                    is_system=r["is_system"]
                )
                db.session.add(role)

        # 2. Ensure default admin account exists (never overwrite existing admin password on restart)
        for u in DEFAULT_USERS:
            existing = User.query.filter_by(email=u["email"]).first()
            if not existing:
                hashed = bcrypt.hashpw(u["password"].encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
                user = User(
                    email=u["email"],
                    password_hash=hashed,
                    name=u["name"],
                    role=u["role"],
                    permissions=u["permissions"],
                    portals=u["portals"]
                )
                db.session.add(user)
            elif not existing.portals:
                existing.portals = u["portals"]

        # 3. Ensure baseline system notification policy rules exist
        seed_default_notification_rules()

        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"[Seed] Notice during base role/admin/notification initialization: {e}")


def seed_default_notification_rules():
    """Ensure baseline system notification policy rules exist and backfill module_page."""
    count = 0
    for rule_data in DEFAULT_NOTIFICATION_RULES:
        existing_rule = NotificationRule.query.filter_by(event_key=rule_data["event_key"]).first()
        if not existing_rule:
            rule = NotificationRule(
                event_key=rule_data["event_key"],
                event_name=rule_data["event_name"],
                category=rule_data["category"],
                module_page=rule_data.get("module_page", ""),
                description=rule_data.get("description", ""),
                dispatch_mode=rule_data["dispatch_mode"],
                enable_whatsapp_direct=rule_data["enable_whatsapp_direct"],
                enable_whatsapp_group=rule_data["enable_whatsapp_group"],
                enable_email=rule_data["enable_email"],
                enable_telegram=rule_data.get("enable_telegram", True),
                enable_in_app=rule_data.get("enable_in_app", True),
                target_group_name=rule_data.get("target_group_name", ""),
                target_roles=rule_data.get("target_roles", ""),
                target_emails=rule_data.get("target_emails", ""),
                target_telegram_chats=rule_data.get("target_telegram_chats", ""),
                target_phone=rule_data.get("target_phone", ""),
                quiet_hours_enabled=rule_data.get("quiet_hours_enabled", True),
                quiet_hours_start=rule_data.get("quiet_hours_start", "22:00"),
                quiet_hours_end=rule_data.get("quiet_hours_end", "07:00"),
                scheduled_digest_time=rule_data.get("scheduled_digest_time"),
                scheduled_frequency=rule_data.get("scheduled_frequency", "INSTANT"),
                template_body=rule_data["template_body"],
                is_active=True
            )
            db.session.add(rule)
            count += 1
        else:
            updated = False
            if not getattr(existing_rule, 'module_page', None) and rule_data.get("module_page"):
                existing_rule.module_page = rule_data["module_page"]
                updated = True
            if not getattr(existing_rule, 'description', None) and rule_data.get("description"):
                existing_rule.description = rule_data["description"]
                updated = True
            if updated:
                count += 1
    if count > 0:
        db.session.commit()
    return count

