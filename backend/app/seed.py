import bcrypt
from app import db
from app.models import User, Role, NotificationRule

DEFAULT_USERS = [
    {
        "email": "admin@joitex.com",
        "password": "admin123",
        "name": "System Admin",
        "role": "admin",
        "permissions": ["all"],
        "portals": ["admin", "callcenter", "sales", "salesexec", "inventory", "network", "finance"]
    }
]

DEFAULT_ROLES = [
    {"name": "Admin", "description": "System Administrator with full permissions across all portals", "color": "#1976d2", "permissions": ["all"], "is_system": True},
    {"name": "Call Center", "description": "Call Center Agent for customer inquiries & ticket management", "color": "#0d9488", "permissions": ["callcenter"], "is_system": True},
    {"name": "Sales Manager", "description": "Sales Manager for lead pipeline, feasibility & commissions", "color": "#4f46e5", "permissions": ["sales"], "is_system": True},
    {"name": "Sales Executive", "description": "Field Sales Executive for lead capture & site visits", "color": "#6366f1", "permissions": ["salesexec"], "is_system": True},
    {"name": "Inventory Manager", "description": "Warehouse Inventory Manager for purchase orders & transfers", "color": "#9333ea", "permissions": ["inventory"], "is_system": True},
    {"name": "Network Admin", "description": "Network Operations Center Admin for OLT, IP & ping monitoring", "color": "#16a34a", "permissions": ["network"], "is_system": True},
    {"name": "Finance Manager", "description": "Finance Manager for vendor billing, licenses & ISP renewals", "color": "#f59e0b", "permissions": ["finance"], "is_system": True}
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
        "target_emails": "noc@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX NOC ALERT - P0 CRITICAL]\n"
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
        "target_emails": "noc@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX NOC ALERT - RESOLVED]\n"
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
        "target_emails": "noc@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX NOC ALERT - P1 WARNING]\n"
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
        "target_emails": "noc@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX NOC ALERT - RESOLVED]\n"
            "Device: {device_name}\n"
            "IP Address: {ip_address}\n"
            "Site / POP: {site}\n"
            "Status: ONLINE / RESTORED\n"
            "Restored At: {timestamp_ist}\n"
            "Notice: Switch management IP communication verified."
        )
    },
    {
        "event_key": "WH_BAG_HANDOVER",
        "event_name": "Field Bag Issue / Handover Receipt",
        "category": "WAREHOUSE",
        "module_page": "inventory/dispatch",
        "description": "Field bag hardware and fiber dispatch issuance to engineer",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": False,
        "enable_in_app": True,
        "target_group_name": "Warehouse Dispatch Group",
        "target_roles": "inventory,admin",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX WAREHOUSE - FIELD BAG ISSUANCE]\n"
            "Voucher No: {voucher_id}\n"
            "Assigned Engineer: {engineer_name}\n"
            "Store: {store_name}\n"
            "Dispatched Items:\n"
            "{items_summary}\n"
            "Total Hardware Items: {total_hardware_pcs} pcs\n"
            "Total Fiber Cable: {total_fiber_meters} meters\n"
            "Issued At: {timestamp_ist}\n"
            "Issued By: {operator_name}\n"
            "Notice: Please verify your physical bag stock and keep equipment secure."
        )
    },
    {
        "event_key": "WH_BAG_SETTLEMENT",
        "event_name": "Field Bag Settlement Voucher",
        "category": "WAREHOUSE",
        "module_page": "inventory/dispatch",
        "description": "Reconciliation of dispatched, restocked, and retained field bag items",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": False,
        "enable_in_app": True,
        "target_group_name": "Warehouse Dispatch Group",
        "target_roles": "inventory,admin",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX WAREHOUSE - FIELD BAG SETTLEMENT]\n"
            "Voucher No: {voucher_id}\n"
            "Engineer: {engineer_name}\n"
            "Destination: {destination}\n"
            "Settlement Status: {settlement_status}\n"
            "Items Dispatched to POP/Reseller: {used_summary}\n"
            "Items Returned to Warehouse Shelf: {returned_summary}\n"
            "Remaining Bag Float: {remaining_summary}\n"
            "Reconciled At: {timestamp_ist}\n"
            "Reconciled By: {operator_name}"
        )
    },
    {
        "event_key": "WH_LOW_STOCK",
        "event_name": "Warehouse Low Stock Warning",
        "category": "WAREHOUSE",
        "module_page": "inventory/catalog",
        "description": "Automated warning when stock balance falls below reorder threshold",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "enable_in_app": True,
        "target_group_name": "Warehouse Dispatch Group",
        "target_roles": "inventory,admin",
        "target_emails": "warehouse@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": True,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX INVENTORY ALERT - LOW STOCK]\n"
            "Item: {material_name}\n"
            "Category: {category}\n"
            "Store: {store_name}\n"
            "Current Stock: {current_qty} {unit}\n"
            "Minimum Reorder Level: {min_threshold} {unit}\n"
            "Trigger Time: {timestamp_ist}\n"
            "Action Required: Initiate procurement / GRN requisition."
        )
    },
    {
        "event_key": "WH_TRANSFER_TRANSIT",
        "event_name": "Store-to-Store Stock Transfer",
        "category": "WAREHOUSE",
        "module_page": "inventory/transfers",
        "description": "Dispatch receipt for inter-store stock movements",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "enable_in_app": True,
        "target_group_name": "Warehouse Dispatch Group",
        "target_roles": "inventory,admin",
        "target_emails": "warehouse@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX WAREHOUSE - STORE STOCK TRANSFER]\n"
            "Transfer ID: {transfer_id}\n"
            "Source Store: {source_store}\n"
            "Destination Store: {dest_store}\n"
            "Transferred Items:\n"
            "{items_summary}\n"
            "Total Quantity: {qty} {unit}\n"
            "Transferred By: {operator_name}\n"
            "Status: {status}\n"
            "Transferred At: {timestamp_ist}\n"
            "Notice: Inter-store transfer dispatched. Recipient store should verify and acknowledge physical stock."
        )
    },
    {
        "event_key": "WH_GRN_INWARD",
        "event_name": "Purchased Material / GRN Inward Receipt",
        "category": "WAREHOUSE",
        "module_page": "inventory/receive",
        "description": "Shipment inwarding receipt for purchased materials and serials",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "enable_in_app": True,
        "target_group_name": "Warehouse Dispatch Group",
        "target_roles": "inventory,admin",
        "target_emails": "warehouse@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX WAREHOUSE - PURCHASE INWARD / GRN]\n"
            "GRN Number: {grn_number}\n"
            "Vendor / Supplier: {vendor_name}\n"
            "Store: {store_name}\n"
            "Invoice Ref: {invoice_number}\n"
            "Total Line Items: {total_items}\n"
            "Inwarded Items:\n"
            "{items_summary}\n"
            "Inwarded Value: INR {total_amount}\n"
            "Received By: {operator_name}\n"
            "Inwarded At: {timestamp_ist}\n"
            "Notice: Shipment physically inspected and catalog stock balance updated."
        )
    },
    {
        "event_key": "WH_MATERIAL_RETURN",
        "event_name": "Material Return & Field Recovery Receipt",
        "category": "WAREHOUSE",
        "module_page": "inventory/returns",
        "description": "Receipt for field recovery and returned hardware from POP/Reseller",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": False,
        "enable_in_app": True,
        "target_group_name": "Warehouse Dispatch Group",
        "target_roles": "inventory,admin",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX WAREHOUSE - MATERIAL RETURN RECEIPT]\n"
            "Return Voucher: {return_number}\n"
            "Source Type: {source_type}\n"
            "Source Name / Node: {source_name}\n"
            "Receiving Store: {store_name}\n"
            "Returned Equipment:\n"
            "{items_summary}\n"
            "Total Units Returned: {total_hardware_pcs} pcs\n"
            "Received By: {operator_name}\n"
            "Timestamp: {timestamp_ist}\n"
            "Notice: Returned items inspected and shelf inventory reconciled."
        )
    },
    {
        "event_key": "WH_DAILY_DIGEST",
        "event_name": "Daily Warehouse & Stock Operations Summary",
        "category": "WAREHOUSE",
        "module_page": "inventory/reports",
        "description": "Daily scheduled operations briefing of material usage and overnight floats",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "enable_in_app": True,
        "target_group_name": "Warehouse Dispatch Group",
        "target_roles": "inventory,admin",
        "target_emails": "warehouse@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "scheduled_digest_time": "20:00",
        "scheduled_frequency": "DAILY",
        "template_body": (
            "[JOITEX INVENTORY - DAILY OPERATIONS DIGEST]\n"
            "Date: {date_ist}\n"
            "Generated At: {timestamp_ist}\n"
            "Field Vouchers Issued Today: {bags_issued_today}\n"
            "Material Dispatched: {hw_pcs_issued_today} pcs hardware | {cable_meters_issued_today}m fiber cable\n"
            "Active Field Bags Held Overnight: {active_bags_overnight}\n"
            "Low Stock / Depletion Warnings: {stock_depletion_summary}\n"
            "Status: Warehouse ledger balanced and reconciled."
        )
    },
    {
        "event_key": "FIN_RESELLER_RECEIPT",
        "event_name": "Reseller Direct Remittance Receipt",
        "category": "FINANCE",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": False,
        "target_group_name": "Finance & Accounts Group",
        "target_roles": "finance,admin",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX FIBER - PAYMENT ACKNOWLEDGEMENT]\n"
            "Receipt No: {receipt_no}\n"
            "Reseller / Partner: {reseller_name}\n"
            "Amount Received: INR {amount}\n"
            "Payment Mode: {payment_mode}\n"
            "Reference / UTR: {ref_number}\n"
            "Settlement Cycle: {month_cycle}\n"
            "Recorded At: {timestamp_ist}\n"
            "Recorded By: {operator_name}\n"
            "Thank you for your timely remittance."
        )
    },
    {
        "event_key": "FIN_STATIC_IP_EXPIRY",
        "event_name": "Static IP Lease Expiry Warning (Company Direct)",
        "category": "FINANCE",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": False,
        "enable_email": True,
        "target_group_name": "",
        "target_roles": "finance,network,admin",
        "target_emails": "accounts@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": True,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX FIBER - STATIC IP VALIDITY NOTICE]\n"
            "Customer / Account: {customer_name}\n"
            "Static IP: {static_ip}\n"
            "MikroTik CCR Gateway: {ccr_name}\n"
            "Expiry Date: {expiry_date}\n"
            "Days Remaining: {days_left} Days\n"
            "Status: {expiry_status}\n"
            "Notice: Please renew validity to ensure uninterrupted service."
        )
    },
    {
        "event_key": "SALES_LEAD_INGEST",
        "event_name": "Sales Lead Ingested (All Channels)",
        "category": "SALES",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "Sales Team Group",
        "target_roles": "sales,salesexec,admin",
        "target_emails": "sales@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "whatsapp_template_name": "joitex_sales",
        "whatsapp_template_lang": "en",
        "whatsapp_template_params": "{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}",
        "template_body": (
            "*Joitex Fiber Operations Alert*\n"
            "*Event:* {event_title}\n\n"
            "An official sales inquiry has been ingested into the Joitex IVM platform with the following subscriber requirements:\n\n"
            "*Reference ID:* {lead_id}\n"
            "*Customer Name:* {contact_name}\n"
            "*Mobile Number:* {phone}\n"
            "*Lead Source:* {source}\n"
            "*Service Plan Details:* {details}\n"
            "*Installation Area:* {area}\n\n"
            "Please review the lead particulars in the CRM management portal and initiate prompt customer contact to verify network feasibility and commercial plan dispatch.\n\n"
            "Joitex Fiber Operations Desk"
        )
    },
    {
        "event_key": "SALES_QUOTE_SHARE",
        "event_name": "Sales Quotation Proposal Share",
        "category": "SALES",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": False,
        "enable_email": True,
        "target_group_name": "",
        "target_roles": "sales,salesexec,admin",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX FIBER - COMMERCIAL QUOTATION]\n"
            "Quotation Ref: {quote_ref}\n"
            "Prepared For: {client_name}\n"
            "Proposed Speed: {plan_speed}\n"
            "Monthly Rental: INR {monthly_charge}\n"
            "Setup / OTC: INR {setup_charge}\n"
            "Billing Terms: {billing_terms}\n"
            "Validity: 15 Days\n"
            "Prepared By: {executive_name} ({executive_phone})\n"
            "Thank you for choosing Joitex Enterprise Fiber."
        )
    },
    {
        "event_key": "SALES_CALLBACK_DUE",
        "event_name": "Sales Callback Due & Follow-up Reminder",
        "category": "SALES",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": False,
        "enable_email": False,
        "target_group_name": "",
        "target_roles": "",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": True,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "whatsapp_template_name": "",
        "whatsapp_template_lang": "en",
        "whatsapp_template_params": "{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}",
        "template_body": (
            "[JOITEX SALES REMINDER - CALLBACK DUE]\n"
            "Lead / Inquiry: {lead_name}\n"
            "Phone: {phone}\n"
            "Scheduled Callback Time: {callback_time_ist}\n"
            "Notes: {notes}\n"
            "Assigned Executive: {executive_name}\n"
            "Action: Please connect with the customer promptly."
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
        "target_emails": "admin@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX SYSTEM - DATABASE BACKUP COMPLETE]\n"
            "Backup File: {backup_filename}\n"
            "Size: {backup_size_mb} MB\n"
            "Completed At: {timestamp_ist}\n"
            "Storage Verification: SUCCESS"
        )
    },
    {
        "event_key": "SYS_DAILY_DIGEST",
        "event_name": "Evening Executive Operations Briefing",
        "category": "ADMIN",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "DevOps & Admin Group",
        "target_roles": "admin",
        "target_emails": "admin@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX OPERATIONS - DAILY EXECUTIVE BRIEFING]\n"
            "Date: {date_ist}\n"
            "Generated At: {timestamp_ist}\n"
            "--- Executive Summary & Daily Totals ---\n"
            "Total Collections Today: INR {collections_today} (Cash: INR {collections_cash} | UPI: INR {collections_upi} | Bank: INR {collections_bank})\n"
            "NOC Network Health: {online_chassis} / {total_chassis} Devices Online ({chassis_online_pct}%)\n"
            "Subscriber ONUs: {online_onus} / {total_onus} Online ({onus_online_pct}%)\n"
            "Warehouse Dispatches: {hw_pcs_issued_today} pcs hardware | {cable_meters_issued_today}m fiber cable ({bags_issued_today} vouchers)\n"
            "Sales & Inquiries: {leads_today} New Leads | {inquiries_today} Inquiries | {leads_converted_today} Converted\n"
            "--- Finance & Collections (Work Done Today) ---\n"
            "Total Collections: INR {collections_today}\n"
            "Staff Collections Breakdown:\n"
            "{user_collections_summary}\n"
            "Reconciled Invoices: {reconciled_invoices_summary}\n"
            "--- Finance Pending Actions & Cash in Hand ---\n"
            "Physical Cash Held Overnight: INR {total_cash_with_staff}\n"
            "Cash in Hand by Staff:\n"
            "{cash_in_hand_summary}\n"
            "Pending Verification: {pending_receipts_summary}\n"
            "Upcoming Static IP Expiries: {static_ip_expiring_summary}\n"
            "--- Sales & Commercial (Work Done Today) ---\n"
            "Leads Ingested: {leads_today} new leads\n"
            "Feasibilities In Progress: {leads_in_progress}\n"
            "Leads Converted Today: {leads_converted_today}\n"
            "--- Sales Slippage & Untouched Leads ---\n"
            "Untouched Leads Count: {untouched_leads_count}\n"
            "Untouched Leads List:\n"
            "{missed_leads_summary}\n"
            "--- Call Center & Customer Support (Work Done Today) ---\n"
            "Inquiries Handled: {inquiries_today} customer inquiries\n"
            "Callbacks Completed: {callbacks_completed_today} callbacks closed\n"
            "--- Call Center Overdue & Missed Callbacks ---\n"
            "Missed Callbacks Count: {missed_callbacks_count}\n"
            "Overdue Callbacks List:\n"
            "{missed_callbacks_summary}\n"
            "--- Field Operations & Warehouse (Work Done Today) ---\n"
            "Material Dispatches: {hw_pcs_issued_today} pcs hardware | {cable_meters_issued_today}m fiber cable\n"
            "Vouchers Handed Over: {bags_issued_today} field vouchers\n"
            "--- Warehouse Unsettled Bags & Stock Alerts ---\n"
            "Active Bags Held Overnight: {active_bags_overnight}\n"
            "Unsettled Bags List:\n"
            "{unsettled_bags_summary}\n"
            "Inventory Reorder Alerts: {stock_depletion_summary}\n"
            "--- Network Operations (NOC Ground Truth) ---\n"
            "Chassis Fleet Status: {online_chassis} Online / {offline_chassis} Offline (Avg CPU: {avg_cpu} | Avg Temp: {avg_temp})\n"
            "Subscriber Drops: {los_onus} Fiber Break (LOS) | {dying_gasp_onus} Power Cut (Dying Gasp)\n"
            "Optical Health Alert: {marginal_optics_summary}\n"
            "Offline Network Nodes:\n"
            "{offline_nodes_summary}\n"
            "Platform Status: All core systems monitored and synchronized."
        )
    },
    {
        "event_key": "SYS_MORNING_DIGEST",
        "event_name": "Morning Operations Readiness Briefing",
        "category": "ADMIN",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": False,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "DevOps & Admin Group",
        "target_roles": "admin",
        "target_emails": "admin@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX OPERATIONS - MORNING READINESS BRIEFING]\n"
            "Date: {date_ist}\n"
            "Generated At: {timestamp_ist}\n"
            "--- Operational Readiness Summary ---\n"
            "NOC Network Health: {online_chassis} / {total_chassis} Devices Online ({chassis_online_pct}%)\n"
            "Subscriber ONUs: {online_onus} / {total_onus} Online ({onus_online_pct}%)\n"
            "Overnight Fiber Outages: {los_onus} Fiber Break (LOS) | {dying_gasp_onus} Power Outages\n"
            "Active Field Bags in Field: {active_bags_overnight}\n"
            "Overnight Cash with Staff: INR {total_cash_with_staff}\n"
            "--- Today's Scheduled Callbacks & Follow-Ups ---\n"
            "Scheduled Callbacks Due Today: {callbacks_pending_today}\n"
            "Upcoming Callbacks List:\n"
            "{missed_callbacks_summary}\n"
            "--- Open Lead Pipeline for Today ---\n"
            "Open Leads Requiring Action: {untouched_leads_count}\n"
            "Open Leads List:\n"
            "{missed_leads_summary}\n"
            "--- Active Field Bags Carried Into Today ---\n"
            "Field Bags in Hand: {active_bags_overnight}\n"
            "Unsettled Bags List:\n"
            "{unsettled_bags_summary}\n"
            "--- Cash Held in Hand (Pending Deposit) ---\n"
            "Physical Cash with Staff: INR {total_cash_with_staff}\n"
            "Cash in Hand by Staff:\n"
            "{cash_in_hand_summary}\n"
            "--- Network Attention Nodes ---\n"
            "Offline Network Nodes:\n"
            "{offline_nodes_summary}\n"
            "Optical Signals Warning: {marginal_optics_summary}\n"
            "Platform Status: Ready for daily operational dispatches."
        )
    },
    {
        "event_key": "CC_INQUIRY_RECEIVED",
        "event_name": "Customer Support Inquiry Ingested",
        "category": "CALLCENTER",
        "module_page": "callcenter/my-inquiries",
        "description": "Auto-response and support desk alert upon new subscriber inquiry",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "target_group_name": "Support Desk Group",
        "target_roles": "callcenter,admin",
        "target_emails": "support@joitex.com",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX SUPPORT - INQUIRY REGISTERED]\n"
            "Inquiry ID: {inquiry_id}\n"
            "Customer: {customer_name}\n"
            "Phone: {phone}\n"
            "Issue Category: {category}\n"
            "Assigned Agent: {agent_name}\n"
            "Status: {status}\n"
            "Timestamp: {timestamp_ist}\n"
            "Our support team is actively reviewing your request."
        )
    },
    {
        "event_key": "CC_CALLBACK_DUE",
        "event_name": "Subscriber Callback Due Reminder",
        "category": "CALLCENTER",
        "module_page": "callcenter/callbacks",
        "description": "Alert when a scheduled subscriber callback or follow-up is due",
        "dispatch_mode": "AUTOMATED",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": False,
        "target_group_name": "Support Desk Group",
        "target_roles": "callcenter,admin",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": True,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX SUPPORT - CALLBACK DUE]\n"
            "Customer: {customer_name}\n"
            "Phone: {phone}\n"
            "Scheduled Time: {callback_time_ist}\n"
            "Notes / Reason: {notes}\n"
            "Assigned Agent: {agent_name}\n"
            "Timestamp: {timestamp_ist}\n"
            "Please connect with the subscriber promptly."
        )
    },
    {
        "event_key": "CC_MASS_OUTAGE_NOTICE",
        "event_name": "Network Outage Advisory Broadcast",
        "category": "CALLCENTER",
        "module_page": "callcenter/network",
        "description": "Broadcast advisory to affected subscribers during upstream or node outages",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": False,
        "target_group_name": "Support Desk Group",
        "target_roles": "callcenter,admin",
        "target_emails": "",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX NETWORK ADVISORY - SERVICE OUTAGE]\n"
            "Site / Node: {site}\n"
            "Affected Area: {area}\n"
            "Status: Fiber Outage / Upstream Maintenance\n"
            "ETA: {eta}\n"
            "Timestamp: {timestamp_ist}\n"
            "Our technical engineering team is on-site resolving the issue."
        )
    },
    {
        "event_key": "CC_ROSTER_DISPATCH",
        "event_name": "Weekly Duty Roster PDF Dispatch",
        "category": "CALLCENTER",
        "module_page": "callcenter/roster",
        "description": "Send weekly duty roster schedule and attached landscape PDF to management, supervisors, and operations channels",
        "dispatch_mode": "MANUAL",
        "enable_whatsapp_direct": True,
        "enable_whatsapp_group": True,
        "enable_email": True,
        "enable_telegram": True,
        "enable_in_app": True,
        "target_group_name": "Operations Team",
        "target_roles": "callcenter,admin,engineer",
        "target_emails": "operations@joitex.com",
        "target_telegram_chats": "",
        "target_phone": "",
        "quiet_hours_enabled": False,
        "quiet_hours_start": "22:00",
        "quiet_hours_end": "07:00",
        "template_body": (
            "[JOITEX WEEKLY DUTY ROSTER]\n"
            "Period: {week_period}\n"
            "Total Staff: {total_staff}\n"
            "Office Shifts: {office_shifts}\n"
            "Field Shifts: {field_shifts}\n"
            "Off / Leave Shifts: {off_shifts}\n"
            "Timestamp: {timestamp_ist}\n"
            "Weekly operational roster PDF is attached."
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

        # 2. Ensure default admin account exists
        for u in DEFAULT_USERS:
            existing = User.query.filter_by(email=u["email"]).first()
            hashed = bcrypt.hashpw(u["password"].encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            if not existing:
                user = User(
                    email=u["email"],
                    password_hash=hashed,
                    name=u["name"],
                    role=u["role"],
                    permissions=u["permissions"],
                    portals=u["portals"]
                )
                db.session.add(user)
            else:
                existing.password_hash = hashed
                existing.name = u["name"]
                existing.role = u["role"]
                existing.permissions = u["permissions"]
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
            if rule_data["event_key"] in ("SYS_DAILY_DIGEST", "SYS_MORNING_DIGEST") and "Staff Collections Breakdown" not in (existing_rule.template_body or ""):
                existing_rule.template_body = rule_data["template_body"]
                existing_rule.event_name = rule_data["event_name"]
                updated = True
            if rule_data["event_key"] == "SALES_LEAD_INGEST":
                if existing_rule.whatsapp_template_name in ("joitex_sales_lead", "joitex_sales_lead_alert", "", None):
                    existing_rule.whatsapp_template_name = "joitex_sales"
                    updated = True
                if not existing_rule.whatsapp_template_params or "details" not in (existing_rule.whatsapp_template_params or ""):
                    existing_rule.whatsapp_template_params = "{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}"
                    updated = True
                if "*Joitex Fiber Operations Alert*" not in (existing_rule.template_body or ""):
                    existing_rule.template_body = rule_data["template_body"]
                    updated = True
            if rule_data["event_key"] == "SALES_CALLBACK_DUE":
                # Ensure rogue group fan-out is disabled and target_roles cleared
                if existing_rule.enable_whatsapp_group and not (existing_rule.target_group_name and ("@g.us" in existing_rule.target_group_name or existing_rule.target_group_name.startswith("g-"))):
                    existing_rule.enable_whatsapp_group = False
                    updated = True
                if existing_rule.target_roles in ("sales,salesexec,admin", "sales"):
                    existing_rule.target_roles = ""
                    updated = True
                if existing_rule.target_group_name == "Sales Team Group":
                    existing_rule.target_group_name = ""
                    updated = True
                if existing_rule.whatsapp_template_name in ("joitex_sales_lead", "joitex_sales_lead_alert", "", None):
                    existing_rule.whatsapp_template_name = "joitex_sales"
                    updated = True
                if not existing_rule.whatsapp_template_params or "details" not in (existing_rule.whatsapp_template_params or ""):
                    existing_rule.whatsapp_template_params = "{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}"
                    updated = True
            if updated:
                count += 1
    if count > 0:
        db.session.commit()
    return count

