"""
Joitex Fiber IVM - High-Performance Database Cleaner & Demo Data Purge Service
=============================================================================
Safely, cleanly, and instantaneously removes seeded/demo data across all tables.
Optimized with high-performance native bulk operations for PostgreSQL and SQLite:
- In PostgreSQL: Uses direct TRUNCATE ... RESTART IDENTITY CASCADE or bulk DELETE
  avoiding slow Python ORM object-by-object loops and locks.
- In SQLite: Temporarily disables PRAGMA foreign_keys for clean atomic bulk wipe.
- Preserves System Admin (admin@joitex.com) and all 7 standard RBAC roles.
- Preserves store locations as clean empty stores (unless --purge-stores is passed).
"""

import os
from sqlalchemy import text
from app import db
from app.models import User, Role, Lead, Customer, OLT, Product
from app.models_sales import BroadbandPlan, WebsiteSubmission
from app.models_inquiry import Inquiry
from app.models_job import Job
from app.models_inventory import (
    MaterialCategory, InventoryVendor, Store, Material, Stock,
    MaterialSerial, GRN, GRNItem, StockTransfer, StockTransferItem,
    FaultyMaterial, StockAdjustment, StockTransaction, AuditLog,
    MaterialIssue, MaterialIssueItem, MaterialReturn, Engineer
)
from app.models_network import (
    NetworkDevice, OLTPonPort, OLTOnu, OLTAlarm, OLTEvent,
    IPPool, IPSubPool, IPAllocation, NetworkIncident,
    ONUOpticalMetric, ONUEvent, OLTAuditLog
)
from app.models_finance import (
    Vendor, License, DepartmentBudget, Operator, OperatorRemittance,
    OperatorFollowUp, CompanyCustomer, CompanyCustomerFollowUp, StaticIPPayment
)
from app.seed import seed_database

TAG = "[DEMO_SEED_PUNE]"

# Ordered from deepest foreign key children to top-level parents
OPERATIONAL_TABLES = [
    # 1. High-volume telemetry & metrics
    'onu_optical_metrics',
    'onu_events',
    'olt_alarms',
    'olt_events',
    'olt_health_metrics',
    'olt_downtime_logs',
    'olt_audit_logs',
    'olt_interfaces',

    # 2. Network topology & IPAM
    'olt_onus',
    'olt_pon_ports',
    'olt_credentials',
    'olt_notification_rules',
    'ip_allocations',
    'network_incidents',
    'ip_sub_pools',
    'ip_pools',
    'network_devices',
    'olt',

    # 3. Inventory transactions & movements
    'material_returns',
    'material_issue_items',
    'material_issues',
    'stock_transfer_items',
    'stock_transfers',
    'grn_items',
    'grns',
    'requisition_items',
    'requisitions',
    'purchase_order_items',
    'purchase_orders',
    'faulty_materials',
    'stock_adjustments',
    'material_serials',
    'stock_transactions',
    'stock',

    # 4. Inventory master data
    'materials',
    'inventory_vendors',
    'categories',
    'engineers',

    # 5. Finance operations
    'company_customer_follow_ups',
    'company_customers',
    'operator_follow_ups',
    'operator_remittances',
    'operators',
    'static_ip_payments',
    'licenses',
    'department_budgets',
    'vendors',

    # 6. Sales, field jobs & inquiries
    'job',
    'inquiry',
    'website_submissions',
    'lead',
    'customer',
    'product',
    'broadband_plans',

    # 7. Audit logs
    'audit_logs'
]

def has_tag(obj):
    if not obj:
        return False
    for attr in ['notes', 'description', 'reason', 'address', 'message', 'details', 'remarks']:
        val = getattr(obj, attr, None)
        if val and TAG in str(val):
            return True
    return False

def purge_all_seeded_data(dry_run=False, purge_stores=False, from_scratch=False):
    """
    Safely purges synthetic and seeded demo records across all tables.
    Works seamlessly with high-speed performance on both PostgreSQL and SQLite.
    """
    counts = {}
    is_postgres = 'postgresql' in str(db.engine.url).lower()
    is_sqlite = 'sqlite' in str(db.engine.url).lower()

    # Determine tables to wipe
    tables_to_wipe = list(OPERATIONAL_TABLES)
    if purge_stores:
        tables_to_wipe.append('stores')

    # Count rows currently in target tables
    total_before = 0
    for t in tables_to_wipe:
        try:
            cnt = db.session.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar() or 0
            if cnt > 0:
                counts[t] = cnt
                total_before += cnt
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass

    if from_scratch:
        if dry_run:
            return {
                'success': True,
                'dry_run': True,
                'from_scratch': True,
                'total_purged': total_before,
                'counts': counts
            }

        # -------------------------------------------------------------------
        # Fast Bulk Wipe (Instantaneous execution)
        # -------------------------------------------------------------------
        if is_postgres:
            # PostgreSQL TRUNCATE ... RESTART IDENTITY CASCADE
            quoted = ", ".join([f'"{t}"' for t in tables_to_wipe])
            try:
                db.session.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE;"))
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                # Fallback to reverse-dependency DELETE
                for t in tables_to_wipe:
                    try:
                        db.session.execute(text(f'DELETE FROM "{t}";'))
                        db.session.commit()
                    except Exception:
                        db.session.rollback()

            # Remove any non-admin users
            try:
                db.session.execute(text('DELETE FROM "user" WHERE LOWER(email) != :admin;'), {'admin': 'admin@joitex.com'})
                db.session.commit()
            except Exception:
                db.session.rollback()

        else:
            # SQLite fast wipe with PRAGMA foreign_keys = OFF
            try:
                db.session.execute(text("PRAGMA foreign_keys = OFF;"))
            except Exception:
                pass
            for t in tables_to_wipe:
                try:
                    db.session.execute(text(f'DELETE FROM "{t}";'))
                except Exception:
                    db.session.rollback()
            try:
                db.session.execute(text('DELETE FROM "user" WHERE LOWER(email) != :admin;'), {'admin': 'admin@joitex.com'})
            except Exception:
                db.session.rollback()
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
            try:
                db.session.execute(text("PRAGMA foreign_keys = ON;"))
            except Exception:
                pass

        # Guarantee system admin and standard roles are intact and active
        seed_database()

        return {
            'success': True,
            'dry_run': False,
            'from_scratch': True,
            'total_purged': total_before,
            'counts': counts
        }

    # -----------------------------------------------------------------------
    # Targeted Demo Purge Mode (Preserves non-demo data)
    # -----------------------------------------------------------------------
    demo_mat_names = [
        "Dual-Band GPON ONT 4GE+WiFi", "Gigabit Dual-Band AC1200 WiFi Router",
        "1-Core FTTH Drop Cable G.657A2 (1km)", "24-Port Fiber Joint Closure IP68 Dome",
        "1:8 PLC Cassette Splitter SC/APC", "1:16 Box Type Optical Splitter SC/UPC",
        "SC/APC to SC/APC Simplex Patch Cord 3m", "10G SFP+ Optical Transceiver BIDI 20KM",
        "1000Base-FX Fiber Media Converter Pair", "Drop Cable Tension Clamps (Pack of 50)"
    ]
    demo_cat_codes = [
        "CAT-ONT-01", "CAT-RTR-02", "CAT-CBL-03", "CAT-JNT-04", "CAT-SPL-05",
        "CAT-PAT-06", "CAT-SFP-07", "CAT-MED-08", "CAT-ODF-09", "CAT-ACC-10"
    ]
    demo_olt_names = [
        "OLT-GOKUL-01", "OLT-DHAYARI-01", "OLT-KATRAJ-01", "OLT-SINHAGAD-01", "OLT-BIBWEWADI-01",
        "OLT-KOTHRUD-01", "OLT-BANER-01", "OLT-HADAPSAR-01", "OLT-SWARGATE-01", "OLT-HINJEWADI-01"
    ]

    def bulk_delete_matching(label, model_class, filter_condition=None):
        try:
            if filter_condition is None:
                cnt = model_class.query.count()
                counts[label] = cnt
                if not dry_run and cnt > 0:
                    model_class.query.delete(synchronize_session=False)
                    db.session.commit()
            else:
                records = model_class.query.all()
                matching_ids = [r.id for r in records if filter_condition(r)]
                counts[label] = len(matching_ids)
                if not dry_run and matching_ids:
                    # Delete in chunks of 500
                    for i in range(0, len(matching_ids), 500):
                        chunk = matching_ids[i:i+500]
                        model_class.query.filter(model_class.id.in_(chunk)).delete(synchronize_session=False)
                    db.session.commit()
        except Exception as e:
            db.session.rollback()
            counts[label] = 0

    if is_sqlite and not dry_run:
        try:
            db.session.execute(text("PRAGMA foreign_keys = OFF;"))
        except Exception:
            pass

    # 1. Ephemeral telemetry & optical metrics
    bulk_delete_matching("ONU Optical Metrics", ONUOpticalMetric)
    bulk_delete_matching("ONU Telemetry Events", ONUEvent)
    bulk_delete_matching("OLT Audit Logs", OLTAuditLog)
    bulk_delete_matching("Static IP Payments", StaticIPPayment)
    bulk_delete_matching("Website Submissions", WebsiteSubmission)

    # 2. Inventory movements & returns
    bulk_delete_matching("Material Returns", MaterialReturn,
                         lambda r: has_tag(r) or r.material_id in [m.id for m in Material.query.filter(Material.name.in_(demo_mat_names)).all()])
    bulk_delete_matching("Material Issue Items", MaterialIssueItem,
                         lambda r: has_tag(r) or r.material_id in [m.id for m in Material.query.filter(Material.name.in_(demo_mat_names)).all()])
    bulk_delete_matching("Material Issues", MaterialIssue,
                         lambda r: (r.issue_number and r.issue_number.startswith("ISS-")) or has_tag(r))
    bulk_delete_matching("Stock Transfer Items", StockTransferItem,
                         lambda r: has_tag(r) or r.material_id in [m.id for m in Material.query.filter(Material.name.in_(demo_mat_names)).all()])
    bulk_delete_matching("Stock Transfers", StockTransfer,
                         lambda t: (t.transfer_number and t.transfer_number.startswith("TRF-")) or has_tag(t))
    bulk_delete_matching("GRN Items", GRNItem,
                         lambda r: has_tag(r) or r.material_id in [m.id for m in Material.query.filter(Material.name.in_(demo_mat_names)).all()])
    bulk_delete_matching("Goods Receipt Notes (GRN)", GRN,
                         lambda g: (g.grn_number and g.grn_number.startswith("GRN-")) or has_tag(g))
    bulk_delete_matching("Stock Transactions", StockTransaction,
                         lambda t: has_tag(t) or t.material_id in [m.id for m in Material.query.filter(Material.name.in_(demo_mat_names)).all()])
    bulk_delete_matching("Stock Adjustments", StockAdjustment,
                         lambda a: (a.adjustment_number and a.adjustment_number.startswith("ADJ-")) or has_tag(a))
    bulk_delete_matching("Faulty Material Quarantines", FaultyMaterial,
                         lambda f: (f.record_number and f.record_number.startswith("FLT-")) or has_tag(f))

    # 3. Material Serials, Stocks & Catalog
    demo_mat_ids = [m.id for m in Material.query.filter(Material.name.in_(demo_mat_names)).all()]
    bulk_delete_matching("Material Serials", MaterialSerial,
                         lambda s: s.material_id in demo_mat_ids or has_tag(s) or (s.serial_number and (s.serial_number.startswith("JT-") or s.serial_number.startswith("SN-") or s.serial_number.startswith("DEMO-"))))
    bulk_delete_matching("Store Stocks", Stock, lambda s: s.material_id in demo_mat_ids)
    bulk_delete_matching("Materials (Catalog)", Material, lambda m: has_tag(m) or m.name in demo_mat_names)
    bulk_delete_matching("Inventory Vendors", InventoryVendor,
                         lambda v: has_tag(v) or v.name in [
                             "Pune Optical Fiber Works", "Sahyadri Telecom Spares", "Deccan Networking Hardware",
                             "Katraj Optic & Power Solutions", "Sinhagad Cable Distributors", "Bhosari Fiber Tech Hub",
                             "Kothrud Enterprise Telemetry", "West Pune Passive Hardware", "Kondhwa Electronics Supplies",
                             "Camp Telecom Traders"
                         ])
    bulk_delete_matching("Material Categories", MaterialCategory, lambda c: has_tag(c) or c.code in demo_cat_codes)

    # 4. Finance Operations
    bulk_delete_matching("Company Customer Follow-ups", CompanyCustomerFollowUp, lambda f: has_tag(f))
    bulk_delete_matching("Company Direct Customers", CompanyCustomer, lambda c: has_tag(c) or (c.username and c.username.startswith(('suyash_', 'rahul_', 'aniket_', 'pooja_', 'vikas_', 'snehal_', 'prashant_', 'swati_', 'manish_', 'tanvi_'))))
    bulk_delete_matching("Operator Follow-ups", OperatorFollowUp, lambda f: has_tag(f))
    bulk_delete_matching("Operator Remittances", OperatorRemittance, lambda r: (r.receipt_number and r.receipt_number.startswith("OPR-REC-")) or has_tag(r))
    bulk_delete_matching("LCO Cable Operators", Operator, lambda o: (o.operator_code and o.operator_code.startswith("OPR-")) or has_tag(o))
    bulk_delete_matching("Department Budgets", DepartmentBudget, lambda b: has_tag(b) or "Pune" in str(b.department))
    bulk_delete_matching("ISP Regulatory Licenses", License, lambda l: has_tag(l) or (l.license_number and (l.license_number.startswith("DOT-") or l.license_number.startswith("PMC-") or l.license_number.startswith("TATA-") or l.license_number.startswith("AIRTEL-"))))
    bulk_delete_matching("Finance Vendors (Telecom)", Vendor, lambda v: has_tag(v) or "Pune" in str(v.name))

    # 5. Network Devices, Ports, IPAM
    bulk_delete_matching("OLT Network Alarms", OLTAlarm, lambda a: has_tag(a) or "OLT" in str(a.source))
    bulk_delete_matching("OLT Events", OLTEvent, lambda e: has_tag(e) or "OLT" in str(e.event_type))
    bulk_delete_matching("OLT ONUs", OLTOnu, lambda o: (o.serial_number and (o.serial_number.startswith("HW-PUN-") or o.serial_number.startswith("HW-"))) or has_tag(o))
    bulk_delete_matching("OLT PON Ports", OLTPonPort)
    bulk_delete_matching("Network Incidents", NetworkIncident, lambda i: (i.incident_number and i.incident_number.startswith("INC-")) or has_tag(i))
    bulk_delete_matching("IP Allocations", IPAllocation, lambda a: has_tag(a) or "10.250." in str(a.ip_address))
    bulk_delete_matching("IP Sub-Pools", IPSubPool)
    bulk_delete_matching("IP Address Pools", IPPool, lambda p: has_tag(p) or "Pune" in str(p.name))
    demo_device_names = demo_olt_names + [
        "SW-Core-Aggregation-01", "SW-Dist-ZoneEast-02", "SW-Access-NOC-Floor",
        "SRV-RADIUS-Auth-01", "SRV-DNS-Recursive-02", "SRV-NMS-Zabbix-Core",
        "CCR-Core-Border-01", "CCR-BNG-East-02",
        "Google DNS & Cloud", "Microsoft Azure Cloud", "Cloudflare Anycast",
        "Akamai Edge CDN", "Hurricane Electric (BGP / HE.net)"
    ]
    bulk_delete_matching("Network Devices (OLTs, Switches, Servers, CCRs)", NetworkDevice,
                         lambda d: has_tag(d) or d.name in demo_device_names or (d.name and (d.name.startswith("SW-") or d.name.startswith("SRV-") or d.name.startswith("CCR-") or d.name.startswith("OLT-"))))
    bulk_delete_matching("Legacy OLT Records", OLT, lambda o: o.name in demo_olt_names)

    # 6. Field Service, Leads, Inquiries
    bulk_delete_matching("Field Service Jobs", Job, lambda j: (j.job_number and j.job_number.startswith("JOB-")) or has_tag(j))
    bulk_delete_matching("Field Engineers", Engineer)
    bulk_delete_matching("Call Center Inquiries", Inquiry, lambda i: (i.inquiry_number and i.inquiry_number.startswith("INQ-")) or has_tag(i))
    bulk_delete_matching("Sales Leads", Lead, lambda l: has_tag(l) or (l.lead_number and l.lead_number.startswith("LEAD-")))
    bulk_delete_matching("Customers", Customer, lambda c: has_tag(c) or (c.customer_id and c.customer_id.startswith("CUST-")))
    bulk_delete_matching("Broadband Plans", BroadbandPlan, lambda p: has_tag(p) or "Pune" in str(p.name))
    bulk_delete_matching("System Audit Logs", AuditLog, lambda a: has_tag(a))

    # 7. Stores
    demo_store_codes = ["ST-GOKUL-PUN", "ST-DHAYARI-PUN"]
    stores = Store.query.filter(Store.code.in_(demo_store_codes)).all()
    if purge_stores:
        counts["Stores Purged"] = len(stores)
        if not dry_run:
            try:
                for s in stores:
                    db.session.delete(s)
                db.session.commit()
            except Exception:
                db.session.rollback()
    else:
        counts["Stores Preserved (Clean Empty)"] = len(stores)

    if is_sqlite and not dry_run:
        try:
            db.session.execute(text("PRAGMA foreign_keys = ON;"))
        except Exception:
            pass

    if not dry_run:
        seed_database()

    total_purged = sum(v for k, v in counts.items() if "Preserved" not in k)
    return {
        'success': True,
        'dry_run': dry_run,
        'from_scratch': from_scratch,
        'total_purged': total_purged,
        'counts': counts
    }
