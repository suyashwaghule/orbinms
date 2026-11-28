import logging
import json
import uuid
from datetime import datetime, date
from app.utils_time import now_ist, today_ist, format_iso_ist, generate_ist_timestamp
from app import db
from app.models_inventory import (
    Material, Stock, MaterialSerial, GRN, GRNItem, PurchaseOrder, PurchaseOrderItem,
    StockTransfer, StockTransferItem, FaultyMaterial, MaterialReturn, StockAdjustment, StockTransaction, AuditLog,
    Store, InventoryVendor, Engineer, MaterialIssue, MaterialIssueItem,
    BarcodeBatch, BarcodeTag
)
from app.models import User, Customer

logger = logging.getLogger(__name__)

def log_audit(user_id, user_name, action, module, record_id, old_val=None, new_val=None, ip=None):
    """Utility to record an audit log entry."""
    audit = AuditLog(
        user_id=user_id,
        user_name=user_name,
        action=action,
        module=module,
        record_id=str(record_id),
        old_value=json.dumps(old_val) if isinstance(old_val, (dict, list)) else (str(old_val) if old_val else None),
        new_value=json.dumps(new_val) if isinstance(new_val, (dict, list)) else (str(new_val) if new_val else None),
        ip_address=ip
    )
    db.session.add(audit)

def get_or_create_stock(material_id, store_id):
    """Retrieve existing stock record or create a zero-quantity stock record for a store."""
    stk = Stock.query.filter_by(material_id=material_id, store_id=store_id).first()
    if not stk:
        stk = Stock(material_id=material_id, store_id=store_id, quantity=0)
        db.session.add(stk)
        db.session.flush()
    return stk

def generate_unique_serials_for_material(material, qty):
    """Auto-generate globally unique sequential serial numbers for a serialized material based on item name."""
    import re
    name = (material.name or '').upper()
    if 'ONT' in name:
        prefix = 'JT-ONT-PUN'
    elif 'ROUTER' in name or 'RTR' in name:
        prefix = 'JT-RTR-PUN'
    elif 'SFP' in name or 'TRANSCEIVER' in name:
        prefix = 'JT-SFP-PUN'
    elif 'CONVERTER' in name or 'MED' in name:
        prefix = 'JT-MED-PUN'
    elif 'SWITCH' in name or 'SW' in name:
        prefix = 'JT-SW-PUN'
    else:
        clean_name = re.sub(r'[^A-Z0-9]', '', name)[:4]
        prefix = f"JT-{clean_name or 'HW'}-PUN"

    existing_serials = set(
        s[0] for s in db.session.query(MaterialSerial.serial_number).filter(
            MaterialSerial.serial_number.like(f"{prefix}-%")
        ).all()
    )
    try:
        for tag_row in db.session.query(BarcodeTag.tag_number).filter(
            BarcodeTag.tag_number.like(f"{prefix}-%")
        ).all():
            existing_serials.add(tag_row[0])
    except Exception:
        pass

    import re
    max_num = 0
    for sn in existing_serials:
        m = re.search(r'-(\d+)$', sn)
        if m:
            max_num = max(max_num, int(m.group(1)))

    seq = max_num + 1
    pad = 3 if (seq + qty) < 1000 else 4
    generated = []
    while len(generated) < qty:
        sn = f"{prefix}-{seq:0{pad}d}"
        if sn not in existing_serials:
            generated.append(sn)
            existing_serials.add(sn)
        seq += 1
    return generated

_grn_schema_ensured = False

def ensure_grn_schema():
    """Ensure grns and grn_items tables have all required columns across PostgreSQL and SQLite once per worker process."""
    global _grn_schema_ensured
    if _grn_schema_ensured:
        return
    try:
        from sqlalchemy import text, inspect
        inspector = inspect(db.engine)
        table_names = set(inspector.get_table_names())
        is_postgres = 'postgres' in str(db.engine.url).lower()

        with db.engine.connect() as conn:
            # 1. grns table columns
            if 'grns' in table_names:
                existing_cols_grns = {c['name'] for c in inspector.get_columns('grns')}
                missing_grns = [
                    ('receiving_company', "VARCHAR(50) DEFAULT 'Joitex'"),
                    ('subtotal', "FLOAT DEFAULT 0.0"),
                    ('has_gst', "BOOLEAN DEFAULT FALSE" if is_postgres else "BOOLEAN DEFAULT 0"),
                    ('gst_rate', "FLOAT DEFAULT 0.0"),
                    ('gst_amount', "FLOAT DEFAULT 0.0"),
                    ('total_amount', "FLOAT DEFAULT 0.0"),
                    ('physical_invoice_total', "FLOAT DEFAULT 0.0"),
                    ('is_verified', "BOOLEAN DEFAULT FALSE" if is_postgres else "BOOLEAN DEFAULT 0"),
                    ('notes', "TEXT")
                ]
                tbl_ref = '"grns"' if is_postgres else 'grns'
                for col_name, col_def in missing_grns:
                    if col_name not in existing_cols_grns:
                        try:
                            if is_postgres:
                                conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN IF NOT EXISTS {col_name} {col_def};"))
                            else:
                                conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN {col_name} {col_def};"))
                            conn.commit()
                        except Exception:
                            try: conn.rollback()
                            except Exception: pass

            # 2. grn_items table columns
            if 'grn_items' in table_names:
                existing_cols_items = {c['name'] for c in inspector.get_columns('grn_items')}
                missing_items = [
                    ('unit_price', "FLOAT DEFAULT 0.0"),
                    ('total_price', "FLOAT DEFAULT 0.0"),
                    ('gst_rate', "FLOAT DEFAULT 0.0"),
                    ('warranty_months', "INTEGER DEFAULT 0"),
                    ('warranty_start_date', "DATE"),
                    ('warranty_expiry_date', "DATE"),
                    ('vendor_warranty_terms', "VARCHAR(255)"),
                    ('warranty_notes', "VARCHAR(255)"),
                    ('condition', "VARCHAR(20) DEFAULT 'GOOD'"),
                    ('serials_json', "TEXT")
                ]
                tbl_items_ref = '"grn_items"' if is_postgres else 'grn_items'
                for col_name, col_def in missing_items:
                    if col_name not in existing_cols_items:
                        try:
                            if is_postgres:
                                conn.execute(text(f"ALTER TABLE {tbl_items_ref} ADD COLUMN IF NOT EXISTS {col_name} {col_def};"))
                            else:
                                conn.execute(text(f"ALTER TABLE {tbl_items_ref} ADD COLUMN {col_name} {col_def};"))
                            conn.commit()
                        except Exception:
                            try: conn.rollback()
                            except Exception: pass

            # 3. stock_transactions serial_number column widening for multi-serial receipts
            if 'stock_transactions' in table_names and is_postgres:
                tbl_tx_ref = '"stock_transactions"'
                try:
                    conn.execute(text(f'ALTER TABLE {tbl_tx_ref} ALTER COLUMN "serial_number" TYPE TEXT;'))
                    conn.commit()
                except Exception:
                    try: conn.rollback()
                    except Exception: pass
                try:
                    conn.execute(text(f'ALTER TABLE {tbl_tx_ref} ALTER COLUMN "notes" TYPE TEXT;'))
                    conn.commit()
                except Exception:
                    try: conn.rollback()
                    except Exception: pass

            # 4. Auto-heal any legacy GRN records from grn_items
            if 'grns' in table_names and 'grn_items' in table_names:
                tbl_ref = '"grns"' if is_postgres else 'grns'
                tbl_items = '"grn_items"' if is_postgres else 'grn_items'
                try:
                    # Sync gst_amount from items where grns.gst_amount is 0 or null
                    conn.execute(text(f"""
                        UPDATE {tbl_ref}
                        SET gst_amount = (
                            SELECT ROUND(SUM(COALESCE(gi.total_price, gi.quantity * gi.unit_price) * (COALESCE(gi.gst_rate, 0.0) / 100.0)), 2)
                            FROM {tbl_items} gi
                            WHERE gi.grn_id = {tbl_ref}.id
                        )
                        WHERE (gst_amount IS NULL OR gst_amount = 0.0)
                          AND EXISTS (
                            SELECT 1 FROM {tbl_items} gi WHERE gi.grn_id = {tbl_ref}.id AND gi.gst_rate > 0
                          );
                    """))
                    conn.execute(text(f"""
                        UPDATE {tbl_ref}
                        SET subtotal = (
                            SELECT ROUND(SUM(COALESCE(gi.total_price, gi.quantity * gi.unit_price)), 2)
                            FROM {tbl_items} gi
                            WHERE gi.grn_id = {tbl_ref}.id
                        )
                        WHERE (subtotal IS NULL OR subtotal = 0.0)
                          AND EXISTS (
                            SELECT 1 FROM {tbl_items} gi WHERE gi.grn_id = {tbl_ref}.id
                          );
                    """))
                    conn.execute(text(f"""
                        UPDATE {tbl_ref}
                        SET has_gst = 1,
                            gst_rate = 18.0
                        WHERE gst_amount > 0 AND (has_gst IS NULL OR has_gst = 0 OR gst_rate IS NULL OR gst_rate = 0.0);
                    """))
                    conn.execute(text(f"""
                        UPDATE {tbl_ref}
                        SET total_amount = ROUND(subtotal + gst_amount, 2)
                        WHERE (total_amount <= subtotal OR total_amount IS NULL OR total_amount = 0.0)
                          AND (gst_amount > 0 OR subtotal > 0);
                    """))
                    conn.execute(text(f"""
                        UPDATE {tbl_ref}
                        SET physical_invoice_total = total_amount
                        WHERE (physical_invoice_total <= subtotal OR physical_invoice_total IS NULL OR physical_invoice_total = 0.0)
                          AND total_amount > 0;
                    """))
                    conn.commit()
                except Exception:
                    try: conn.rollback()
                    except Exception: pass
        _grn_schema_ensured = True
    except Exception:
        pass

def process_grn_receipt(grn_data, user_id=None, user_name="System"):
    """
    Process Goods Receipt Note inside an atomic database transaction.
    For consumables: Increase store quantity.
    For serialized items: Verify serial_count == quantity, create unique serial records with IN_STOCK status.
    Write StockLedger transactions and Audit log.
    """
    try:
        ensure_grn_schema()
        if not grn_data or not isinstance(grn_data, dict):
            raise ValueError("GRN payload is missing or invalid.")

        raw_store_id = grn_data.get('store_id')
        if raw_store_id is None or str(raw_store_id).strip() in ('', 'null', 'None', 'NaN'):
            raise ValueError("Receiving Store is required.")
        try:
            store_id = int(raw_store_id)
        except (ValueError, TypeError):
            raise ValueError("Receiving Store ID must be a valid integer.")

        raw_vendor_id = grn_data.get('vendor_id')
        if raw_vendor_id is None or str(raw_vendor_id).strip() in ('', 'null', 'None', 'NaN'):
            raise ValueError("Vendor is required.")
        try:
            vendor_id = int(raw_vendor_id)
        except (ValueError, TypeError):
            raise ValueError("Vendor ID must be a valid integer.")

        raw_po_id = grn_data.get('po_id')
        po_id = None
        if raw_po_id is not None and str(raw_po_id).strip() not in ('', 'null', 'None', 'NaN'):
            try:
                po_id = int(raw_po_id)
            except (ValueError, TypeError):
                po_id = None
        
        # Verify Store & Vendor exist
        store = Store.query.get(store_id)
        if not store:
            raise ValueError(f"Store with ID {store_id} does not exist.")
        vendor = InventoryVendor.query.get(vendor_id)
        if not vendor:
            raise ValueError(f"Vendor with ID {vendor_id} does not exist.")

        receiving_company = (grn_data.get('receiving_company') or 'Joitex').strip()
        if receiving_company not in ['Joitex', 'Spacelink']:
            receiving_company = 'Joitex'

        grn_number = grn_data.get('grn_number') or generate_ist_timestamp("GRN")
        inv_date = None
        if grn_data.get('invoice_date'):
            try:
                inv_date = datetime.strptime(str(grn_data['invoice_date'])[:10], '%Y-%m-%d').date()
            except Exception:
                inv_date = today_ist()

        physical_invoice_total = float(grn_data.get('physical_invoice_total', 0.0) or 0.0)
        is_verified = bool(grn_data.get('is_verified', False))
        update_catalog_price = bool(grn_data.get('update_catalog_price', True))

        # Resolve user_id as integer if available for DB foreign key
        db_user_id = None
        if user_id is not None:
            try:
                if str(user_id).isdigit():
                    db_user_id = int(user_id)
                else:
                    u_rec = User.query.filter_by(email=str(user_id)).first()
                    if u_rec:
                        db_user_id = u_rec.id
            except Exception:
                db_user_id = None

        # Initialize GRN record with default totals; computed and updated below
        grn = GRN(
            grn_number=grn_number,
            receiving_company=receiving_company,
            po_id=po_id,
            vendor_id=vendor_id,
            store_id=store_id,
            invoice_number=grn_data.get('invoice_number'),
            invoice_date=inv_date,
            received_by=db_user_id,
            subtotal=0.0,
            has_gst=False,
            gst_rate=0.0,
            gst_amount=0.0,
            total_amount=0.0,
            physical_invoice_total=physical_invoice_total,
            is_verified=is_verified,
            notes=grn_data.get('notes')
        )
        db.session.add(grn)
        db.session.flush()

        items_list = grn_data.get('items')
        if not items_list or not isinstance(items_list, list) or len(items_list) == 0:
            raise ValueError("Please provide at least one material item.")

        total_subtotal = 0.0
        total_gst_amount = 0.0

        for item_data in items_list:
            raw_mat_id = item_data.get('material_id')
            if not raw_mat_id:
                raise ValueError("Material is required for each line item.")
            try:
                material_id = int(raw_mat_id)
            except (ValueError, TypeError):
                raise ValueError("Invalid Material ID.")

            try:
                qty = int(item_data.get('quantity', 0) or 0)
            except (ValueError, TypeError):
                raise ValueError("Quantity must be a valid integer.")
            if qty <= 0:
                raise ValueError("Received quantity must be greater than zero.")

            material = Material.query.get(material_id)
            if not material:
                raise ValueError(f"Material ID {material_id} not found.")

            raw_unit_price = item_data.get('unit_price')
            if raw_unit_price is not None and str(raw_unit_price).strip() not in ('', 'null', 'None'):
                try:
                    unit_price = float(raw_unit_price)
                except (ValueError, TypeError):
                    unit_price = float(material.unit_price or 0.0)
            else:
                unit_price = float(material.unit_price or 0.0)

            line_total = round(qty * unit_price, 2)
            total_subtotal += line_total

            # Item-wise warranty calculation
            try:
                w_months = int(item_data.get('warranty_months', 0) or 0)
            except (ValueError, TypeError):
                w_months = 0
            w_notes = item_data.get('warranty_notes')
            w_terms = item_data.get('vendor_warranty_terms') or item_data.get('warranty_terms')
            if w_terms:
                w_terms = str(w_terms).strip()
            elif vendor and getattr(vendor, 'default_warranty_terms', None):
                w_terms = str(vendor.default_warranty_terms).strip()

            w_start = inv_date if inv_date else today_ist()
            if item_data.get('warranty_start_date'):
                try:
                    w_start = datetime.strptime(str(item_data['warranty_start_date'])[:10], '%Y-%m-%d').date()
                except Exception:
                    pass

            w_expiry = None
            if item_data.get('warranty_expiry_date'):
                try:
                    w_expiry = datetime.strptime(str(item_data['warranty_expiry_date'])[:10], '%Y-%m-%d').date()
                except Exception:
                    pass

            if not w_expiry and w_months > 0:
                month_val = w_start.month - 1 + w_months
                year_val = w_start.year + month_val // 12
                month_val = month_val % 12 + 1
                dim = [31, 29 if year_val % 4 == 0 and (year_val % 100 != 0 or year_val % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month_val - 1]
                day_val = min(w_start.day, dim)
                w_expiry = date(year_val, month_val, day_val)

            # Keep catalog master price in sync with purchase price
            if update_catalog_price and unit_price > 0:
                material.unit_price = unit_price

            serials = item_data.get('serials', [])
            if isinstance(serials, str):
                serials = [s.strip().upper() for s in serials.split(',') if s.strip()]
            elif isinstance(serials, list):
                serials = [str(s).strip().upper() for s in serials if str(s).strip()]

            # Rule: DO NOT assign item numbers/serials if material is in meters. Use material code only!
            unit_str = (material.unit or '').lower().strip()
            is_meters = unit_str in ['meter', 'meters', 'mtr', 'mtrs', 'm']

            if material.material_type == 'serialized' and not is_meters:
                # Auto-assign serial numbers if none were provided or auto_assign requested
                if not serials or item_data.get('auto_assign_serials'):
                    serials = generate_unique_serials_for_material(material, qty)
                elif len(serials) != qty:
                    raise ValueError(f"Serialized material '{material.name}' requires exactly {qty} serial numbers, but got {len(serials)}.")
                
                # Rule: Serials must be globally unique
                for sn in serials:
                    sn_upper = sn.strip().upper()
                    existing_sn = MaterialSerial.query.filter(
                        db.func.upper(MaterialSerial.serial_number) == sn_upper
                    ).first()
                    if existing_sn:
                        raise ValueError(f"Serial number '{sn}' already exists in system.")

                    new_serial = MaterialSerial(
                        serial_number=sn_upper,
                        material_id=material_id,
                        current_store_id=store_id,
                        vendor_id=grn.vendor_id,
                        vendor_warranty_terms=w_terms,
                        grn_id=grn.id,
                        warranty_months=w_months,
                        warranty_start_date=w_start if (w_months > 0 or w_expiry) else None,
                        warranty_expiry_date=w_expiry,
                        warranty_notes=w_notes,
                        status='IN_STOCK',
                        received_date=now_ist()
                    )
                    db.session.add(new_serial)

                    # Reconcile pre-printed barcode tag if this serial was pre-generated (case-insensitive)
                    bt = BarcodeTag.query.filter(
                        db.func.upper(BarcodeTag.tag_number) == sn_upper
                    ).first()
                    if bt:
                        bt.status = 'INWARDED'
                        bt.grn_id = grn.id
                        bt.grn_number = grn_number
                        bt.inward_at = now_ist()
                        bt.inward_by = user_name or 'System'
                        # Harmonize exact casing if tag had canonical casing
                        new_serial.serial_number = bt.tag_number
            else:
                # Consumable, bulk, or measured in meters: Do not assign item numbers, track by material code only
                serials = []

            # Increase store stock safely
            stk = get_or_create_stock(material_id, store_id)
            stk.quantity = (stk.quantity or 0) + qty

            # Create GRN Item record with item-wise warranty & GST
            try:
                g_rate = float(item_data.get('gst_rate', 0.0) or 0.0)
            except (ValueError, TypeError):
                g_rate = 0.0
            line_gst = round(line_total * (g_rate / 100.0), 2)
            total_gst_amount += line_gst

            grn_item = GRNItem(
                grn_id=grn.id,
                material_id=material_id,
                quantity=qty,
                unit_price=unit_price,
                total_price=line_total,
                gst_rate=g_rate,
                warranty_months=w_months,
                warranty_start_date=w_start if (w_months > 0 or w_expiry) else None,
                warranty_expiry_date=w_expiry,
                vendor_warranty_terms=w_terms,
                warranty_notes=w_notes,
                condition=item_data.get('condition', 'GOOD'),
                serials_json=json.dumps(serials)
            )
            db.session.add(grn_item)

            # Create Stock Ledger Transaction
            serial_display = ', '.join(serials) if serials else None
            tx = StockTransaction(
                material_id=material_id,
                store_id=store_id,
                transaction_type='PURCHASE_RECEIPT',
                quantity=qty,
                reference_type='GRN',
                reference_id=grn_number,
                serial_number=serial_display,
                performed_by=user_name or 'System',
                balance_after=stk.quantity,
                notes=f"Received via GRN {grn_number}"
            )
            db.session.add(tx)

            # Update PO received quantity if PO is linked
            if po_id:
                po_item = PurchaseOrderItem.query.filter_by(po_id=po_id, material_id=material_id).first()
                if po_item:
                    po_item.received_quantity = (po_item.received_quantity or 0) + qty

        # Compute and persist final totals:
        # subtotal is the base taxable inventory value without GST (used for stock valuation & reseller outward).
        # gst_amount is the total GST (CGST + SGST) recorded for Finance module & official GRN PDF.
        # total_amount is the gross payable amount with GST.
        total_subtotal = round(total_subtotal, 2)
        total_gst_amount = round(total_gst_amount, 2)

        # Allow explicit client-provided overall gst_amount if passed
        if grn_data.get('gst_amount') is not None and str(grn_data.get('gst_amount')).strip() not in ('', 'null', 'None'):
            try:
                client_gst = float(grn_data.get('gst_amount', 0.0) or 0.0)
                if client_gst > 0:
                    total_gst_amount = round(client_gst, 2)
            except (ValueError, TypeError):
                pass

        has_gst = (total_gst_amount > 0) or bool(grn_data.get('has_gst', False))

        effective_gst_rate = 0.0
        if grn_data.get('gst_rate') is not None and str(grn_data.get('gst_rate')).strip() not in ('', 'null', 'None'):
            try:
                effective_gst_rate = float(grn_data.get('gst_rate', 0.0) or 0.0)
            except (ValueError, TypeError):
                effective_gst_rate = 0.0
        if effective_gst_rate <= 0 and total_subtotal > 0 and total_gst_amount > 0:
            effective_gst_rate = round((total_gst_amount / total_subtotal) * 100.0, 2)

        total_gross = round(total_subtotal + total_gst_amount, 2)

        grn.subtotal = total_subtotal
        grn.has_gst = has_gst
        grn.gst_rate = round(effective_gst_rate, 2)
        grn.gst_amount = total_gst_amount
        grn.total_amount = total_gross
        if not grn.physical_invoice_total or grn.physical_invoice_total <= 0:
            grn.physical_invoice_total = total_gross

        if po_id:
            po = PurchaseOrder.query.get(po_id)
            if po:
                all_received = all(i.received_quantity >= i.quantity for i in po.items)
                any_received = any(i.received_quantity > 0 for i in po.items)
                if all_received:
                    po.status = 'RECEIVED'
                elif any_received:
                    po.status = 'PARTIALLY_RECEIVED'

        # Reconcile barcode batch used counts if any tags were inwarded
        affected_batch_ids = set()
        for bt in BarcodeTag.query.filter_by(grn_id=grn.id).all():
            affected_batch_ids.add(bt.batch_id)
        for b_id in affected_batch_ids:
            b_obj = BarcodeBatch.query.get(b_id)
            if b_obj:
                b_obj.used_count = BarcodeTag.query.filter_by(batch_id=b_id, status='INWARDED').count()

        log_audit(db_user_id, user_name or 'System', 'RECEIVE', 'GRN', grn.grn_number, new_val=grn.to_dict())
        db.session.commit()

        # Trigger WH_GRN_INWARD notification
        try:
            from app.services_notification import dispatch_event_notification
            v_obj = InventoryVendor.query.get(grn.vendor_id) if grn.vendor_id else None
            s_obj = Store.query.get(grn.store_id) if grn.store_id else None
            items_text = "\n".join(f"• {getattr(it, 'quantity', getattr(it, 'received_quantity', 1))} {getattr(it.material, 'unit', 'pcs') if it.material else 'pcs'} {getattr(it, 'material_name', None) or (it.material.name if it.material else 'Item')}" for it in grn.items[:8])
            grn_context = {
                "grn_number": grn.grn_number,
                "vendor_name": v_obj.name if v_obj else "Direct Vendor",
                "store_name": s_obj.name if s_obj else "Main Store",
                "invoice_number": grn.invoice_number or "N/A",
                "total_items": f"{len(grn.items)} items",
                "items_summary": items_text,
                "total_amount": f"{grn.total_amount:,.2f}",
                "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M"),
                "operator_name": user_name or "Storekeeper",
                "details": f"GRN {grn.grn_number} inwarded at {s_obj.name if s_obj else 'Store'} from {v_obj.name if v_obj else 'Vendor'} with {len(grn.items)} item(s)."
            }
            dispatch_event_notification(
                "WH_GRN_INWARD",
                context=grn_context,
                reference_id=grn.grn_number,
                operator_id=db_user_id,
                operator_name=user_name,
                async_dispatch=True
            )
        except Exception as notify_err:
            logger.warning(f"[Inventory Notification Warning] WH_GRN_INWARD notification failed: {notify_err}")

        return grn
    except Exception as e:
        db.session.rollback()
        raise e

def update_grn_receipt(grn_id, grn_data, user_id=None, user_name="System"):
    """
    Update an existing Goods Receipt Note (invoice #, date, notes, prices, warranty, physical verification).
    In unverified state or when materials delivered later:
    - Supports adjusting item quantities (increasing stock for materials delivered later or reducing).
    - Supports adding new material line items delivered later (with stock & serial generation).
    - Supports removing line items if unallocated.
    - Recalculates subtotal, GST ITC, gross invoiced totals, and transitions verification state.
    """
    try:
        grn = GRN.query.get(grn_id)
        if not grn:
            raise ValueError(f"GRN with ID {grn_id} not found.")

        if 'receiving_company' in grn_data and grn_data['receiving_company']:
            rc = grn_data['receiving_company'].strip()
            if rc in ['Joitex', 'Spacelink']:
                grn.receiving_company = rc

        # Store shift handling
        if 'store_id' in grn_data and grn_data['store_id']:
            new_store_id = int(grn_data['store_id'])
            old_store_id = grn.store_id
            if new_store_id != old_store_id:
                store_obj = Store.query.get(new_store_id)
                if not store_obj:
                    raise ValueError(f"Store with ID {new_store_id} not found.")
                for itm in grn.items:
                    old_stk = get_or_create_stock(itm.material_id, old_store_id)
                    new_stk = get_or_create_stock(itm.material_id, new_store_id)
                    q_val = itm.quantity or 0
                    old_stk.quantity = max(0, (old_stk.quantity or 0) - q_val)
                    new_stk.quantity = (new_stk.quantity or 0) + q_val
                    if itm.serials:
                        for sn in itm.serials:
                            ms = MaterialSerial.query.filter_by(serial_number=sn, grn_id=grn.id).first()
                            if ms and ms.status == 'IN_STOCK':
                                ms.current_store_id = new_store_id
                grn.store_id = new_store_id

        # Vendor update
        if 'vendor_id' in grn_data and grn_data['vendor_id']:
            new_v_id = int(grn_data['vendor_id'])
            if new_v_id != grn.vendor_id:
                grn.vendor_id = new_v_id
                for itm in grn.items:
                    if itm.serials:
                        for sn in itm.serials:
                            ms = MaterialSerial.query.filter_by(serial_number=sn, grn_id=grn.id).first()
                            if ms:
                                ms.vendor_id = new_v_id

        if 'invoice_number' in grn_data:
            grn.invoice_number = grn_data['invoice_number']
        if 'invoice_date' in grn_data:
            if grn_data['invoice_date']:
                try:
                    grn.invoice_date = datetime.strptime(str(grn_data['invoice_date'])[:10], '%Y-%m-%d').date()
                except Exception:
                    pass
            else:
                grn.invoice_date = None
        if 'notes' in grn_data:
            grn.notes = grn_data['notes']

        if 'physical_invoice_total' in grn_data:
            try:
                grn.physical_invoice_total = float(grn_data['physical_invoice_total'] or 0.0)
            except (ValueError, TypeError):
                pass
        if 'is_verified' in grn_data:
            grn.is_verified = bool(grn_data['is_verified'])

        # Process line items if provided in payload
        items_data = grn_data.get('items')
        if items_data is not None:
            if not isinstance(items_data, list) or len(items_data) == 0:
                raise ValueError("Purchased material receipt must contain at least one line item.")

            processed_item_ids = set()

            for it in items_data:
                item_id = it.get('id')
                grn_item = None
                if item_id:
                    grn_item = GRNItem.query.filter_by(id=int(item_id), grn_id=grn.id).first()

                raw_mat_id = it.get('material_id')
                if not raw_mat_id and not grn_item:
                    raise ValueError("Material is required for each line item.")

                mat_id = int(raw_mat_id) if raw_mat_id else grn_item.material_id
                mat = Material.query.get(mat_id)
                if not mat:
                    raise ValueError(f"Material ID {mat_id} not found.")

                unit_str = (mat.unit or '').lower().strip()
                is_meters = unit_str in ['meter', 'meters', 'mtr', 'mtrs', 'm']
                is_serialized = (mat.material_type == 'serialized') and not is_meters

                try:
                    new_qty = int(it.get('quantity', 0) or 0)
                except (ValueError, TypeError):
                    new_qty = 0
                if new_qty <= 0:
                    raise ValueError(f"Quantity for material '{mat.name}' must be greater than zero.")

                raw_unit_price = it.get('unit_price')
                if raw_unit_price is not None and str(raw_unit_price).strip() not in ('', 'null', 'None'):
                    try:
                        unit_price = float(raw_unit_price)
                    except (ValueError, TypeError):
                        unit_price = float(grn_item.unit_price or 0.0) if grn_item else float(mat.unit_price or 0.0)
                elif grn_item:
                    unit_price = float(grn_item.unit_price or 0.0)
                else:
                    unit_price = float(mat.unit_price or 0.0)

                cond = it.get('condition') or (grn_item.condition if grn_item else 'GOOD')
                try:
                    gst_rate = float(it.get('gst_rate', 0.0) or 0.0) if 'gst_rate' in it else (float(grn_item.gst_rate or 0.0) if grn_item else 0.0)
                except (ValueError, TypeError):
                    gst_rate = 0.0

                try:
                    w_months = int(it.get('warranty_months', (grn_item.warranty_months if grn_item else 0)) or 0)
                except (ValueError, TypeError):
                    w_months = 0
                w_terms = (it.get('vendor_warranty_terms') or (grn_item.vendor_warranty_terms if grn_item else '') or '').strip()
                w_notes = it.get('warranty_notes') if 'warranty_notes' in it else (grn_item.warranty_notes if grn_item else '')

                w_start = grn.invoice_date or today_ist()
                if it.get('warranty_start_date'):
                    try:
                        w_start = datetime.strptime(str(it['warranty_start_date'])[:10], '%Y-%m-%d').date()
                    except Exception:
                        pass
                elif grn_item and grn_item.warranty_start_date:
                    w_start = grn_item.warranty_start_date

                w_expiry = None
                if it.get('warranty_expiry_date'):
                    try:
                        w_expiry = datetime.strptime(str(it['warranty_expiry_date'])[:10], '%Y-%m-%d').date()
                    except Exception:
                        pass
                elif w_months > 0:
                    month_val = w_start.month - 1 + w_months
                    year_val = w_start.year + month_val // 12
                    month_val = month_val % 12 + 1
                    dim = [31, 29 if year_val % 4 == 0 and (year_val % 100 != 0 or year_val % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month_val - 1]
                    day_val = min(w_start.day, dim)
                    w_expiry = date(year_val, month_val, day_val)

                provided_serials = it.get('serials', [])
                if isinstance(provided_serials, str):
                    provided_serials = [s.strip() for s in provided_serials.split(',') if s.strip()]
                elif not isinstance(provided_serials, list):
                    provided_serials = []

                if grn_item:
                    old_qty = grn_item.quantity or 0
                    qty_diff = new_qty - old_qty

                    # If material model was changed on this row
                    if grn_item.material_id != mat_id:
                        old_stk = get_or_create_stock(grn_item.material_id, grn.store_id)
                        old_stk.quantity = max(0, (old_stk.quantity or 0) - old_qty)
                        new_stk = get_or_create_stock(mat_id, grn.store_id)
                        new_stk.quantity = (new_stk.quantity or 0) + new_qty
                        if grn_item.serials:
                            for sn in grn_item.serials:
                                ms = MaterialSerial.query.filter_by(serial_number=sn, grn_id=grn.id).first()
                                if ms:
                                    if ms.status != 'IN_STOCK':
                                        raise ValueError(f"Cannot change material: Serial '{sn}' is {ms.status}.")
                                    db.session.delete(ms)
                            grn_item.serials_json = json.dumps([])
                        grn_item.material_id = mat_id
                        qty_diff = 0

                    if qty_diff != 0:
                        stk = get_or_create_stock(mat_id, grn.store_id)
                        if qty_diff > 0:
                            # Additional material arrived later
                            stk.quantity = (stk.quantity or 0) + qty_diff
                            tx = StockTransaction(
                                material_id=mat_id,
                                store_id=grn.store_id,
                                transaction_type='PURCHASE_RECEIPT',
                                quantity=qty_diff,
                                reference_type='GRN',
                                reference_id=grn.grn_number,
                                balance_after=stk.quantity,
                                performed_by=user_name or 'System',
                                notes=f"Additional stock received via GRN {grn.grn_number} update"
                            )
                            db.session.add(tx)
                        else:
                            # Quantity reduced
                            stk.quantity = max(0, (stk.quantity or 0) + qty_diff)
                            tx = StockTransaction(
                                material_id=mat_id,
                                store_id=grn.store_id,
                                transaction_type='PURCHASE_RECEIPT',
                                quantity=qty_diff,
                                reference_type='GRN',
                                reference_id=grn.grn_number,
                                balance_after=stk.quantity,
                                performed_by=user_name or 'System',
                                notes=f"Quantity reduced via GRN {grn.grn_number} update"
                            )
                            db.session.add(tx)

                        if grn.po_id:
                            po_item = PurchaseOrderItem.query.filter_by(po_id=grn.po_id, material_id=mat_id).first()
                            if po_item:
                                po_item.received_quantity = max(0, (po_item.received_quantity or 0) + qty_diff)

                    # Reconcile serial numbers (runs for typo fixes, serial replacements, additions and removals)
                    if is_serialized:
                        existing_sns = list(grn_item.serials or [])
                        clean_provided = [str(s).strip().upper() for s in provided_serials if str(s).strip()]

                        # If fewer serials provided than new_qty, auto-generate remainder
                        if len(clean_provided) < new_qty:
                            needed = new_qty - len(clean_provided)
                            auto_sns = generate_unique_serials_for_material(mat, needed)
                            clean_provided.extend(auto_sns)
                        elif len(clean_provided) > new_qty:
                            clean_provided = clean_provided[:new_qty]

                        removed_sns = [s for s in existing_sns if s not in clean_provided]
                        added_sns = [s for s in clean_provided if s not in existing_sns]

                        # Case 1: 1-to-1 typo correction or rename (e.g. user fixed typing mistake in serial)
                        if len(removed_sns) == 1 and len(added_sns) == 1:
                            old_sn = removed_sns[0]
                            new_sn = added_sns[0]
                            ms = MaterialSerial.query.filter_by(serial_number=old_sn, grn_id=grn.id).first()
                            if not ms:
                                ms = MaterialSerial.query.filter_by(serial_number=old_sn).first()
                            if ms:
                                if ms.status != 'IN_STOCK':
                                    raise ValueError(f"Cannot edit serial '{old_sn}': hardware is currently in status '{ms.status}'.")
                                clash = MaterialSerial.query.filter_by(serial_number=new_sn).first()
                                if clash and clash.id != ms.id:
                                    raise ValueError(f"Serial number '{new_sn}' already exists in system.")
                                ms.serial_number = new_sn
                                ms.vendor_id = grn.vendor_id
                                ms.current_store_id = grn.store_id
                                ms.vendor_warranty_terms = w_terms
                                ms.warranty_months = w_months
                                ms.warranty_start_date = w_start if (w_months > 0 or w_expiry) else None
                                ms.warranty_expiry_date = w_expiry
                                ms.warranty_notes = w_notes
                                ms.updated_at = now_ist()
                            else:
                                clash = MaterialSerial.query.filter_by(serial_number=new_sn).first()
                                if clash and clash.grn_id != grn.id:
                                    raise ValueError(f"Serial number '{new_sn}' already exists in system.")
                                elif not clash:
                                    new_ms = MaterialSerial(
                                        serial_number=new_sn, material_id=mat_id, current_store_id=grn.store_id, vendor_id=grn.vendor_id,
                                        vendor_warranty_terms=w_terms, grn_id=grn.id, warranty_months=w_months,
                                        warranty_start_date=w_start if (w_months > 0 or w_expiry) else None, warranty_expiry_date=w_expiry,
                                        warranty_notes=w_notes, status='IN_STOCK', received_date=now_ist()
                                    )
                                    db.session.add(new_ms)

                        # Case 2: Multi-serial additions, removals or replacements
                        elif removed_sns or added_sns:
                            for old_sn in removed_sns:
                                ms = MaterialSerial.query.filter_by(serial_number=old_sn, grn_id=grn.id).first()
                                if not ms:
                                    ms = MaterialSerial.query.filter_by(serial_number=old_sn).first()
                                if ms:
                                    if ms.status != 'IN_STOCK':
                                        raise ValueError(f"Cannot edit serial '{old_sn}': hardware is currently in status '{ms.status}'.")
                                    db.session.delete(ms)

                            for new_sn in added_sns:
                                clash = MaterialSerial.query.filter_by(serial_number=new_sn).first()
                                if clash and clash.grn_id != grn.id:
                                    raise ValueError(f"Serial number '{new_sn}' already exists in system.")
                                elif not clash:
                                    new_ms = MaterialSerial(
                                        serial_number=new_sn, material_id=mat_id, current_store_id=grn.store_id, vendor_id=grn.vendor_id,
                                        vendor_warranty_terms=w_terms, grn_id=grn.id, warranty_months=w_months,
                                        warranty_start_date=w_start if (w_months > 0 or w_expiry) else None, warranty_expiry_date=w_expiry,
                                        warranty_notes=w_notes, status='IN_STOCK', received_date=now_ist()
                                    )
                                    db.session.add(new_ms)

                        # Always persist clean_provided in grn_item.serials_json
                        grn_item.serials_json = json.dumps(clean_provided)

                        # Reconcile StockTransaction display string
                        tx = StockTransaction.query.filter_by(reference_id=grn.grn_number, material_id=mat_id).first()
                        if tx:
                            tx.serial_number = ', '.join(clean_provided)
                    else:
                        grn_item.serials_json = json.dumps([])

                    grn_item.quantity = new_qty
                    grn_item.unit_price = unit_price
                    grn_item.condition = cond
                    grn_item.gst_rate = gst_rate
                    grn_item.warranty_months = w_months
                    grn_item.warranty_start_date = w_start if (w_months > 0 or w_expiry) else None
                    grn_item.warranty_expiry_date = w_expiry
                    grn_item.vendor_warranty_terms = w_terms
                    grn_item.warranty_notes = w_notes
                    grn_item.total_price = round(new_qty * unit_price, 2)

                    if grn_item.serials:
                        for sn in grn_item.serials:
                            ms = MaterialSerial.query.filter_by(serial_number=sn, grn_id=grn.id).first()
                            if ms:
                                ms.warranty_months = w_months
                                ms.warranty_start_date = grn_item.warranty_start_date
                                ms.warranty_expiry_date = grn_item.warranty_expiry_date
                                ms.vendor_warranty_terms = w_terms
                                ms.vendor_id = grn.vendor_id

                    processed_item_ids.add(grn_item.id)

                else:
                    # New line item delivered later
                    stk = get_or_create_stock(mat_id, grn.store_id)
                    stk.quantity = (stk.quantity or 0) + new_qty

                    new_item_serials = []
                    if is_serialized:
                        new_item_serials = list(provided_serials)
                        if len(new_item_serials) < new_qty:
                            auto_sns = generate_unique_serials_for_material(mat, new_qty - len(new_item_serials))
                            new_item_serials.extend(auto_sns)
                        elif len(new_item_serials) > new_qty:
                            new_item_serials = new_item_serials[:new_qty]

                        for sn in new_item_serials:
                            existing_sn = MaterialSerial.query.filter_by(serial_number=sn).first()
                            if existing_sn:
                                raise ValueError(f"Serial '{sn}' already exists in system.")
                            ms = MaterialSerial(
                                serial_number=sn,
                                material_id=mat_id,
                                current_store_id=grn.store_id,
                                vendor_id=grn.vendor_id,
                                vendor_warranty_terms=w_terms,
                                grn_id=grn.id,
                                warranty_months=w_months,
                                warranty_start_date=w_start if (w_months > 0 or w_expiry) else None,
                                warranty_expiry_date=w_expiry,
                                warranty_notes=w_notes,
                                status='IN_STOCK',
                                received_date=now_ist()
                            )
                            db.session.add(ms)

                    new_grn_item = GRNItem(
                        grn_id=grn.id,
                        material_id=mat_id,
                        quantity=new_qty,
                        unit_price=unit_price,
                        total_price=round(new_qty * unit_price, 2),
                        gst_rate=gst_rate,
                        warranty_months=w_months,
                        warranty_start_date=w_start if (w_months > 0 or w_expiry) else None,
                        warranty_expiry_date=w_expiry,
                        vendor_warranty_terms=w_terms,
                        warranty_notes=w_notes,
                        condition=cond,
                        serials_json=json.dumps(new_item_serials)
                    )
                    db.session.add(new_grn_item)
                    db.session.flush()
                    processed_item_ids.add(new_grn_item.id)

                    tx = StockTransaction(
                        material_id=mat_id,
                        store_id=grn.store_id,
                        transaction_type='PURCHASE_RECEIPT',
                        quantity=new_qty,
                        reference_type='GRN',
                        reference_id=grn.grn_number,
                        balance_after=stk.quantity,
                        performed_by=user_name or 'System',
                        notes=f"New material line added via GRN {grn.grn_number} update"
                    )
                    db.session.add(tx)

                    if grn.po_id:
                        po_item = PurchaseOrderItem.query.filter_by(po_id=grn.po_id, material_id=mat_id).first()
                        if po_item:
                            po_item.received_quantity = (po_item.received_quantity or 0) + new_qty

                if grn_data.get('update_catalog_price', True) and unit_price > 0:
                    mat.unit_price = unit_price

            # Remove items that were deleted from the form
            for existing_item in list(grn.items):
                if existing_item.id not in processed_item_ids:
                    if existing_item.serials:
                        for sn in existing_item.serials:
                            ms = MaterialSerial.query.filter_by(serial_number=sn, grn_id=grn.id).first()
                            if ms:
                                if ms.status != 'IN_STOCK':
                                    raise ValueError(f"Cannot remove line item: Serial '{sn}' is currently {ms.status}.")
                                db.session.delete(ms)
                    stk = get_or_create_stock(existing_item.material_id, grn.store_id)
                    stk.quantity = max(0, (stk.quantity or 0) - (existing_item.quantity or 0))
                    tx = StockTransaction(
                        material_id=existing_item.material_id,
                        store_id=grn.store_id,
                        transaction_type='PURCHASE_RECEIPT',
                        quantity=-(existing_item.quantity or 0),
                        reference_type='GRN',
                        reference_id=grn.grn_number,
                        balance_after=stk.quantity,
                        performed_by=user_name or 'System',
                        notes=f"Material line removed via GRN {grn.grn_number} update"
                    )
                    db.session.add(tx)
                    db.session.delete(existing_item)

            # Recalculate totals from updated items
            db.session.flush()
            total_subtotal = 0.0
            total_gst_amount = 0.0
            for itm in grn.items:
                total_subtotal += (itm.total_price or 0.0)
                line_gst = round((itm.total_price or 0.0) * ((itm.gst_rate or 0.0) / 100.0), 2)
                total_gst_amount += line_gst

            total_subtotal = round(total_subtotal, 2)
            total_gst_amount = round(total_gst_amount, 2)

            if grn_data.get('gst_amount') is not None and str(grn_data.get('gst_amount')).strip() not in ('', 'null', 'None'):
                try:
                    c_gst = float(grn_data.get('gst_amount', 0.0) or 0.0)
                    if c_gst > 0:
                        total_gst_amount = round(c_gst, 2)
                except (ValueError, TypeError):
                    pass

            has_gst = (total_gst_amount > 0) or bool(grn_data.get('has_gst', False))
            effective_gst_rate = float(grn_data.get('gst_rate', 0.0) or 0.0)
            if effective_gst_rate <= 0 and total_subtotal > 0 and total_gst_amount > 0:
                effective_gst_rate = round((total_gst_amount / total_subtotal) * 100.0, 2)

            grn.subtotal = total_subtotal
            grn.has_gst = has_gst
            grn.gst_rate = round(effective_gst_rate, 2)
            grn.gst_amount = total_gst_amount
            grn.total_amount = round(total_subtotal + total_gst_amount, 2)
            if not grn.physical_invoice_total or grn.physical_invoice_total <= 0:
                grn.physical_invoice_total = grn.total_amount
        elif 'total_amount' in grn_data:
            grn.total_amount = float(grn_data['total_amount'] or 0.0)

        # Ensure total gross invoiced is always base net + gst_amount if GST is present
        if grn.gst_amount and grn.gst_amount > 0 and (not grn.total_amount or grn.total_amount <= (grn.subtotal or 0.0)):
            grn.total_amount = round((grn.subtotal or 0.0) + grn.gst_amount, 2)
        if grn.gst_amount and grn.gst_amount > 0 and (not grn.physical_invoice_total or grn.physical_invoice_total <= (grn.subtotal or 0.0)):
            grn.physical_invoice_total = grn.total_amount

        log_audit(user_id, user_name, 'UPDATE', 'GRN', grn.grn_number, new_val=grn.to_dict())
        db.session.commit()
        return grn
    except Exception as e:
        db.session.rollback()
        raise e

def delete_grn_receipt(grn_id, user_id=None, user_name="System"):
    """
    Cancel / Void an existing Goods Receipt Note (GRN) and revert inventory additions.
    Safely verifies no serials have been dispatched before cancellation.
    """
    try:
        grn = GRN.query.get(grn_id)
        if not grn:
            raise ValueError(f"GRN with ID {grn_id} not found.")

        # Check items and serials
        for item in grn.items:
            if item.serials:
                for sn in item.serials:
                    ms = MaterialSerial.query.filter_by(serial_number=sn).first()
                    if ms and ms.status not in ['IN_STOCK', 'QUARANTINE', 'FAULTY']:
                        raise ValueError(f"Cannot delete GRN: Serial '{sn}' is currently in status '{ms.status}' (already dispatched).")
                    if ms:
                        db.session.delete(ms)

            # Revert stock quantity
            qty = item.quantity or 0
            if qty > 0 and grn.store_id:
                stk = Stock.query.filter_by(material_id=item.material_id, store_id=grn.store_id).first()
                if stk:
                    stk.quantity = max(0, stk.quantity - qty)
                    bal = stk.quantity
                else:
                    bal = 0

                tx = StockTransaction(
                    material_id=item.material_id,
                    store_id=grn.store_id,
                    transaction_type='RETURN_RESTOCK',
                    quantity=-qty,
                    balance_after=bal,
                    reference_type='GRN_CANCELLED',
                    reference_id=grn.grn_number,
                    performed_by=user_name,
                    notes=f"GRN {grn.grn_number} cancelled / reverted"
                )
                db.session.add(tx)

        # Revert linked pre-printed barcode tags back to PENDING
        revert_batch_ids = set()
        for bt in BarcodeTag.query.filter_by(grn_id=grn.id).all():
            bt.status = 'PENDING'
            bt.grn_id = None
            bt.grn_number = None
            bt.inward_at = None
            bt.inward_by = None
            revert_batch_ids.add(bt.batch_id)

        for b_id in revert_batch_ids:
            b_obj = BarcodeBatch.query.get(b_id)
            if b_obj:
                b_obj.used_count = BarcodeTag.query.filter_by(batch_id=b_id, status='INWARDED').count()

        grn_number = grn.grn_number
        db.session.delete(grn)
        log_audit(user_id, user_name, 'DELETE', 'GRN', grn_number, old_val={'id': grn_id, 'grn_number': grn_number})
        db.session.commit()
        return {'success': True, 'message': f"GRN {grn_number} cancelled and reverted successfully"}
    except Exception as e:
        db.session.rollback()
        raise e

def cancel_material_issue(issue_id, user_id=None, user_name="System"):
    """
    Cancel / Void a MaterialIssue (dispatch). Reverts serials and restocks consumables.
    """
    try:
        issue = MaterialIssue.query.get(issue_id)
        if not issue:
            raise ValueError(f"Issue with ID {issue_id} not found.")

        # Revert items
        for item in issue.items:
            qty = item.quantity or 0
            if item.serials:
                for sn in item.serials:
                    ms = MaterialSerial.query.filter_by(serial_number=sn).first()
                    if ms:
                        ms.status = 'IN_STOCK'
                        ms.current_store_id = issue.store_id
                        ms.notes = f"Restocked upon cancellation of Dispatch {issue.issue_number}"

            if qty > 0 and issue.store_id:
                stk = get_or_create_stock(item.material_id, issue.store_id)
                stk.quantity += qty
                tx = StockTransaction(
                    material_id=item.material_id,
                    store_id=issue.store_id,
                    transaction_type='RETURN_RESTOCK',
                    quantity=qty,
                    balance_after=stk.quantity,
                    reference_type='MATERIAL_ISSUE_CANCELLED',
                    reference_id=issue.issue_number,
                    performed_by=user_name,
                    notes=f"Dispatch {issue.issue_number} cancelled / reverted"
                )
                db.session.add(tx)

        issue_num = issue.issue_number
        db.session.delete(issue)
        log_audit(user_id, user_name, 'DELETE', 'MATERIAL_ISSUE', issue_num, old_val={'id': issue_id, 'issue_number': issue_num})
        db.session.commit()
        return {'success': True, 'message': f"Dispatch {issue_num} cancelled and reverted successfully"}
    except Exception as e:
        db.session.rollback()
        raise e

def process_stock_transfer(transfer_data, user_id=None, user_name="System"):
    """
    Process store-to-store stock transfer.
    Deducts stock from source store (TRANSFER_OUT) and adds to destination store (TRANSFER_IN).
    Moves serial locations.
    """
    try:
        from_store_id = transfer_data['from_store_id']
        to_store_id = transfer_data['to_store_id']
        if from_store_id == to_store_id:
            raise ValueError("Source store and destination store cannot be the same.")

        transfer_number = generate_ist_timestamp("TRF")
        transfer = StockTransfer(
            transfer_number=transfer_number,
            from_store_id=from_store_id,
            to_store_id=to_store_id,
            performed_by=user_id,
            notes=transfer_data.get('notes')
        )
        db.session.add(transfer)
        db.session.flush()

        for item_data in transfer_data['items']:
            material_id = item_data['material_id']
            qty = int(item_data['quantity'])
            if qty <= 0: raise ValueError("Transfer quantity must be > 0.")

            material = Material.query.get(material_id)
            if not material: raise ValueError(f"Material {material_id} not found.")

            source_stock = Stock.query.filter_by(material_id=material_id, store_id=from_store_id).first()
            if not source_stock or source_stock.quantity < qty:
                raise ValueError(f"Insufficient stock for '{material.name}' at source store. Available: {source_stock.quantity if source_stock else 0}")

            serials = item_data.get('serials', [])
            if material.material_type == 'serialized':
                if not serials:
                    avail_serials = MaterialSerial.query.filter_by(
                        material_id=material_id,
                        current_store_id=from_store_id,
                        status='IN_STOCK'
                    ).limit(qty).all()
                    if len(avail_serials) < qty:
                        raise ValueError(f"Transfer requires {qty} serials for '{material.name}', but only {len(avail_serials)} available in source store.")
                    serials = [s.serial_number for s in avail_serials]
                elif len(serials) != qty:
                    raise ValueError(f"Transfer requires {qty} serials for '{material.name}', got {len(serials)}.")
                
                for sn in serials:
                    ms = MaterialSerial.query.filter_by(serial_number=sn, material_id=material_id, current_store_id=from_store_id).first()
                    if not ms:
                        raise ValueError(f"Serial '{sn}' is not available in source store.")
                    ms.current_store_id = to_store_id

            # Deduct source stock
            source_stock.quantity -= qty
            
            # Add target stock
            dest_stock = get_or_create_stock(material_id, to_store_id)
            dest_stock.quantity += qty

            # Ledger OUT
            tx_out = StockTransaction(
                material_id=material_id,
                store_id=from_store_id,
                transaction_type='TRANSFER_OUT',
                quantity=-qty,
                reference_type='TRANSFER',
                reference_id=transfer_number,
                serial_number=', '.join(serials) if serials else None,
                performed_by=user_name,
                balance_after=source_stock.quantity,
                notes=f"Transferred to store ID {to_store_id}"
            )
            db.session.add(tx_out)

            # Ledger IN
            tx_in = StockTransaction(
                material_id=material_id,
                store_id=to_store_id,
                transaction_type='TRANSFER_IN',
                quantity=qty,
                reference_type='TRANSFER',
                reference_id=transfer_number,
                serial_number=', '.join(serials) if serials else None,
                performed_by=user_name,
                balance_after=dest_stock.quantity,
                notes=f"Transferred from store ID {from_store_id}"
            )
            db.session.add(tx_in)

            trf_item = StockTransferItem(
                transfer_id=transfer.id,
                material_id=material_id,
                quantity=qty,
                serials_json=json.dumps(serials)
            )
            db.session.add(trf_item)

        log_audit(user_id, user_name, 'TRANSFER', 'STOCK_TRANSFER', transfer_number, new_val=transfer.to_dict())
        db.session.commit()

        # Trigger WH_TRANSFER_TRANSIT notification
        try:
            from app.services_notification import dispatch_event_notification
            s_from = Store.query.get(from_store_id)
            s_to = Store.query.get(to_store_id)
            items_list = transfer_data.get('items', [])
            items_summary_lines = []
            total_qty_transferred = 0
            primary_unit = "pcs"
            for it_data in items_list:
                m_obj = Material.query.get(it_data.get('material_id'))
                q_val = it_data.get('quantity', 0)
                m_name = m_obj.name if m_obj else f"Item #{it_data.get('material_id')}"
                u_str = (m_obj.unit if m_obj else None) or "pcs"
                primary_unit = u_str
                total_qty_transferred += q_val
                items_summary_lines.append(f"{m_name}: {q_val} {u_str}")
            items_text = ", ".join(items_summary_lines) if items_summary_lines else "General Materials"

            trf_context = {
                "transfer_id": transfer_number,
                "transfer_no": transfer_number,
                "voucher_no": transfer_number,
                "source_store": s_from.name if s_from else f"Store #{from_store_id}",
                "dest_store": s_to.name if s_to else f"Store #{to_store_id}",
                "from_store": s_from.name if s_from else f"Store #{from_store_id}",
                "to_store": s_to.name if s_to else f"Store #{to_store_id}",
                "items_summary": items_text,
                "items_list": items_text,
                "qty": total_qty_transferred,
                "unit": primary_unit,
                "status": "IN_TRANSIT",
                "operator_name": user_name,
                "total_items": f"{len(items_list)} item(s)",
                "details": f"Inter-store transfer of {items_text} from {s_from.name if s_from else from_store_id} to {s_to.name if s_to else to_store_id}."
            }
            dispatch_event_notification(
                "WH_TRANSFER_TRANSIT",
                context=trf_context,
                reference_id=transfer_number,
                operator_id=user_id,
                operator_name=user_name,
                async_dispatch=True
            )
        except Exception as notify_err:
            logger.warning(f"[Inventory Notification Warning] WH_TRANSFER_TRANSIT notification failed: {notify_err}")

        return transfer
    except Exception as e:
        db.session.rollback()
        raise e

def reverse_and_delete_stock_transfer(transfer_id, user_id=None, user_name="System"):
    """
    Cancel / Void a Store-to-Store Stock Transfer and revert inventory movements.
    Deducts transferred stock from destination store and returns it to source store.
    Moves serials back to source store with audit ledger entries.
    """
    try:
        transfer = StockTransfer.query.get(transfer_id)
        if not transfer:
            raise ValueError(f"Stock transfer with ID {transfer_id} not found.")

        tnum = transfer.transfer_number
        from_store_id = transfer.from_store_id
        to_store_id = transfer.to_store_id

        # Verify whether serials transferred are still in destination store
        for item in transfer.items:
            serials = item.serials or []
            for sn in serials:
                ms = MaterialSerial.query.filter_by(serial_number=sn, material_id=item.material_id).first()
                if ms and ms.current_store_id != to_store_id:
                    raise ValueError(f"Cannot revert transfer: Serial '{sn}' is no longer in destination store (current store: {ms.current_store_id}, status: {ms.status}).")

        # Revert items
        for item in transfer.items:
            mat_id = item.material_id
            qty = item.quantity or 0
            serials = item.serials or []

            # Deduct from destination store
            dest_stock = Stock.query.filter_by(material_id=mat_id, store_id=to_store_id).first()
            if dest_stock:
                dest_stock.quantity = max(0, dest_stock.quantity - qty)

            # Return to source store
            src_stock = get_or_create_stock(mat_id, from_store_id)
            src_stock.quantity += qty

            # Move serials back
            if serials:
                for sn in serials:
                    ms = MaterialSerial.query.filter_by(serial_number=sn, material_id=mat_id).first()
                    if ms:
                        ms.current_store_id = from_store_id
                        ms.notes = f"Reverted to source store upon deletion of Transfer {tnum}"

            # Immutable Ledger Reversal
            tx_dest = StockTransaction(
                material_id=mat_id,
                store_id=to_store_id,
                transaction_type='TRANSFER_REVERT',
                quantity=-qty,
                reference_type='TRANSFER_REVERT',
                reference_id=tnum,
                serial_number=', '.join(serials) if serials else None,
                performed_by=user_name,
                balance_after=dest_stock.quantity if dest_stock else 0,
                notes=f"Reversed transfer {tnum} back to store ID {from_store_id}"
            )
            db.session.add(tx_dest)

            tx_src = StockTransaction(
                material_id=mat_id,
                store_id=from_store_id,
                transaction_type='TRANSFER_REVERT',
                quantity=qty,
                reference_type='TRANSFER_REVERT',
                reference_id=tnum,
                serial_number=', '.join(serials) if serials else None,
                performed_by=user_name,
                balance_after=src_stock.quantity,
                notes=f"Reversed transfer {tnum} from store ID {to_store_id}"
            )
            db.session.add(tx_src)

        old_val = transfer.to_dict()
        db.session.delete(transfer)
        log_audit(user_id, user_name, 'DELETE', 'STOCK_TRANSFER', tnum, old_val=old_val)
        db.session.commit()
        return {'success': True, 'message': f"Transfer {tnum} reversed and deleted successfully"}
    except Exception as e:
        db.session.rollback()
        raise e

def process_stock_adjustment(adj_data, user_id=None, user_name="System"):
    """
    Perform controlled physical stock adjustment with reason logging.
    Updates store stock quantity and creates an audit transaction.
    """
    try:
        store_id = adj_data['store_id']
        material_id = adj_data['material_id']
        new_qty = int(adj_data['new_quantity'])
        reason = adj_data['reason']
        notes = adj_data.get('notes')

        if new_qty < 0: raise ValueError("Stock quantity cannot be negative.")

        stk = get_or_create_stock(material_id, store_id)
        old_qty = stk.quantity
        diff = new_qty - old_qty

        stk.quantity = new_qty

        adj_num = generate_ist_timestamp("ADJ")
        adj = StockAdjustment(
            adjustment_number=adj_num,
            store_id=store_id,
            material_id=material_id,
            old_quantity=old_qty,
            new_quantity=new_qty,
            adjustment_quantity=diff,
            reason=reason,
            performed_by=user_id or 1,
            notes=notes
        )
        db.session.add(adj)

        tx_type = 'ADJUSTMENT_IN' if diff >= 0 else 'ADJUSTMENT_OUT'
        tx = StockTransaction(
            material_id=material_id,
            store_id=store_id,
            transaction_type=tx_type,
            quantity=diff,
            reference_type='ADJUSTMENT',
            reference_id=adj_num,
            performed_by=user_name,
            balance_after=new_qty,
            notes=f"Stock adjustment: {reason}. {notes or ''}"
        )
        db.session.add(tx)

        log_audit(user_id, user_name, 'ADJUST', 'STOCK_ADJUSTMENT', adj_num, old_val={'quantity': old_qty}, new_val={'quantity': new_qty})
        db.session.commit()
        return adj
    except Exception as e:
        db.session.rollback()
        raise e

def process_customer_dispatch(dispatch_data, user_id=None, user_name="System"):
    """
    Dispatch physical material/serial for outward deployment (POP Location or Reseller).
    - In ISP warehouse operations, materials are deployed to POP locations or Resellers.
    - Updates serial status to 'IN_USE'
    - Sets destination (POP location or Reseller details)
    - Decrements store stock for the source store
    - Writes StockTransaction (OUTWARD_DISPATCH) and AuditLog
    """
    try:
        raw_target = (dispatch_data.get('target_type') or 'POP_LOCATION').strip().upper()
        if raw_target in ['RESELLER', 'OPERATOR']:
            target_type = 'RESELLER'
        else:
            target_type = 'POP_LOCATION'

        pop_location = (dispatch_data.get('pop_location') or dispatch_data.get('destination_details') or dispatch_data.get('location_details') or dispatch_data.get('company_customer_name') or '').strip()
        reseller_id = dispatch_data.get('reseller_id')
        reseller_name = dispatch_data.get('reseller_name')
        reseller_customer_name = dispatch_data.get('reseller_customer_name')

        if target_type == 'RESELLER':
            if not reseller_id and not reseller_name:
                raise ValueError("Reseller is required for reseller dispatch.")
            if reseller_id and not reseller_name:
                from app.models_finance import Operator
                op = Operator.query.get(reseller_id)
                if op:
                    reseller_name = op.name
        else:
            if not pop_location:
                pop_location = "Field POP Station"

        sn_input = dispatch_data.get('serial_number') or dispatch_data.get('serial_id')
        if not sn_input:
            raise ValueError("Serial number is required for hardware dispatch.")

        ms = None
        if isinstance(sn_input, int) or (isinstance(sn_input, str) and str(sn_input).isdigit()):
            ms = MaterialSerial.query.get(int(sn_input))
        if not ms:
            ms = MaterialSerial.query.filter_by(serial_number=str(sn_input).strip()).first()

        if not ms:
            raise ValueError(f"Serial number '{sn_input}' not found in inventory.")

        if ms.status not in ['IN_STOCK', 'ALLOCATED', 'ISSUED']:
            curr_holder = ms.reseller_name if ms.reseller_name else (ms.pop_location if ms.pop_location else ms.status)
            raise ValueError(f"Serial '{ms.serial_number}' is not available for dispatch (Current status: {ms.status}, destination: {curr_holder}).")

        store_id = dispatch_data.get('store_id') or ms.current_store_id
        ticket_number = dispatch_data.get('ticket_number')
        notes = dispatch_data.get('notes')

        eng_id = dispatch_data.get('engineer_id')
        engineer = None
        if eng_id:
            try:
                engineer = Engineer.query.get(int(eng_id))
            except Exception:
                pass
        if not engineer:
            engineer = Engineer.query.first()

        # Decrement store stock if currently assigned to store
        balance_after = 0
        if store_id:
            stk = Stock.query.filter_by(material_id=ms.material_id, store_id=store_id).first()
            if stk:
                if stk.quantity > 0:
                    stk.quantity -= 1
                balance_after = stk.quantity

        # Update Serial Record
        ms.status = 'IN_USE'
        ms.current_customer_id = None
        ms.current_engineer_id = engineer.id if engineer else None
        ms.target_type = target_type
        ms.pop_location = pop_location if target_type == 'POP_LOCATION' else None
        ms.reseller_id = reseller_id if target_type == 'RESELLER' else None
        ms.reseller_name = reseller_name if target_type == 'RESELLER' else None
        ms.reseller_customer_name = reseller_customer_name if target_type == 'RESELLER' else None
        ms.current_store_id = None
        ms.issue_date = now_ist()
        ms.consumption_date = now_ist()
        ms.ticket_number = ticket_number or ms.ticket_number

        if target_type == 'RESELLER':
            dest_desc = f"Reseller: {reseller_name}" + (f" (Client: {reseller_customer_name})" if reseller_customer_name else "")
            ms.notes = notes or f"Dispatched for Reseller: {reseller_name}"
        else:
            dest_desc = f"POP Location: {pop_location}"
            ms.notes = notes or f"Dispatched for POP Location: {pop_location}"

        # Ledger Transaction
        tx = StockTransaction(
            material_id=ms.material_id,
            store_id=store_id,
            engineer_id=engineer.id if engineer else None,
            transaction_type='CUSTOMER_DISPATCH',
            quantity=-1,
            reference_type='RESELLER' if target_type == 'RESELLER' else 'POP_LOCATION',
            reference_id=str(reseller_id) if target_type == 'RESELLER' else (pop_location or 'POP'),
            serial_number=ms.serial_number,
            performed_by=user_name,
            balance_after=balance_after,
            notes=f"Dispatched to {dest_desc} via Engineer {engineer.name if engineer else 'Staff'}. Ticket: {ticket_number or 'N/A'}. {notes or ''}".strip()
        )
        db.session.add(tx)

        # Reflect in Stock Outward (create MaterialIssue)
        count = MaterialIssue.query.count() + 1
        issue_number = f"ISS-{now_ist().strftime('%Y%m')}-{str(count).zfill(4)}"
        mat = ms.material_rel
        unit_price = float(mat.unit_price or 0.0) if mat else 0.0

        issue_item = MaterialIssueItem(
            material_id=ms.material_id,
            quantity=1,
            unit_price=unit_price,
            total_price=unit_price,
            serials_json=json.dumps([ms.serial_number])
        )
        issue = MaterialIssue(
            issue_number=issue_number,
            store_id=store_id or 1,
            engineer_id=engineer.id if engineer else 1,
            target_type=target_type,
            company_customer_id=None,
            company_customer_name=pop_location if target_type == 'POP_LOCATION' else None,
            reseller_id=reseller_id if target_type == 'RESELLER' else None,
            reseller_name=reseller_name if target_type == 'RESELLER' else None,
            reseller_customer_name=reseller_customer_name if target_type == 'RESELLER' else None,
            total_amount=unit_price,
            status='ISSUED',
            issued_by=user_name,
            notes=notes or f"Dispatched via Serials ({ms.serial_number})",
            items=[issue_item]
        )
        db.session.add(issue)

        log_audit(
            user_id, user_name, 'DISPATCH', 'HARDWARE_SERIAL', ms.serial_number,
            new_val={'target_type': target_type, 'reseller_name': reseller_name, 'pop_location': pop_location, 'issue_number': issue_number}
        )
        db.session.commit()
        return ms
    except Exception as e:
        db.session.rollback()
        raise e

_material_returns_schema_ensured = False

def ensure_material_returns_schema():
    """Ensure material_returns table has created_at and all required columns across PostgreSQL and SQLite once per worker process."""
    global _material_returns_schema_ensured
    if _material_returns_schema_ensured:
        return
    try:
        from sqlalchemy import text, inspect
        inspector = inspect(db.engine)
        if 'material_returns' not in inspector.get_table_names():
            return
        existing_cols = {c['name'] for c in inspector.get_columns('material_returns')}
        is_postgres = 'postgres' in str(db.engine.url).lower()

        missing_cols = [
            ('created_at', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
            ('return_number', "VARCHAR(50)"),
            ('engineer_id', "INTEGER"),
            ('engineer_name', "VARCHAR(100)"),
            ('store_id', "INTEGER"),
            ('material_id', "INTEGER"),
            ('serial_number', "VARCHAR(100)"),
            ('quantity', "INTEGER DEFAULT 1"),
            ('condition', "VARCHAR(20) DEFAULT 'GOOD'"),
            ('action_taken', "VARCHAR(100)"),
            ('target_type', "VARCHAR(30) DEFAULT 'POP_LOCATION'"),
            ('pop_location', "VARCHAR(255)"),
            ('reseller_id', "INTEGER"),
            ('reseller_name', "VARCHAR(150)"),
            ('reseller_customer_name', "VARCHAR(150)"),
            ('status', "VARCHAR(30) DEFAULT 'COMPLETED'"),
            ('reason', "TEXT"),
            ('is_deleted', "BOOLEAN DEFAULT FALSE"),
            ('deleted_at', "TIMESTAMP")
        ]

        with db.engine.connect() as conn:
            for col_name, col_def in missing_cols:
                if col_name not in existing_cols:
                    try:
                        tbl_ref = '"material_returns"' if is_postgres else 'material_returns'
                        if is_postgres:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN IF NOT EXISTS {col_name} {col_def};"))
                        else:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN {col_name} {col_def};"))
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass

            # Always drop NOT NULL on legacy to_store_id column in PostgreSQL
            if is_postgres and 'to_store_id' in existing_cols:
                try:
                    conn.execute(text("""
                        DO $$
                        BEGIN
                            IF EXISTS (
                                SELECT 1 FROM information_schema.columns
                                WHERE table_name = 'material_returns'
                                  AND column_name = 'to_store_id'
                                  AND is_nullable = 'NO'
                            ) THEN
                                ALTER TABLE material_returns ALTER COLUMN to_store_id DROP NOT NULL;
                            END IF;
                        END $$;
                    """))
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
        _material_returns_schema_ensured = True
    except Exception:
        pass

_materials_schema_ensured = False

def ensure_materials_schema(force: bool = False):
    """Ensure materials table has is_deleted, deleted_at, category_name, safety_stock and other columns across PostgreSQL and SQLite once per worker process."""
    global _materials_schema_ensured
    if _materials_schema_ensured and not force:
        return
    try:
        from sqlalchemy import text, inspect
        inspector = inspect(db.engine)
        if 'materials' not in inspector.get_table_names():
            return
        existing_cols = {c['name'] for c in inspector.get_columns('materials')}
        is_postgres = 'postgres' in str(db.engine.url).lower()

        missing_cols = [
            ('is_deleted', "BOOLEAN DEFAULT FALSE"),
            ('deleted_at', "TIMESTAMP NULL" if is_postgres else "DATETIME NULL"),
            ('category_name', "VARCHAR(50)"),
            ('safety_stock', "INTEGER DEFAULT 15"),
            ('daily_demand', "FLOAT DEFAULT 5.0"),
            ('lead_time_days', "INTEGER DEFAULT 7"),
            ('min_stock_alert', "INTEGER DEFAULT 10"),
            ('unit_price', "FLOAT DEFAULT 0.0"),
            ('status', "VARCHAR(20) DEFAULT 'active'")
        ]

        with db.engine.connect() as conn:
            for col_name, col_def in missing_cols:
                if col_name not in existing_cols:
                    try:
                        tbl_ref = '"materials"' if is_postgres else 'materials'
                        if is_postgres:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN IF NOT EXISTS {col_name} {col_def};"))
                        else:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN {col_name} {col_def};"))
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass

            if is_postgres:
                # 1. Drop any legacy unique constraints or indexes on purged code columns (Rule 5: Serial-Centric Tracking)
                try:
                    conn.execute(text("""
                        DO $$
                        DECLARE
                            r RECORD;
                        BEGIN
                            ALTER TABLE "materials" DROP CONSTRAINT IF EXISTS "materials_item_code_key";
                            ALTER TABLE "materials" DROP CONSTRAINT IF EXISTS "materials_material_code_key";
                            ALTER TABLE "materials" DROP CONSTRAINT IF EXISTS "materials_code_key";
                            DROP INDEX IF EXISTS "materials_item_code_key";
                            DROP INDEX IF EXISTS "materials_material_code_key";
                            DROP INDEX IF EXISTS "materials_code_key";
                            DROP INDEX IF EXISTS "idx_materials_item_code";
                            DROP INDEX IF EXISTS "idx_materials_material_code";

                            FOR r IN (
                                SELECT tc.constraint_name
                                FROM information_schema.table_constraints tc
                                JOIN information_schema.constraint_column_usage ccu 
                                  ON tc.constraint_name = ccu.constraint_name
                                WHERE tc.table_name = 'materials'
                                  AND tc.constraint_type = 'UNIQUE'
                                  AND ccu.column_name IN ('item_code', 'material_code', 'code')
                            ) LOOP
                                EXECUTE 'ALTER TABLE "materials" DROP CONSTRAINT IF EXISTS ' || quote_ident(r.constraint_name);
                            END LOOP;
                        END $$;
                    """))
                    conn.commit()
                except Exception:
                    try: conn.rollback()
                    except Exception: pass

                # 2. Relax legacy columns: drop NOT NULL and set DEFAULT NULL
                for legacy_col in ['item_code', 'material_code', 'code']:
                    if legacy_col in existing_cols:
                        try:
                            conn.execute(text(f'ALTER TABLE "materials" ALTER COLUMN "{legacy_col}" DROP NOT NULL;'))
                            conn.execute(text(f'ALTER TABLE "materials" ALTER COLUMN "{legacy_col}" SET DEFAULT NULL;'))
                            conn.commit()
                        except Exception:
                            try: conn.rollback()
                            except Exception: pass
                for nullable_col in ['category_id', 'category_name', 'description']:
                    if nullable_col in existing_cols:
                        try:
                            conn.execute(text(f'ALTER TABLE "materials" ALTER COLUMN "{nullable_col}" DROP NOT NULL;'))
                            conn.commit()
                        except Exception:
                            try: conn.rollback()
                            except Exception: pass
                try:
                    conn.execute(text("""
                        DO $$
                        DECLARE
                            seq_name text;
                        BEGIN
                            seq_name := pg_get_serial_sequence('materials', 'id');
                            IF seq_name IS NOT NULL THEN
                                EXECUTE 'SELECT setval(''' || seq_name || ''', COALESCE((SELECT MAX(id) FROM materials), 1), (SELECT MAX(id) FROM materials) IS NOT NULL)';
                            END IF;
                        END $$;
                    """))
                    conn.commit()
                except Exception:
                    try: conn.rollback()
                    except Exception: pass

        _materials_schema_ensured = True
    except Exception as ex:
        logger.error(f"[Schema Guard] ensure_materials_schema failed: {ex}", exc_info=True)

_material_serials_schema_ensured = False

def ensure_material_serials_schema():
    """Ensure material_serials table has pop_location and other necessary columns once per worker process."""
    global _material_serials_schema_ensured
    if _material_serials_schema_ensured:
        return
    try:
        from sqlalchemy import text, inspect
        inspector = inspect(db.engine)
        if 'material_serials' not in inspector.get_table_names():
            return
        existing_cols = {c['name'] for c in inspector.get_columns('material_serials')}
        is_postgres = 'postgres' in str(db.engine.url).lower()

        missing_cols = [
            ('pop_location', "VARCHAR(255)"),
            ('target_type', "VARCHAR(30) DEFAULT 'POP_LOCATION'")
        ]

        with db.engine.connect() as conn:
            for col_name, col_def in missing_cols:
                if col_name not in existing_cols:
                    try:
                        tbl_ref = '"material_serials"' if is_postgres else 'material_serials'
                        if is_postgres:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN IF NOT EXISTS {col_name} {col_def};"))
                        else:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN {col_name} {col_def};"))
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass
    except Exception:
        pass

_faulty_materials_schema_ensured = False

def ensure_faulty_materials_schema():
    """Ensure faulty_materials table has replacement tracking columns across PostgreSQL and SQLite once per worker process."""
    global _faulty_materials_schema_ensured
    if _faulty_materials_schema_ensured:
        return
    try:
        from sqlalchemy import text, inspect
        inspector = inspect(db.engine)
        if 'faulty_materials' not in inspector.get_table_names():
            return
        existing_cols = {c['name'] for c in inspector.get_columns('faulty_materials')}
        is_postgres = 'postgres' in str(db.engine.url).lower()

        missing_cols = [
            ('replacement_serial', "VARCHAR(100)"),
            ('replacement_material_id', "INTEGER"),
            ('replacement_notes', "TEXT")
        ]

        with db.engine.connect() as conn:
            for col_name, col_def in missing_cols:
                if col_name not in existing_cols:
                    try:
                        tbl_ref = '"faulty_materials"' if is_postgres else 'faulty_materials'
                        if is_postgres:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN IF NOT EXISTS {col_name} {col_def};"))
                        else:
                            conn.execute(text(f"ALTER TABLE {tbl_ref} ADD COLUMN {col_name} {col_def};"))
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass
    except Exception:
        pass

def process_customer_return(return_data, user_id=None, user_name="System"):
    """
    Process hardware returned/recovered from customer.
    - If condition == 'GOOD': Status resets to 'IN_STOCK', increments store stock.
    - If condition == 'FAULTY': Status moves to 'FAULTY', creates FaultyMaterial quarantine record.
    - Unbinds serial from customer, records return_date.
    - Writes StockTransaction (CUSTOMER_RETURN) and AuditLog.
    """
    ensure_material_returns_schema()
    ensure_material_serials_schema()
    try:
        sn_input = return_data.get('serial_number') or return_data.get('serial_id')
        if not sn_input:
            raise ValueError("Serial number is required for recovery/return.")

        return_store_id = return_data.get('return_store_id')
        if not return_store_id:
            raise ValueError("Return store is required to receive the physical equipment.")

        store = Store.query.get(return_store_id)
        if not store:
            raise ValueError(f"Store with ID {return_store_id} does not exist.")

        ms = None
        if isinstance(sn_input, int) or (isinstance(sn_input, str) and str(sn_input).isdigit()):
            ms = MaterialSerial.query.get(int(sn_input))
        if not ms:
            ms = MaterialSerial.query.filter_by(serial_number=str(sn_input).strip()).first()
        if not ms:
            ms = MaterialSerial.query.filter(db.func.lower(MaterialSerial.serial_number) == str(sn_input).strip().lower()).first()

        # If serial is not in system, allow auto-adding it if material_id is provided
        if not ms:
            material_id = return_data.get('material_id')
            if not material_id:
                raise ValueError(f"Serial '{sn_input}' not found in inventory. Please select the Material from the dropdown to register and add it.")
            mat = Material.query.get(material_id)
            if not mat:
                raise ValueError(f"Selected material ID {material_id} does not exist.")
            ms = MaterialSerial(
                serial_number=str(sn_input).strip(),
                material_id=mat.id,
                current_store_id=return_store_id,
                status='IN_STOCK',
                notes=f"Added during recovery/return from {return_data.get('target_type', 'POP_LOCATION')}"
            )
            db.session.add(ms)
            db.session.flush()

        condition = (return_data.get('condition') or 'GOOD').upper()
        notes = return_data.get('notes')
        prev_customer = ms.current_customer
        prev_cust_ref = f"{prev_customer.name} ({prev_customer.customer_id})" if prev_customer else "Customer"

        ms.return_date = now_ist()
        ms.current_customer_id = None
        ms.current_store_id = return_store_id

        balance_after = 0
        if condition == 'GOOD':
            ms.status = 'IN_STOCK'
            stk = get_or_create_stock(ms.material_id, return_store_id)
            stk.quantity += 1
            balance_after = stk.quantity
            tx_type = 'CUSTOMER_RETURN'
            tx_qty = 1
        elif condition in ['FAULTY', 'DAMAGED']:
            ms.status = 'FAULTY'
            ms.fault_date = now_ist()
            fm_num = generate_ist_timestamp("FLT", uuid.uuid4().hex[:4].upper())
            fm = FaultyMaterial(
                record_number=fm_num,
                material_id=ms.material_id,
                store_id=return_store_id,
                serial_number=ms.serial_number,
                engineer_id=user_id if user_id else None,
                reason=notes or f"Hardware reported faulty upon recovery from {prev_cust_ref}",
                status='REPORTED'
            )
            db.session.add(fm)
            tx_type = 'CUSTOMER_RETURN_FAULTY'
            tx_qty = 0
            stk = Stock.query.filter_by(material_id=ms.material_id, store_id=return_store_id).first()
            balance_after = stk.quantity if stk else 0
        else: # SCRAPPED / LOST
            ms.status = condition
            tx_type = 'CUSTOMER_RETURN_SCRAPPED'
            tx_qty = 0
            stk = Stock.query.filter_by(material_id=ms.material_id, store_id=return_store_id).first()
            balance_after = stk.quantity if stk else 0

        # Extract Reseller & Engineer & POP context
        target_type = return_data.get('target_type') or ms.target_type or ('RESELLER' if ms.reseller_id or ms.reseller_name else 'POP_LOCATION')
        pop_location = return_data.get('pop_location') or return_data.get('location_details') or getattr(ms, 'pop_location', None) or ''
        reseller_id = return_data.get('reseller_id') or ms.reseller_id
        reseller_name = return_data.get('reseller_name') or ms.reseller_name
        reseller_cust_name = return_data.get('reseller_customer_name') or ms.reseller_customer_name

        eng_id = return_data.get('engineer_id') or ms.current_engineer_id
        engineer = None
        if eng_id:
            try:
                engineer = Engineer.query.get(int(eng_id))
            except Exception:
                try:
                    db.session.rollback()
                except Exception:
                    pass
        eng_name = engineer.name if engineer else (return_data.get('engineer_name') or "Field Technician")

        if condition == 'GOOD':
            ms.reseller_id = None
            ms.reseller_name = None
            ms.reseller_customer_name = None
            ms.current_engineer_id = None
            ms.target_type = 'POP_LOCATION' if target_type == 'POP_LOCATION' else 'RESELLER'
            ms.pop_location = None

        # Ledger Transaction
        ref_id = str(reseller_id) if target_type == 'RESELLER' else (pop_location or (prev_customer.customer_id if prev_customer else 'POP'))
        origin_label = f"POP: {pop_location}" if target_type == 'POP_LOCATION' and pop_location else (f"Reseller: {reseller_name}" if target_type == 'RESELLER' else prev_cust_ref)
        tx = StockTransaction(
            material_id=ms.material_id,
            store_id=return_store_id,
            engineer_id=engineer.id if engineer else None,
            transaction_type=tx_type,
            quantity=tx_qty,
            reference_type='RESELLER_RETURN' if target_type == 'RESELLER' else 'POP_RETURN',
            reference_id=ref_id,
            serial_number=ms.serial_number,
            performed_by=user_name,
            balance_after=balance_after,
            notes=f"Recovered from {origin_label} via {eng_name} [Condition: {condition}]. {notes or ''}".strip()
        )
        db.session.add(tx)

        # Reflect in Material Returns (create MaterialReturn record)
        return_number = generate_ist_timestamp("RET", uuid.uuid4().hex[:4].upper())
        action_taken = 'RESTOCKED' if condition == 'GOOD' else ('MOVED_TO_FAULTY' if condition == 'FAULTY' else 'SCRAPPED')

        ret = MaterialReturn(
            return_number=return_number,
            store_id=return_store_id,
            material_id=ms.material_id,
            engineer_id=engineer.id if engineer else None,
            engineer_name=eng_name,
            target_type=target_type,
            pop_location=pop_location,
            reseller_id=reseller_id,
            reseller_name=reseller_name,
            reseller_customer_name=reseller_cust_name,
            serial_number=ms.serial_number,
            quantity=1,
            condition=condition,
            action_taken=action_taken,
            status='COMPLETED',
            reason=notes or f"Recovered via Serials ({ms.serial_number})",
            created_at=now_ist()
        )
        db.session.add(ret)

        log_audit(
            user_id, user_name, 'RETURN', 'CUSTOMER_HARDWARE', ms.serial_number,
            old_val={'customer_id': prev_customer.id if prev_customer else None},
            new_val={'status': ms.status, 'condition': condition, 'store_id': return_store_id, 'return_number': return_number}
        )
        db.session.commit()
        return ms
    except Exception as e:
        db.session.rollback()
        raise e

def process_material_return(return_data, user_id=None, user_name="System"):
    """
    Process material or unique serialized hardware returned by an engineer/technician.
    Supports both single items and multi-item batch returns from the same location/origin.
    Condition Options:
    - GOOD: Adds stock back to the store (increments Stock.quantity). If serialized, sets serial status to 'IN_STOCK' at that store and clears engineer binding.
    - FAULTY: Moves to Faulty Materials (creates FaultyMaterial quarantine record). If serialized, sets serial status to 'FAULTY'. No store stock increment.
    - DAMAGED: Kept as-is (quarantine/damaged holding, does not add to usable stock). If serialized, sets serial status to 'DAMAGED'.
    """
    ensure_material_returns_schema()
    try:
        # Validate Store
        store_id = return_data.get('store_id') or return_data.get('return_store_id')
        if not store_id:
            raise ValueError("Receiving Store is required to log material return.")
        store = Store.query.get(store_id)
        if not store:
            raise ValueError(f"Store with ID {store_id} does not exist.")

        # Validate Engineer
        engineer_id = return_data.get('engineer_id')
        eng_name = return_data.get('engineer_name') or return_data.get('engineer')
        eng_obj = None
        if engineer_id:
            try:
                eng_obj = Engineer.query.get(int(engineer_id))
            except Exception:
                pass
            if not eng_obj:
                try:
                    eng_obj = User.query.get(int(engineer_id))
                except Exception:
                    pass
        if eng_obj:
            eng_disp_name = eng_obj.name
        else:
            eng_disp_name = eng_name or "Field Engineer"

        target_type = return_data.get('target_type') or ('RESELLER' if return_data.get('reseller_id') else 'POP_LOCATION')
        pop_location = return_data.get('pop_location') or return_data.get('location_details') or ''
        reseller_id = return_data.get('reseller_id')
        reseller_name = return_data.get('reseller_name')
        reseller_customer_name = return_data.get('reseller_customer_name')
        common_notes = return_data.get('notes') or return_data.get('reason') or ''

        # Check if multiple items provided
        raw_items = return_data.get('items')
        if raw_items and isinstance(raw_items, list) and len(raw_items) > 0:
            items_to_process = raw_items
            is_batch = True
        else:
            material_id = return_data.get('material_id')
            if not material_id:
                raise ValueError("Material is required for return.")
            items_to_process = [{
                'material_id': material_id,
                'serial_number': return_data.get('serial_number') or return_data.get('serial_id'),
                'quantity': return_data.get('quantity') or 1,
                'condition': return_data.get('condition') or 'GOOD',
                'notes': common_notes
            }]
            is_batch = False

        processed_returns = []

        for item in items_to_process:
            mat_id = item.get('material_id')
            if not mat_id:
                continue
            material = Material.query.get(mat_id)
            if not material:
                raise ValueError(f"Material with ID {mat_id} does not exist.")

            condition = (item.get('condition') or return_data.get('condition') or 'GOOD').strip().upper()
            if condition not in ['GOOD', 'FAULTY', 'DAMAGED']:
                condition = 'GOOD'

            item_notes = (item.get('notes') or item.get('reason') or common_notes or '').strip()
            sn_input = item.get('serial_number') or item.get('serial_id')
            qty = int(item.get('quantity') or 1)
            if qty < 1:
                qty = 1

            ms = None
            if sn_input:
                sn_clean = str(sn_input).strip()
                if isinstance(sn_input, int) or (isinstance(sn_input, str) and sn_clean.isdigit()):
                    ms = MaterialSerial.query.get(int(sn_input))
                if not ms:
                    ms = MaterialSerial.query.filter_by(serial_number=sn_clean).first()
                if not ms:
                    ms = MaterialSerial.query.filter(db.func.lower(MaterialSerial.serial_number) == sn_clean.lower()).first()
                if not ms:
                    origin_str = f"POP: {pop_location}" if target_type == 'POP_LOCATION' and pop_location else ("Reseller: " + str(reseller_name or 'LCO') if target_type == 'RESELLER' else "Field")
                    ms = MaterialSerial(
                        serial_number=sn_clean,
                        material_id=material.id,
                        current_store_id=store_id,
                        status='IN_STOCK' if condition == 'GOOD' else ('FAULTY' if condition == 'FAULTY' else 'DAMAGED'),
                        notes=f"Legacy / untracked field item registered upon return from {origin_str} by {eng_disp_name}"
                    )
                    db.session.add(ms)
                    db.session.flush()
                else:
                    ms.material_id = material.id

                # Ensure material in catalog is tracked as serialized
                if material.material_type != 'serialized':
                    material.material_type = 'serialized'
                qty = 1

            balance_after = 0
            action_taken = ''

            if condition == 'GOOD':
                action_taken = 'RESTOCKED'
                stk = get_or_create_stock(material.id, store_id)
                stk.quantity += qty
                balance_after = stk.quantity

                if ms:
                    ms.status = 'IN_STOCK'
                    ms.current_store_id = store_id
                    ms.current_engineer_id = None
                    ms.current_customer_id = None
                    ms.reseller_id = None
                    ms.reseller_name = None
                    ms.reseller_customer_name = None
                    ms.target_type = target_type
                    ms.pop_location = None
                    ms.return_date = now_ist()
                    origin_str = f"POP: {pop_location}" if target_type == 'POP_LOCATION' and pop_location else ("Reseller: " + str(reseller_name or 'LCO') if target_type == 'RESELLER' else "Field")
                    ms.notes = f"Recovered/Returned from {origin_str} to {store.name} by {eng_disp_name} [Condition: {condition}]"

                tx_type = 'RETURN_IN'
                tx_qty = qty

            elif condition == 'FAULTY':
                action_taken = 'MOVED_TO_FAULTY'
                stk = Stock.query.filter_by(material_id=material.id, store_id=store_id).first()
                balance_after = stk.quantity if stk else 0

                if ms:
                    ms.status = 'FAULTY'
                    ms.current_store_id = store_id
                    ms.current_engineer_id = None
                    ms.fault_date = now_ist()

                fm_num = generate_ist_timestamp("FLT", uuid.uuid4().hex[:4].upper())
                fm = FaultyMaterial(
                    record_number=fm_num,
                    material_id=material.id,
                    store_id=store_id,
                    engineer_id=eng_obj.id if eng_obj else None,
                    serial_number=ms.serial_number if ms else (str(sn_input).strip() if sn_input else None),
                    quantity=qty,
                    status='REPORTED',
                    reason=item_notes or f"Returned as FAULTY by {eng_disp_name}"
                )
                db.session.add(fm)
                tx_type = 'RETURN_FAULTY'
                tx_qty = 0

            else:  # DAMAGED
                action_taken = 'HELD_AS_DAMAGED'
                stk = Stock.query.filter_by(material_id=material.id, store_id=store_id).first()
                balance_after = stk.quantity if stk else 0

                if ms:
                    ms.status = 'DAMAGED'
                    ms.current_store_id = store_id
                    ms.current_engineer_id = None

                tx_type = 'RETURN_DAMAGED'
                tx_qty = 0

            ret_num = generate_ist_timestamp("RET", uuid.uuid4().hex[:4].upper())
            ret = MaterialReturn(
                return_number=ret_num,
                engineer_id=eng_obj.id if eng_obj else None,
                engineer_name=eng_disp_name,
                store_id=store_id,
                material_id=material.id,
                serial_number=ms.serial_number if ms else (str(sn_input).strip() if sn_input else None),
                quantity=qty,
                condition=condition,
                action_taken=action_taken,
                target_type=target_type,
                pop_location=pop_location,
                reseller_id=reseller_id,
                reseller_name=reseller_name,
                reseller_customer_name=reseller_customer_name,
                status='COMPLETED',
                reason=item_notes,
                created_at=now_ist()
            )
            db.session.add(ret)
            db.session.flush()

            tx = StockTransaction(
                material_id=material.id,
                store_id=store_id,
                engineer_id=eng_obj.id if eng_obj else None,
                transaction_type=tx_type,
                quantity=tx_qty,
                reference_type='MATERIAL_RETURN',
                reference_id=ret.return_number,
                serial_number=ms.serial_number if ms else None,
                performed_by=user_name,
                balance_after=balance_after,
                notes=f"Engineer Return from {eng_disp_name} [Condition: {condition}]. Action: {action_taken}. {item_notes}".strip()
            )
            db.session.add(tx)

            log_audit(
                user_id, user_name, 'RETURN', 'MATERIAL_RETURN', ret.return_number,
                new_val=ret.to_dict()
            )
            processed_returns.append(ret)

        if not processed_returns:
            raise ValueError("No valid materials or items were processed.")

        db.session.commit()

        # Trigger WH_MATERIAL_RETURN notification
        try:
            from app.services_notification import dispatch_event_notification
            ret_sample = processed_returns[0]
            items_lines = []
            for r in processed_returns[:8]:
                sn_info = f" (SN: {r.serial_number})" if r.serial_number else ""
                items_lines.append(f"• {r.quantity} {r.material.unit if r.material else 'pcs'} {r.material.name if r.material else 'Material'}{sn_info} [{r.condition}]")
            
            origin_label = ret_sample.pop_location if ret_sample.target_type == 'POP_LOCATION' else (ret_sample.reseller_name or 'Field Recovery')
            ret_context = {
                "return_number": ret_sample.return_number,
                "source_type": ret_sample.target_type or "POP_LOCATION",
                "source_name": origin_label,
                "store_name": store.name if store else "Warehouse",
                "total_hardware_pcs": str(sum(r.quantity for r in processed_returns)),
                "items_summary": "\n".join(items_lines),
                "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M"),
                "operator_name": user_name or "Storekeeper",
                "details": f"Material return #{ret_sample.return_number} of {len(processed_returns)} item(s) processed at {store.name if store else 'Store'}."
            }
            dispatch_event_notification(
                "WH_MATERIAL_RETURN",
                context=ret_context,
                reference_id=ret_sample.return_number,
                operator_id=user_id,
                operator_name=user_name,
                async_dispatch=True
            )
        except Exception as notify_err:
            logger.warning(f"[Inventory Notification Warning] WH_MATERIAL_RETURN notification failed: {notify_err}")

        return processed_returns if is_batch else processed_returns[0]
    except Exception as e:
        db.session.rollback()
        raise e


def update_material_return(return_id, update_data, user_id=None, user_name="System"):
    """
    Update an existing material return record.
    Re-balances store stock, serial status, and faulty quarantine when condition or store changes.
    """
    ret = MaterialReturn.query.get(return_id)
    if not ret:
        raise ValueError(f"Material return record #{return_id} not found.")

    old_condition = (ret.condition or 'GOOD').upper()
    old_store_id = ret.store_id
    old_qty = int(ret.quantity or 1)
    old_val = ret.to_dict()

    new_condition = (update_data.get('condition') or ret.condition or 'GOOD').strip().upper()
    if new_condition not in ['GOOD', 'FAULTY', 'DAMAGED']:
        new_condition = 'GOOD'

    new_store_id = int(update_data.get('store_id') or ret.store_id)
    new_store = Store.query.get(new_store_id)
    if not new_store:
        raise ValueError(f"Store with ID {new_store_id} does not exist.")

    new_qty = 1 if ret.serial_number else int(update_data.get('quantity') or old_qty)
    if new_qty < 1:
        new_qty = 1

    new_notes = (update_data.get('notes') or update_data.get('reason') or '').strip()

    engineer_id = update_data.get('engineer_id')
    engineer_name = update_data.get('engineer_name') or ret.engineer_name
    eng_obj = None
    if engineer_id:
        try:
            eng_obj = Engineer.query.get(int(engineer_id))
        except Exception:
            pass
        if not eng_obj:
            try:
                eng_obj = User.query.get(int(engineer_id))
            except Exception:
                pass
    if eng_obj:
        engineer_name = eng_obj.name

    target_type = update_data.get('target_type') or ret.target_type or 'POP_LOCATION'
    pop_location = update_data.get('pop_location') if target_type == 'POP_LOCATION' else ''
    reseller_id = int(update_data.get('reseller_id')) if (target_type == 'RESELLER' and update_data.get('reseller_id')) else None
    reseller_name = update_data.get('reseller_name') if target_type == 'RESELLER' else ''
    reseller_customer_name = update_data.get('reseller_customer_name') if target_type == 'RESELLER' else ''

    ms = None
    if ret.serial_number:
        ms = MaterialSerial.query.filter_by(serial_number=ret.serial_number).first()
        if not ms:
            ms = MaterialSerial.query.filter(db.func.lower(MaterialSerial.serial_number) == ret.serial_number.lower()).first()

    # Step 1: Revert previous stock / quarantine effect
    if old_condition == 'GOOD':
        old_stk = Stock.query.filter_by(material_id=ret.material_id, store_id=old_store_id).first()
        if old_stk:
            old_stk.quantity = max(0, old_stk.quantity - old_qty)
    elif old_condition == 'FAULTY' and new_condition != 'FAULTY':
        fm = FaultyMaterial.query.filter_by(
            material_id=ret.material_id,
            store_id=old_store_id,
            serial_number=ret.serial_number
        ).first()
        if fm and fm.status == 'REPORTED':
            db.session.delete(fm)

    # Step 2: Apply new condition & stock effect
    balance_after = 0
    action_taken = ''
    if new_condition == 'GOOD':
        action_taken = 'RESTOCKED'
        stk = get_or_create_stock(ret.material_id, new_store_id)
        stk.quantity += new_qty
        balance_after = stk.quantity
        if ms:
            ms.status = 'IN_STOCK'
            ms.current_store_id = new_store_id
            ms.current_engineer_id = None
            ms.current_customer_id = None
            ms.target_type = target_type
            ms.pop_location = None
    elif new_condition == 'FAULTY':
        action_taken = 'MOVED_TO_FAULTY'
        stk = Stock.query.filter_by(material_id=ret.material_id, store_id=new_store_id).first()
        balance_after = stk.quantity if stk else 0
        if ms:
            ms.status = 'FAULTY'
            ms.current_store_id = new_store_id
            ms.current_engineer_id = None
            ms.fault_date = now_ist()
        fm = FaultyMaterial.query.filter_by(
            material_id=ret.material_id,
            store_id=new_store_id,
            serial_number=ret.serial_number
        ).first()
        if not fm:
            fm_num = generate_ist_timestamp("FLT", uuid.uuid4().hex[:4].upper())
            fm = FaultyMaterial(
                record_number=fm_num,
                material_id=ret.material_id,
                store_id=new_store_id,
                engineer_id=eng_obj.id if eng_obj else None,
                serial_number=ret.serial_number,
                quantity=new_qty,
                status='REPORTED',
                reason=new_notes or f"Returned as FAULTY ({ret.return_number})"
            )
            db.session.add(fm)
        else:
            fm.store_id = new_store_id
            fm.engineer_id = eng_obj.id if eng_obj else None
            fm.reason = new_notes or fm.reason
    else:  # DAMAGED
        action_taken = 'HELD_AS_DAMAGED'
        stk = Stock.query.filter_by(material_id=ret.material_id, store_id=new_store_id).first()
        balance_after = stk.quantity if stk else 0
        if ms:
            ms.status = 'DAMAGED'
            ms.current_store_id = new_store_id
            ms.current_engineer_id = None

    # Step 3: Update MaterialReturn fields
    ret.store_id = new_store_id
    ret.engineer_id = eng_obj.id if eng_obj else None
    ret.engineer_name = engineer_name
    ret.target_type = target_type
    ret.pop_location = pop_location
    ret.reseller_id = reseller_id
    ret.reseller_name = reseller_name
    ret.reseller_customer_name = reseller_customer_name
    ret.quantity = new_qty
    ret.condition = new_condition
    ret.action_taken = action_taken
    ret.reason = new_notes

    # Step 4: Update or insert StockTransaction record
    tx = StockTransaction.query.filter_by(
        reference_type='MATERIAL_RETURN',
        reference_id=ret.return_number
    ).first()
    if tx:
        tx.store_id = new_store_id
        tx.engineer_id = ret.engineer_id
        tx.quantity = new_qty if new_condition == 'GOOD' else 0
        tx.balance_after = balance_after
        tx.performed_by = user_name
        tx.notes = f"Updated Material Return from {engineer_name} [Condition: {new_condition}]. Action: {action_taken}. {new_notes}".strip()
    else:
        tx = StockTransaction(
            material_id=ret.material_id,
            store_id=new_store_id,
            engineer_id=ret.engineer_id,
            transaction_type='RETURN_IN' if new_condition == 'GOOD' else ('RETURN_FAULTY' if new_condition == 'FAULTY' else 'RETURN_DAMAGED'),
            quantity=new_qty if new_condition == 'GOOD' else 0,
            reference_type='MATERIAL_RETURN',
            reference_id=ret.return_number,
            serial_number=ret.serial_number,
            performed_by=user_name,
            balance_after=balance_after,
            notes=f"Updated Material Return from {engineer_name} [Condition: {new_condition}]. Action: {action_taken}. {new_notes}".strip()
        )
        db.session.add(tx)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        raise e
    log_audit(user_id, user_name, 'UPDATE', 'MATERIAL_RETURN', ret.return_number, old_val=old_val, new_val=ret.to_dict())
    return ret


def delete_material_return(return_id, user_id=None, user_name="System"):
    """
    Delete a material return record and revert all inventory and tracking changes.
    """
    ret = MaterialReturn.query.get(return_id)
    if not ret:
        raise ValueError(f"Material return record #{return_id} not found.")

    ret_num = ret.return_number
    old_val = ret.to_dict()

    # Revert stock if condition was GOOD
    if ret.condition == 'GOOD':
        stk = Stock.query.filter_by(material_id=ret.material_id, store_id=ret.store_id).first()
        if stk:
            stk.quantity = max(0, stk.quantity - (ret.quantity or 1))

    # Revert faulty quarantine if condition was FAULTY
    elif ret.condition == 'FAULTY':
        fm = FaultyMaterial.query.filter_by(
            material_id=ret.material_id,
            store_id=ret.store_id,
            serial_number=ret.serial_number
        ).first()
        if fm and fm.status == 'REPORTED':
            db.session.delete(fm)

    # Revert serial status
    if ret.serial_number:
        ms = MaterialSerial.query.filter_by(serial_number=ret.serial_number).first()
        if not ms:
            ms = MaterialSerial.query.filter(db.func.lower(MaterialSerial.serial_number) == ret.serial_number.lower()).first()
        if ms:
            if ret.engineer_id:
                ms.status = 'ISSUED'
                ms.current_engineer_id = ret.engineer_id
                ms.current_store_id = None
            else:
                ms.status = 'IN_STOCK'

    # Remove StockTransaction ledger entry
    StockTransaction.query.filter_by(
        reference_type='MATERIAL_RETURN',
        reference_id=ret.return_number
    ).delete()

    db.session.delete(ret)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        raise e
    log_audit(user_id, user_name, 'DELETE', 'MATERIAL_RETURN', ret_num, old_val=old_val)
    return ret_num


def process_material_issue(issue_data, user_id=None, user_name="System"):
    """
    Process material stock outward / issue from a store to an engineer.
    The items can be for a Company Customer or a Reseller.
    - Validates Store, Engineer, Material existence and store stock sufficiency.
    - Decrements Stock.quantity at the store.
    - Decrements Material.total_quantity.
    - If serialized hardware: updates serial status to 'ISSUED', binds engineer, clears store_id.
    - Logs immutable StockTransaction ('ENGINEER_ISSUE').
    - Computes financial totals (quantity * unit_price).
    - Returns MaterialIssue record.
    """
    try:
        store_id = issue_data.get('store_id')
        if not store_id:
            raise ValueError("Issuing Store is required.")
        store = Store.query.get(store_id)
        if not store:
            raise ValueError(f"Store with ID {store_id} does not exist.")

        engineer_id = issue_data.get('engineer_id')
        if not engineer_id:
            raise ValueError("Receiving Engineer is required.")
        engineer = Engineer.query.get(engineer_id)
        if not engineer:
            raise ValueError(f"Engineer with ID {engineer_id} does not exist.")

        target_type = (issue_data.get('target_type') or 'POP_LOCATION').strip().upper()
        allowed_targets = ['POP_LOCATION', 'RESELLER', 'IN_BAG', 'CUSTOMER_END', 'BUILDING_NAME', 'SETUP_LOCATION', 'COMPANY_CUSTOMER']
        if target_type not in allowed_targets:
            target_type = 'POP_LOCATION'

        is_in_bag = (target_type == 'IN_BAG')
        company_customer_id = issue_data.get('company_customer_id')
        destination_details = (issue_data.get('destination_details') or issue_data.get('company_customer_name') or '').strip()
        company_customer_name = destination_details
        reseller_id = issue_data.get('reseller_id')
        reseller_name = (issue_data.get('reseller_name') or '').strip()
        reseller_customer_name = (issue_data.get('reseller_customer_name') or '').strip()

        target_labels = {
            'CUSTOMER_END': 'Customer End',
            'BUILDING_NAME': 'Building Name',
            'SETUP_LOCATION': 'Setup Location',
            'POP_LOCATION': 'POP Location',
            'RESELLER': 'Reseller',
            'COMPANY_CUSTOMER': 'Customer End',
            'IN_BAG': 'In-Bag (Daily Field Bag)'
        }
        target_display = target_labels.get(target_type, target_type.replace('_', ' ').title())

        if target_type == 'RESELLER':
            if not reseller_id and not reseller_name:
                raise ValueError("Reseller selection is required for reseller issue.")
            if reseller_id and not reseller_name:
                from app.models_finance import Operator
                op = Operator.query.get(reseller_id)
                if op:
                    reseller_name = op.name

        items = issue_data.get('items') or []
        if not items:
            raise ValueError("At least one material item is required to issue stock.")

        # Generate collision-free unique issue number
        prefix = f"ISS-{now_ist().strftime('%Y%m')}-"
        last_issue = MaterialIssue.query.filter(MaterialIssue.issue_number.like(f"{prefix}%")).order_by(MaterialIssue.id.desc()).first()
        next_seq = 1
        if last_issue and last_issue.issue_number:
            try:
                next_seq = int(last_issue.issue_number.split('-')[-1]) + 1
            except Exception:
                next_seq = MaterialIssue.query.count() + 1
        issue_number = f"{prefix}{str(next_seq).zfill(4)}"
        while MaterialIssue.query.filter_by(issue_number=issue_number).first():
            next_seq += 1
            issue_number = f"{prefix}{str(next_seq).zfill(4)}"

        total_amount = 0.0
        issue_items = []
        transactions = []

        for item_data in items:
            mat_id = item_data.get('material_id')
            qty = int(item_data.get('quantity') or 0)
            if qty <= 0:
                raise ValueError("Issue quantity must be at least 1.")

            material = Material.query.get(mat_id)
            if not material:
                raise ValueError(f"Material ID {mat_id} not found.")

            stock = Stock.query.filter_by(material_id=material.id, store_id=store.id).first()
            avail = stock.quantity if stock else 0
            if avail < qty:
                raise ValueError(f"Insufficient stock for '{material.name}' at {store.name}. Available: {avail}, Requested: {qty}.")

            # Unit price
            unit_price = float(material.unit_price or 0.0)
            total_price = round(unit_price * qty, 2)
            total_amount += total_price

            # Deduct stock from store
            stock.quantity -= qty
            balance_after = stock.quantity

            # Serials handling
            raw_serials = item_data.get('serials') or []
            serials_list = [str(s).strip() for s in raw_serials if str(s).strip()]
            if material.material_type == 'serialized':
                if len(serials_list) != qty:
                    if len(serials_list) == 0:
                        # Auto-pick available serials from this store
                        avail_serials = MaterialSerial.query.filter_by(
                            material_id=material.id, current_store_id=store.id, status='IN_STOCK'
                        ).limit(qty).all()
                        if len(avail_serials) < qty:
                            raise ValueError(f"Only {len(avail_serials)} in-stock serials available for '{material.name}' in {store.name} (needed {qty}).")
                        serials_list = [s.serial_number for s in avail_serials]
                    else:
                        raise ValueError(f"Material '{material.name}' is serialized. Provided {len(serials_list)} serial number(s) for quantity {qty}.")

                # Clean and validate each serial record
                cleaned_serials = []
                for sn in serials_list:
                    clean_sn = str(sn).strip()
                    if not clean_sn:
                        continue
                    ms = MaterialSerial.query.filter_by(material_id=material.id, serial_number=clean_sn).first()
                    if not ms:
                        ms = MaterialSerial.query.filter_by(serial_number=clean_sn).first()
                    if not ms:
                        raise ValueError(f"Serial number '{clean_sn}' does not exist in inventory for '{material.name}'.")
                    if ms.current_store_id != store.id or ms.status != 'IN_STOCK':
                        raise ValueError(f"Serial '{clean_sn}' is not available in stock at {store.name} (status: {ms.status}).")

                    if is_in_bag:
                        ms.status = 'IN_BAG'
                        ms.current_store_id = None
                        ms.current_engineer_id = engineer.id
                        ms.target_type = 'IN_BAG'
                        ms.notes = f"In Engineer Field Bag: {engineer.name} (Daily Handover)"
                        ms.issue_date = now_ist()
                    else:
                        ms.status = 'IN_USE' if (target_type != 'RESELLER' and destination_details) else 'ISSUED'
                        ms.current_store_id = None
                        ms.current_engineer_id = engineer.id
                        ms.target_type = target_type
                        ms.reseller_id = reseller_id
                        ms.reseller_name = reseller_name
                        ms.reseller_customer_name = reseller_customer_name
                        if company_customer_id:
                            try:
                                ms.current_customer_id = int(company_customer_id)
                            except Exception:
                                pass
                        dest_info = f"Reseller: {reseller_name} (Client: {reseller_customer_name})" if target_type == 'RESELLER' else f"{target_display}: {destination_details or 'General'}"
                        ms.notes = f"Dispatched to {engineer.name} for {dest_info}"
                        ms.issue_date = now_ist()
                    cleaned_serials.append(clean_sn)
                serials_list = cleaned_serials

            # Create Issue Item
            issue_item = MaterialIssueItem(
                material_id=material.id,
                material=material,
                quantity=qty,
                unit_price=unit_price,
                total_price=total_price,
                serials_json=json.dumps(serials_list) if serials_list else None
            )
            issue_items.append(issue_item)

            # Stock Transaction
            if is_in_bag:
                tx_type = 'ENGINEER_BAG_OUT'
                ref_type = 'MATERIAL_ISSUE'
                tx_notes = f"Issued to {engineer.name}'s field bag (Daily Float Handover)"
            else:
                tx_type = 'ENGINEER_ISSUE'
                ref_type = 'MATERIAL_ISSUE'
                dest_label = f"Reseller: {reseller_name} (End-Customer: {reseller_customer_name})" if target_type == 'RESELLER' else f"{target_display}: {destination_details or 'General'}"
                tx_notes = f"Stock outward issued to {engineer.name} [{dest_label}]"

            tx = StockTransaction(
                material_id=material.id,
                store_id=store.id,
                engineer_id=engineer.id,
                transaction_type=tx_type,
                quantity=-qty,
                reference_type=ref_type,
                reference_id=issue_number,
                performed_by=user_name,
                balance_after=balance_after,
                notes=tx_notes
            )
            transactions.append(tx)

        # Create MaterialIssue
        notes = issue_data.get('notes') or ''
        issue = MaterialIssue(
            issue_number=issue_number,
            store_id=store.id,
            store=store,
            engineer_id=engineer.id,
            engineer=engineer,
            target_type=target_type,
            company_customer_id=company_customer_id,
            company_customer_name=company_customer_name if not is_in_bag else f"{engineer.name}'s Field Bag",
            reseller_id=reseller_id,
            reseller_name=reseller_name,
            reseller_customer_name=reseller_customer_name,
            total_amount=round(total_amount, 2),
            status='IN_BAG' if is_in_bag else 'ISSUED',
            issued_by=user_name,
            issue_date=now_ist(),
            created_at=now_ist(),
            notes=notes or ('Daily field bag handover (Pending evening reconciliation)' if is_in_bag else ''),
            items=issue_items
        )
        db.session.add(issue)
        for tx in transactions:
            db.session.add(tx)

        db.session.flush()
        log_audit(user_id, user_name, 'ISSUE', 'MATERIAL_ISSUE', issue_number, new_val=issue.to_dict())
        db.session.commit()

        # Trigger WH_BAG_HANDOVER and WH_LOW_STOCK notifications
        try:
            from app.services_notification import dispatch_event_notification
            if is_in_bag and engineer:
                total_hw = sum(it.quantity for it in issue_items if (getattr(it, 'unit', '') or '').lower() == 'pcs' or getattr(getattr(it, 'material', None), 'unit', 'pcs') == 'pcs')
                total_cable = sum(it.quantity for it in issue_items if (getattr(it, 'unit', '') or '').lower() == 'meters' or getattr(getattr(it, 'material', None), 'unit', 'pcs') == 'meters')
                items_summary_str = "\n".join(f"- {it.quantity} {getattr(it, 'unit', 'pcs')} {getattr(it, 'material_name', None) or getattr(getattr(it, 'material', None), 'name', None) or 'Material'}" for it in issue_items[:10])
                bag_context = {
                    "voucher_no": issue.issue_number,
                    "voucher_id": issue.issue_number,
                    "engineer_name": engineer.name,
                    "engineer_phone": engineer.phone or "",
                    "phone": engineer.phone or "",
                    "store_name": store.name if store else "Warehouse",
                    "items_summary": items_summary_str,
                    "total_hardware_pcs": total_hw,
                    "total_fiber_meters": total_cable,
                    "total_items": f"{len(issue_items)} items",
                    "details": items_summary_str
                }
                dispatch_event_notification(
                    "WH_BAG_HANDOVER",
                    context=bag_context,
                    reference_id=issue.issue_number,
                    operator_id=user_id,
                    operator_name=user_name,
                    async_dispatch=True
                )

            # Check low stock threshold for issued materials
            for it in issue_items:
                mat = Material.query.get(it.material_id)
                stk = Stock.query.filter_by(material_id=it.material_id, store_id=store.id).first()
                if mat and stk and stk.quantity <= getattr(mat, 'min_stock_alert', 10):
                    low_context = {
                        "material_name": mat.name,
                        "category": getattr(mat, 'category', None) or "General",
                        "store_name": store.name if store else "Warehouse",
                        "current_qty": stk.quantity,
                        "current_stock": f"{stk.quantity} {mat.unit or 'pcs'}",
                        "min_threshold": getattr(mat, 'min_stock_alert', 10),
                        "unit": mat.unit or "pcs",
                        "details": f"Material '{mat.name}' is running low ({stk.quantity} {mat.unit or 'pcs'} remaining in {store.name if store else 'store'})."
                    }
                    dispatch_event_notification(
                        "WH_LOW_STOCK",
                        context=low_context,
                        reference_id=mat.name,
                        operator_id=user_id,
                        operator_name=user_name,
                        async_dispatch=True
                    )
        except Exception as notify_err:
            logger.warning(f"[Inventory Notification Warning] Issue dispatch notification failed: {notify_err}")

        return issue
    except Exception as e:
        db.session.rollback()
        raise e


def update_material_issue_bag(issue_id, issue_data, user_id=None, user_name="Inventory Manager"):
    """
    Updates an active field bag (MaterialIssue with status 'IN_BAG').
    Rolls back previous stock deductions and serial states, then reapplies
    the updated items, quantities, and serials.
    """
    try:
        issue = MaterialIssue.query.get(issue_id)
        if not issue:
            raise ValueError(f"Issue voucher ID {issue_id} not found.")
        if issue.status != 'IN_BAG':
            raise ValueError(f"Voucher {issue.issue_number} has status '{issue.status}' and cannot be edited. Only active 'IN_BAG' vouchers can be modified.")

        # 1. Rollback previous items from the bag back to warehouse store rack
        old_store_id = issue.store_id
        for old_item in issue.items:
            old_mat = Material.query.get(old_item.material_id)
            if old_mat:
                stk = get_or_create_stock(old_mat.id, old_store_id)
                stk.quantity += old_item.quantity

                if old_mat.material_type == 'serialized':
                    for sn in (old_item.serials or []):
                        ms = MaterialSerial.query.filter_by(material_id=old_mat.id, serial_number=sn).first()
                        if not ms:
                            ms = MaterialSerial.query.filter_by(serial_number=sn).first()
                        if ms:
                            ms.status = 'IN_STOCK'
                            ms.current_store_id = old_store_id
                            ms.current_engineer_id = None
                            ms.target_type = 'CUSTOMER'
                            ms.notes = f"Returned to store rack (Bag {issue.issue_number} edit rollback)"

        # Delete old stock transactions and issue items for this voucher
        StockTransaction.query.filter_by(reference_id=issue.issue_number, reference_type='MATERIAL_ISSUE').delete()
        MaterialIssueItem.query.filter_by(issue_id=issue.id).delete()
        db.session.flush()

        # 2. Apply updated parameters
        store_id = issue_data.get('store_id') or issue.store_id
        store = Store.query.get(store_id)
        if not store:
            raise ValueError(f"Store ID {store_id} not found.")

        engineer_id = issue_data.get('engineer_id') or issue.engineer_id
        engineer = Engineer.query.get(engineer_id)
        if not engineer:
            raise ValueError(f"Engineer ID {engineer_id} not found.")

        new_items = issue_data.get('items') or []
        if not new_items:
            raise ValueError("At least one material item is required in the bag.")

        total_amount = 0.0
        new_issue_items = []
        new_transactions = []

        for item_data in new_items:
            mat_id = item_data.get('material_id')
            qty = int(item_data.get('quantity') or 0)
            if qty <= 0:
                raise ValueError("Item quantity must be at least 1.")

            material = Material.query.get(mat_id)
            if not material:
                raise ValueError(f"Material ID {mat_id} not found.")

            stock = Stock.query.filter_by(material_id=material.id, store_id=store.id).first()
            avail = stock.quantity if stock else 0
            if avail < qty:
                raise ValueError(f"Insufficient stock for '{material.name}' at {store.name}. Available: {avail}, Requested: {qty}.")

            unit_price = float(material.unit_price or 0.0)
            total_price = round(unit_price * qty, 2)
            total_amount += total_price

            stock.quantity -= qty
            balance_after = stock.quantity

            raw_serials = item_data.get('serials') or []
            serials_list = [str(s).strip() for s in raw_serials if str(s).strip()]
            if material.material_type == 'serialized':
                if len(serials_list) != qty:
                    if len(serials_list) == 0:
                        avail_serials = MaterialSerial.query.filter_by(
                            material_id=material.id, current_store_id=store.id, status='IN_STOCK'
                        ).limit(qty).all()
                        if len(avail_serials) < qty:
                            raise ValueError(f"Only {len(avail_serials)} in-stock serials available for '{material.name}' in {store.name} (needed {qty}).")
                        serials_list = [s.serial_number for s in avail_serials]
                    else:
                        raise ValueError(f"Material '{material.name}' is serialized. Provided {len(serials_list)} serial number(s) for quantity {qty}.")

                cleaned_serials = []
                for sn in serials_list:
                    clean_sn = str(sn).strip()
                    if not clean_sn:
                        continue
                    ms = MaterialSerial.query.filter_by(material_id=material.id, serial_number=clean_sn).first()
                    if not ms:
                        ms = MaterialSerial.query.filter_by(serial_number=clean_sn).first()
                    if not ms:
                        raise ValueError(f"Serial number '{clean_sn}' does not exist in inventory for '{material.name}'.")
                    if ms.current_store_id != store.id or ms.status != 'IN_STOCK':
                        raise ValueError(f"Serial '{clean_sn}' is not available in stock at {store.name} (status: {ms.status}).")

                    ms.status = 'IN_BAG'
                    ms.current_store_id = None
                    ms.current_engineer_id = engineer.id
                    ms.target_type = 'IN_BAG'
                    ms.notes = f"In Engineer Field Bag: {engineer.name} (Daily Handover)"
                    ms.issue_date = now_ist()
                    cleaned_serials.append(clean_sn)
                serials_list = cleaned_serials

            issue_item = MaterialIssueItem(
                material_id=material.id,
                material=material,
                quantity=qty,
                unit_price=unit_price,
                total_price=total_price,
                serials_json=json.dumps(serials_list) if serials_list else None
            )
            new_issue_items.append(issue_item)

            tx = StockTransaction(
                material_id=material.id,
                store_id=store.id,
                engineer_id=engineer.id,
                transaction_type='ENGINEER_BAG_OUT',
                quantity=-qty,
                reference_type='MATERIAL_ISSUE',
                reference_id=issue.issue_number,
                performed_by=user_name,
                balance_after=balance_after,
                notes=f"Issued to {engineer.name}'s field bag (Daily Float Handover - Updated)"
            )
            new_transactions.append(tx)

        # 3. Update issue record
        issue.store_id = store.id
        issue.engineer_id = engineer.id
        issue.company_customer_name = f"{engineer.name}'s Field Bag"
        issue.total_amount = round(total_amount, 2)
        if 'notes' in issue_data:
            issue.notes = (issue_data.get('notes') or '').strip()
        issue.items = new_issue_items

        for tx in new_transactions:
            db.session.add(tx)

        log_audit(
            user_id, user_name, 'UPDATE', 'MATERIAL_ISSUE_BAG', issue.issue_number,
            new_val={'items_count': len(new_issue_items), 'total_amount': issue.total_amount}
        )
        db.session.commit()
        return issue
    except Exception as e:
        db.session.rollback()
        raise e


def settle_engineer_bag(issue_id, settlement_data, user_id=None, user_name="Inventory Manager"):
    """
    Reconciles/settles an issue voucher that was created as 'IN_BAG' or 'PARTIALLY_SETTLED'.
    Supports 3-way multi-session incremental settlement:
    1. USED: Dispatched outward to POP Location or Reseller (CUSTOMER_DISPATCH, serial -> IN_USE).
    2. RETURN_TO_SHELF: Physically returned to warehouse store rack (BAG_RETURN_RESTOCK, serial -> IN_STOCK).
    3. KEEP_IN_BAG: Retained in field bag with engineer (shelf stock stays deducted, serial stays IN_BAG).

    If any materials are retained in the bag, the voucher status becomes 'PARTIALLY_SETTLED'
    and remains open in the Active Field Bags list with the remaining float.
    When 0 materials are retained, the voucher is finalized to 'ISSUED' (or 'CANCELLED' if 0 lifetime consumption).
    """
    try:
        issue = MaterialIssue.query.get(issue_id)
        if not issue:
            raise ValueError(f"Issue voucher ID {issue_id} not found.")
        if issue.status not in ['IN_BAG', 'PARTIALLY_SETTLED']:
            raise ValueError(f"Voucher {issue.issue_number} has status '{issue.status}' and cannot be reconciled. Only 'IN_BAG' or 'PARTIALLY_SETTLED' vouchers can be settled.")

        store = Store.query.get(issue.store_id)
        engineer = Engineer.query.get(issue.engineer_id)

        settlements = settlement_data.get('settlements') or []
        notes = (settlement_data.get('notes') or '').strip()

        # Build lookup maps
        serial_settle_map = {}
        item_settle_map = {}

        for s in settlements:
            sn = (s.get('serial_number') or '').strip()
            if sn:
                serial_settle_map[sn] = s
            item_id = s.get('item_id')
            if item_id:
                item_settle_map[int(item_id)] = s

        # Load existing settlement history
        history = []
        if getattr(issue, 'settlement_history_json', None):
            try:
                history = json.loads(issue.settlement_history_json)
            except Exception:
                history = []
        session_number = len(history) + 1

        session_used_items = []
        session_returned_items = []
        session_retained_items = []
        session_used_amount = 0.0
        session_used_count = 0
        session_returned_count = 0
        session_retained_count = 0
        used_items_summary = []
        returned_items_summary = []
        retained_items_summary = []
        destinations = []

        # Process each current item in the bag voucher
        for item in list(issue.items):
            material = Material.query.get(item.material_id)
            if not material:
                continue

            unit_price = float(item.unit_price or material.unit_price or 0.0)

            if material.material_type == 'serialized':
                item_serials = item.serials or []
                retained_serials = []
                used_serials = []
                returned_serials = []

                for sn in item_serials:
                    s_info = serial_settle_map.get(sn, {})
                    action = (s_info.get('action') or 'KEEP_IN_BAG').strip().upper()

                    ms = MaterialSerial.query.filter_by(material_id=material.id, serial_number=sn).first()
                    if not ms:
                        ms = MaterialSerial.query.filter_by(serial_number=sn).first()

                    if action == 'USED':
                        session_used_count += 1
                        used_serials.append(sn)
                        session_used_amount += unit_price

                        target_type = (s_info.get('target_type') or 'POP_LOCATION').strip().upper()
                        dest_details = (s_info.get('destination_details') or '').strip()
                        c_id = s_info.get('company_customer_id')
                        r_id = s_info.get('reseller_id')
                        r_name = (s_info.get('reseller_name') or '').strip()
                        r_cust_name = (s_info.get('reseller_customer_name') or '').strip()

                        if r_id and not r_name:
                            try:
                                from app.models_finance import Operator
                                op = Operator.query.get(int(r_id))
                                if op:
                                    r_name = op.name
                            except Exception:
                                pass

                        dest_label = f"Reseller: {r_name} ({r_cust_name})" if target_type == 'RESELLER' else (f"POP: {dest_details}" if dest_details else 'POP Location')
                        if dest_label and dest_label not in destinations:
                            destinations.append(dest_label)

                        if ms:
                            ms.status = 'IN_USE'
                            ms.current_store_id = None
                            ms.current_engineer_id = engineer.id if engineer else None
                            ms.target_type = target_type
                            ms.reseller_id = r_id
                            ms.reseller_name = r_name
                            ms.reseller_customer_name = r_cust_name
                            if c_id:
                                try:
                                    ms.current_customer_id = int(c_id)
                                except Exception:
                                    pass
                            ms.consumption_date = now_ist()
                            ms.notes = f"Issued from bag by {engineer.name if engineer else 'Staff'}: {dest_label}"

                        # Stock transaction for used item
                        tx = StockTransaction(
                            material_id=material.id,
                            store_id=issue.store_id,
                            engineer_id=engineer.id if engineer else None,
                            transaction_type='CUSTOMER_DISPATCH',
                            quantity=-1,
                            reference_type='MATERIAL_ISSUE',
                            reference_id=issue.issue_number,
                            serial_number=sn,
                            performed_by=user_name,
                            notes=f"Installed from field bag [{dest_label}]"
                        )
                        db.session.add(tx)
                        used_items_summary.append(f"{material.name} ({sn}): {dest_label}")

                        session_used_items.append({
                            'material_id': material.id,
                            'material_name': material.name,
                            'serial_number': sn,
                            'unit_price': unit_price,
                            'quantity': 1,
                            'target_type': target_type,
                            'destination_details': dest_details,
                            'reseller_id': r_id,
                            'reseller_name': r_name,
                            'reseller_customer_name': r_cust_name
                        })

                    elif action in ['RETURN_TO_SHELF', 'RETURN', 'UNUSED']:
                        # Restock to warehouse shelf
                        session_returned_count += 1
                        returned_serials.append(sn)
                        stk = get_or_create_stock(material.id, issue.store_id)
                        stk.quantity += 1
                        balance_after = stk.quantity

                        if ms:
                            ms.status = 'IN_STOCK'
                            ms.current_store_id = issue.store_id
                            ms.current_engineer_id = None
                            ms.target_type = 'CUSTOMER'
                            ms.return_date = now_ist()
                            ms.notes = f"Returned to store rack from {engineer.name if engineer else 'Staff'}'s bag"

                        tx = StockTransaction(
                            material_id=material.id,
                            store_id=issue.store_id,
                            engineer_id=engineer.id if engineer else None,
                            transaction_type='BAG_RETURN_RESTOCK',
                            quantity=1,
                            reference_type='MATERIAL_ISSUE',
                            reference_id=issue.issue_number,
                            serial_number=sn,
                            performed_by=user_name,
                            balance_after=balance_after,
                            notes=f"Returned unused from {engineer.name if engineer else 'Staff'}'s bag to store rack"
                        )
                        db.session.add(tx)

                        session_returned_items.append({
                            'material_id': material.id,
                            'material_name': material.name,
                            'serial_number': sn,
                            'unit_price': unit_price,
                            'quantity': 1
                        })
                        returned_items_summary.append(f"{material.name} ({sn})")

                    else:
                        # KEEP_IN_BAG (Retained with engineer)
                        session_retained_count += 1
                        retained_serials.append(sn)

                        if ms:
                            ms.status = 'IN_BAG'
                            ms.current_store_id = None
                            ms.current_engineer_id = engineer.id if engineer else None
                            ms.target_type = 'IN_BAG'

                        session_retained_items.append({
                            'material_id': material.id,
                            'material_name': material.name,
                            'serial_number': sn,
                            'unit_price': unit_price,
                            'quantity': 1
                        })
                        retained_items_summary.append(f"{material.name} ({sn})")

                # Update current item in bag voucher to reflect remaining retained serials
                item.quantity = len(retained_serials)
                item.total_price = round(unit_price * len(retained_serials), 2)
                item.serials_json = json.dumps(retained_serials)

            else:
                # Consumable / Bulk item (e.g. drop cable meters, patch cords pcs)
                s_info = item_settle_map.get(item.id, {})
                allocations = s_info.get('allocations') or s_info.get('splits') or []

                if not allocations and ('used_qty' in s_info or 'unused_qty' in s_info):
                    u_qty = int(s_info.get('used_qty') or 0)
                    if u_qty > 0:
                        allocations = [{
                            'qty': u_qty,
                            'target_type': s_info.get('target_type') or 'POP_LOCATION',
                            'destination_details': s_info.get('destination_details') or '',
                            'reseller_id': s_info.get('reseller_id'),
                            'reseller_name': s_info.get('reseller_name'),
                            'reseller_customer_name': s_info.get('reseller_customer_name')
                        }]

                total_used_qty = sum(int(a.get('qty') or a.get('used_qty') or 0) for a in allocations)
                if total_used_qty > item.quantity:
                    total_used_qty = item.quantity

                # Check explicit return_qty and retained_qty
                if 'return_qty' in s_info or 'retained_qty' in s_info:
                    return_qty = int(s_info.get('return_qty') or 0)
                    retained_qty = int(s_info.get('retained_qty') or 0)
                    rem = max(0, item.quantity - total_used_qty)
                    if return_qty + retained_qty != rem:
                        if return_qty > rem:
                            return_qty = rem
                            retained_qty = 0
                        else:
                            retained_qty = rem - return_qty
                else:
                    # Legacy fallback
                    rem = max(0, item.quantity - total_used_qty)
                    if s_info.get('keep_all_in_bag'):
                        retained_qty = rem
                        return_qty = 0
                    else:
                        return_qty = int(s_info.get('unused_qty') if 'unused_qty' in s_info else rem)
                        retained_qty = max(0, rem - return_qty)

                # 1. Restock returned portion to store shelf
                if return_qty > 0:
                    session_returned_count += return_qty
                    stk = get_or_create_stock(material.id, issue.store_id)
                    stk.quantity += return_qty
                    balance_after = stk.quantity

                    tx = StockTransaction(
                        material_id=material.id,
                        store_id=issue.store_id,
                        engineer_id=engineer.id if engineer else None,
                        transaction_type='BAG_RETURN_RESTOCK',
                        quantity=return_qty,
                        reference_type='MATERIAL_ISSUE',
                        reference_id=issue.issue_number,
                        performed_by=user_name,
                        balance_after=balance_after,
                        notes=f"Returned unused {return_qty} {material.unit or 'pcs'} from {engineer.name if engineer else 'Staff'}'s bag to store rack"
                    )
                    db.session.add(tx)

                    session_returned_items.append({
                        'material_id': material.id,
                        'material_name': material.name,
                        'unit': material.unit or 'pcs',
                        'quantity': return_qty,
                        'unit_price': unit_price
                    })
                    returned_items_summary.append(f"{material.name} x{return_qty} {material.unit or 'pcs'}")

                # 2. Record dispatches for each allocation
                for alloc in allocations:
                    alloc_qty = int(alloc.get('qty') or alloc.get('used_qty') or 0)
                    if alloc_qty <= 0:
                        continue

                    session_used_count += alloc_qty
                    line_amount = round(unit_price * alloc_qty, 2)
                    session_used_amount += line_amount

                    c_target = (alloc.get('target_type') or 'POP_LOCATION').strip().upper()
                    c_dest = (alloc.get('destination_details') or '').strip()
                    c_reseller_id = alloc.get('reseller_id')
                    c_reseller_name = (alloc.get('reseller_name') or '').strip()
                    c_cust = (alloc.get('reseller_customer_name') or '').strip()

                    if c_reseller_id and not c_reseller_name:
                        try:
                            from app.models_finance import Operator
                            op = Operator.query.get(int(c_reseller_id))
                            if op:
                                c_reseller_name = op.name
                        except Exception:
                            pass

                    desc_label = f"Reseller: {c_reseller_name}{f' ({c_cust})' if c_cust else ''}" if c_target == 'RESELLER' else (f"POP: {c_dest}" if c_dest else "POP Location")
                    if desc_label and desc_label not in destinations:
                        destinations.append(desc_label)

                    tx_used = StockTransaction(
                        material_id=material.id,
                        store_id=issue.store_id,
                        engineer_id=engineer.id if engineer else None,
                        transaction_type='CUSTOMER_DISPATCH',
                        quantity=-alloc_qty,
                        reference_type='MATERIAL_ISSUE',
                        reference_id=issue.issue_number,
                        performed_by=user_name,
                        notes=f"Used {alloc_qty} {material.unit or 'pcs'} from bag [{desc_label}]"
                    )
                    db.session.add(tx_used)
                    used_items_summary.append(f"{material.name} x{alloc_qty} {material.unit or 'pcs'}: {desc_label}")

                    session_used_items.append({
                        'material_id': material.id,
                        'material_name': material.name,
                        'unit': material.unit or 'pcs',
                        'quantity': alloc_qty,
                        'unit_price': unit_price,
                        'target_type': c_target,
                        'destination_details': c_dest,
                        'reseller_id': c_reseller_id,
                        'reseller_name': c_reseller_name,
                        'reseller_customer_name': c_cust
                    })

                # 3. Retained portion in bag
                if retained_qty > 0:
                    session_retained_count += retained_qty
                    session_retained_items.append({
                        'material_id': material.id,
                        'material_name': material.name,
                        'unit': material.unit or 'pcs',
                        'quantity': retained_qty,
                        'unit_price': unit_price
                    })
                    retained_items_summary.append(f"{material.name} x{retained_qty} {material.unit or 'pcs'}")

                item.quantity = retained_qty
                item.total_price = round(unit_price * retained_qty, 2)

        # Record structured session history entry
        reconcile_time = now_ist().strftime('%d/%m/%Y %I:%M %p')
        session_entry = {
            'session': session_number,
            'settled_at': now_ist().isoformat(),
            'settled_at_display': reconcile_time,
            'settled_by': user_name,
            'used_count': session_used_count,
            'returned_count': session_returned_count,
            'retained_count': session_retained_count,
            'used_amount': round(session_used_amount, 2),
            'used_items': session_used_items,
            'returned_items': session_returned_items,
            'retained_items': session_retained_items,
            'notes': notes
        }
        history.append(session_entry)
        issue.settlement_history_json = json.dumps(history)

        # Lifecycle Status & Items Reconstitution
        if session_retained_count > 0:
            # Voucher stays active with status PARTIALLY_SETTLED
            issue.status = 'PARTIALLY_SETTLED'

            # Remove line items whose quantity reached 0 in this bag
            for it in list(issue.items):
                if (it.quantity or 0) <= 0:
                    db.session.delete(it)

            # Total amount equals current remaining float in field bag
            db.session.flush()
            remaining_float = sum(float(it.total_price or 0.0) for it in issue.items if (it.quantity or 0) > 0)
            issue.total_amount = round(remaining_float, 2)

            session_note = f"Session #{session_number} ({reconcile_time}): {session_used_count} used, {session_returned_count} returned to shelf, {session_retained_count} kept in bag."
            issue.notes = f"{issue.notes or ''} [{session_note}] {notes}".strip()

        else:
            # Bag is completely settled across all sessions!
            total_lifetime_used_count = sum(s.get('used_count', 0) for s in history)
            total_lifetime_used_amount = sum(s.get('used_amount', 0.0) for s in history)
            total_lifetime_returned_count = sum(s.get('returned_count', 0) for s in history)

            if total_lifetime_used_count == 0:
                issue.status = 'CANCELLED'
                issue.total_amount = 0.0
                issue.notes = f"All items ({total_lifetime_returned_count}) returned unused to store rack across {session_number} session(s). Zero outward consumption. {notes}".strip()
                for it in list(issue.items):
                    db.session.delete(it)
            else:
                issue.status = 'ISSUED'
                issue.total_amount = round(total_lifetime_used_amount, 2)

                # Reconstitute issue.items with consolidated outward dispatches from all sessions
                for it in list(issue.items):
                    db.session.delete(it)
                db.session.flush()

                used_by_material = {}
                for sess in history:
                    for u in sess.get('used_items', []):
                        m_id = u.get('material_id')
                        if not m_id:
                            continue
                        if m_id not in used_by_material:
                            used_by_material[m_id] = {
                                'quantity': 0,
                                'unit_price': float(u.get('unit_price') or 0.0),
                                'serials': []
                            }
                        used_by_material[m_id]['quantity'] += int(u.get('quantity') or 1)
                        if u.get('serial_number'):
                            used_by_material[m_id]['serials'].append(u.get('serial_number'))

                for m_id, m_info in used_by_material.items():
                    reconstituted_item = MaterialIssueItem(
                        issue_id=issue.id,
                        material_id=m_id,
                        quantity=m_info['quantity'],
                        unit_price=m_info['unit_price'],
                        total_price=round(m_info['quantity'] * m_info['unit_price'], 2),
                        serials_json=json.dumps(m_info['serials']) if m_info['serials'] else None
                    )
                    db.session.add(reconstituted_item)

                # Set reseller / destination summary
                all_reseller_allocs = [
                    u for sess in history for u in sess.get('used_items', []) if u.get('target_type') == 'RESELLER'
                ]
                if all_reseller_allocs:
                    issue.target_type = 'RESELLER'
                    r0 = all_reseller_allocs[0]
                    if r0.get('reseller_id'):
                        issue.reseller_id = int(r0.get('reseller_id'))
                    issue.reseller_name = (r0.get('reseller_name') or '').strip()
                    issue.reseller_customer_name = (r0.get('reseller_customer_name') or '').strip()
                else:
                    issue.target_type = 'POP_LOCATION'
                    pop_allocs = [
                        u for sess in history for u in sess.get('used_items', []) if u.get('destination_details')
                    ]
                    if pop_allocs:
                        issue.company_customer_name = pop_allocs[0].get('destination_details')

                summary_str = "; ".join(used_items_summary[:3])
                if len(used_items_summary) > 3:
                    summary_str += f" (+{len(used_items_summary)-3} more)"
                issue.company_customer_name = summary_str or issue.company_customer_name
                settle_note = f"Fully settled on {reconcile_time} across {session_number} session(s): {total_lifetime_used_count} used outward, {total_lifetime_returned_count} returned to shelf."
                issue.notes = f"{issue.notes or ''} [{settle_note}] {notes}".strip()

        log_audit(
            user_id, user_name, 'SETTLE', 'MATERIAL_ISSUE_BAG', issue.issue_number,
            new_val={
                'status': issue.status,
                'session': session_number,
                'used_count': session_used_count,
                'returned_count': session_returned_count,
                'retained_count': session_retained_count,
                'total_amount': issue.total_amount
            }
        )
        db.session.commit()

        # Trigger WH_BAG_SETTLEMENT notification
        try:
            from app.services_notification import dispatch_event_notification
            used_summary_str = ", ".join(used_items_summary) if used_items_summary else "None (0 items)"
            returned_summary_str = ", ".join(returned_items_summary) if returned_items_summary else "None (0 items)"
            retained_summary_str = ", ".join(retained_items_summary) if retained_items_summary else "0 items (Empty Float)"
            destination_str = ", ".join(destinations) if destinations else (getattr(issue, 'target_details', None) or getattr(issue, 'reseller_name', None) or getattr(issue, 'company_customer_name', None) or getattr(issue, 'target_type', None) or 'Field Operations')

            settle_context = {
                "voucher_no": issue.issue_number,
                "voucher_id": issue.issue_number,
                "engineer_name": engineer.name if engineer else "Field Engineer",
                "destination": destination_str,
                "settlement_status": issue.status,
                "status": issue.status,
                "session": f"Session #{session_number}",
                "used_summary": used_summary_str,
                "returned_summary": returned_summary_str,
                "remaining_summary": retained_summary_str,
                "used_count": f"{session_used_count} items",
                "returned_count": f"{session_returned_count} items",
                "retained_count": f"{session_retained_count} items",
                "operator_name": user_name,
                "phone": engineer.phone if engineer else "",
                "details": f"Session #{session_number}: {session_used_count} outward to POP/Reseller, {session_returned_count} returned to store shelf, {session_retained_count} kept in bag."
            }
            dispatch_event_notification(
                "WH_BAG_SETTLEMENT",
                context=settle_context,
                reference_id=issue.issue_number,
                operator_id=user_id,
                operator_name=user_name,
                async_dispatch=True
            )
        except Exception as notify_err:
            logger.warning(f"[Inventory Notification Warning] WH_BAG_SETTLEMENT notification failed: {notify_err}")

        return issue
    except Exception as e:
        db.session.rollback()
        raise e


# --- Barcode Tag Manager Services ---
_barcode_tags_schema_ensured = False

def ensure_barcode_tags_schema():
    """Ensure barcode_batches and barcode_tags tables exist in SQLite and PostgreSQL once per worker process."""
    global _barcode_tags_schema_ensured
    if _barcode_tags_schema_ensured:
        return
    try:
        BarcodeBatch.__table__.create(db.engine, checkfirst=True)
        BarcodeTag.__table__.create(db.engine, checkfirst=True)
        _barcode_tags_schema_ensured = True
    except Exception:
        pass

def generate_unique_barcode_batch_number():
    """Generate sequential unique batch number: BT-YYYYMMDD-001"""
    import re
    t_str = today_ist().strftime('%Y%m%d')
    prefix = f"BT-{t_str}"
    last_batch = BarcodeBatch.query.filter(BarcodeBatch.batch_number.like(f"{prefix}-%")).order_by(BarcodeBatch.id.desc()).first()
    seq = 1
    if last_batch and last_batch.batch_number:
        m = re.search(r'-(\d+)$', last_batch.batch_number)
        if m:
            seq = int(m.group(1)) + 1
    return f"{prefix}-{seq:03d}"

def create_barcode_batch(material_id, quantity, store_id=None, notes=None, user_id=None, user_name='System'):
    """
    Generate a new batch of pre-printed barcode tags with sequential unique serial numbers.
    Tags start with status='PENDING' (RED).
    """
    ensure_barcode_tags_schema()
    material = Material.query.get(material_id)
    if not material:
        raise ValueError(f"Material ID {material_id} not found.")

    unit_str = (material.unit or '').lower().strip()
    if unit_str in ['meter', 'meters', 'mtr', 'mtrs', 'm']:
        raise ValueError("Barcode asset tags can only be generated for discrete hardware (pcs), not bulk fiber cable (meters).")

    if material.material_type != 'serialized':
        raise ValueError(f"Material '{material.name}' is classified as consumable. Barcode asset tags require serialized material type.")

    try:
        qty = int(quantity)
        if qty <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("Batch quantity must be a positive integer.")

    if qty > 500:
        raise ValueError("Maximum 500 barcode tags can be generated in a single batch.")

    if store_id:
        store = Store.query.get(store_id)
        if not store:
            raise ValueError(f"Store ID {store_id} not found.")

    batch_num = generate_unique_barcode_batch_number()
    serials = generate_unique_serials_for_material(material, qty)

    batch = BarcodeBatch(
        batch_number=batch_num,
        material_id=material.id,
        store_id=store_id,
        total_quantity=qty,
        used_count=0,
        void_count=0,
        created_by=user_name,
        notes=notes,
        created_at=now_ist()
    )
    db.session.add(batch)
    db.session.flush()

    for sn in serials:
        tag = BarcodeTag(
            batch_id=batch.id,
            tag_number=sn,
            material_id=material.id,
            status='PENDING',
            print_count=1,
            last_printed_at=now_ist(),
            created_at=now_ist()
        )
        db.session.add(tag)

    log_audit(
        user_id=user_id,
        user_name=user_name,
        action='CREATE',
        module='BarcodeTagManager',
        record_id=batch.id,
        new_val={'batch_number': batch_num, 'material': material.name, 'quantity': qty}
    )
    db.session.commit()
    return batch

def void_barcode_tag(tag_id, reason=None, user_id=None, user_name='System'):
    """Mark a barcode tag as VOIDED (damaged, lost, ruined sticker)."""
    ensure_barcode_tags_schema()
    tag = BarcodeTag.query.get(tag_id)
    if not tag:
        raise ValueError(f"Barcode tag ID {tag_id} not found.")

    if tag.status == 'INWARDED':
        raise ValueError(f"Cannot void tag '{tag.tag_number}': It has already been inwarded to inventory in GRN {tag.grn_number or ''}.")

    tag.status = 'VOIDED'
    if reason:
        tag.notes = reason
    tag.updated_at = now_ist()

    batch = tag.batch
    if batch:
        batch.void_count = BarcodeTag.query.filter_by(batch_id=batch.id, status='VOIDED').count()
        batch.used_count = BarcodeTag.query.filter_by(batch_id=batch.id, status='INWARDED').count()

    log_audit(
        user_id=user_id,
        user_name=user_name,
        action='VOID',
        module='BarcodeTagManager',
        record_id=tag.id,
        new_val={'tag_number': tag.tag_number, 'reason': reason}
    )
    db.session.commit()
    return tag

def reactivate_barcode_tag(tag_id, user_id=None, user_name='System'):
    """Reactivate a voided tag back to PENDING."""
    ensure_barcode_tags_schema()
    tag = BarcodeTag.query.get(tag_id)
    if not tag:
        raise ValueError(f"Barcode tag ID {tag_id} not found.")

    if tag.status != 'VOIDED':
        raise ValueError(f"Only VOIDED tags can be reactivated (current status: {tag.status}).")

    tag.status = 'PENDING'
    tag.updated_at = now_ist()

    batch = tag.batch
    if batch:
        batch.void_count = BarcodeTag.query.filter_by(batch_id=batch.id, status='VOIDED').count()
        batch.used_count = BarcodeTag.query.filter_by(batch_id=batch.id, status='INWARDED').count()

    log_audit(
        user_id=user_id,
        user_name=user_name,
        action='REACTIVATE',
        module='BarcodeTagManager',
        record_id=tag.id,
        new_val={'tag_number': tag.tag_number}
    )
    db.session.commit()
    return tag

def record_reprint_barcode_tags(batch_id, tag_ids=None):
    """Update print counter and last printed timestamp for reprinted tags."""
    ensure_barcode_tags_schema()
    query = BarcodeTag.query.filter_by(batch_id=batch_id)
    if tag_ids:
        query = query.filter(BarcodeTag.id.in_(tag_ids))
    tags = query.all()
    t = now_ist()
    for tag in tags:
        tag.print_count = (tag.print_count or 1) + 1
        tag.last_printed_at = t
    db.session.commit()
    return len(tags)

def delete_barcode_batch(batch_id, user_id=None, user_name='System'):
    """Cancel / Delete a barcode batch. Fails if any tags have already been inwarded to inventory."""
    ensure_barcode_tags_schema()
    batch = BarcodeBatch.query.get(batch_id)
    if not batch:
        raise ValueError(f"Barcode batch ID {batch_id} not found.")

    inwarded_count = BarcodeTag.query.filter_by(batch_id=batch.id, status='INWARDED').count()
    if inwarded_count > 0:
        raise ValueError(f"Cannot delete batch '{batch.batch_number}': {inwarded_count} tags have already been received into inventory. Void remaining tags instead.")

    batch_num = batch.batch_number
    db.session.delete(batch)
    log_audit(
        user_id=user_id,
        user_name=user_name,
        action='DELETE',
        module='BarcodeTagManager',
        record_id=batch_id,
        old_val={'batch_number': batch_num}
    )
    db.session.commit()
    return True

def reconcile_barcode_tags_with_inventory():
    """
    Live Reconciliation Engine for Barcode Asset Tags:
    Scans all PENDING barcode tags and matches them against existing inwarded
    MaterialSerial records (using case-insensitive comparison).
    If a tag has been received into inventory (via GRN, legacy return, or manual inward):
    1. Updates tag status to 'INWARDED'
    2. Links grn_id and grn_number from the serial or GRN
    3. Sets inward_at and inward_by
    4. Harmonizes MaterialSerial.serial_number to canonical tag casing
    5. Re-calculates used_count and void_count on all affected BarcodeBatches
    """
    ensure_barcode_tags_schema()
    try:
        pending_tags = BarcodeTag.query.filter_by(status='PENDING').all()
        reconciled_count = 0
        affected_batch_ids = set()

        for tag in pending_tags:
            tag_num_upper = (tag.tag_number or '').strip().upper()
            if not tag_num_upper:
                continue

            ms = MaterialSerial.query.filter(
                db.func.upper(MaterialSerial.serial_number) == tag_num_upper
            ).first()

            if ms:
                tag.status = 'INWARDED'
                tag.inward_at = ms.received_date or now_ist()
                tag.inward_by = tag.inward_by or 'Reconciliation Engine'

                if ms.grn_id:
                    tag.grn_id = ms.grn_id
                    if ms.grn:
                        tag.grn_number = ms.grn.grn_number
                    else:
                        g = GRN.query.get(ms.grn_id)
                        if g:
                            tag.grn_number = g.grn_number

                # Harmonize casing so MaterialSerial matches the canonical BarcodeTag number
                if ms.serial_number != tag.tag_number:
                    ms.serial_number = tag.tag_number

                affected_batch_ids.add(tag.batch_id)
                reconciled_count += 1

        # Also self-heal used_count and void_count across all batches to ensure 100% ground truth
        all_batches = BarcodeBatch.query.all()
        batches_updated_set = set(affected_batch_ids)
        for b in all_batches:
            actual_used = BarcodeTag.query.filter_by(batch_id=b.id, status='INWARDED').count()
            actual_void = BarcodeTag.query.filter_by(batch_id=b.id, status='VOIDED').count()
            if b.used_count != actual_used or b.void_count != actual_void:
                b.used_count = actual_used
                b.void_count = actual_void
                batches_updated_set.add(b.id)

        if batches_updated_set:
            db.session.commit()

        return {'reconciled_count': reconciled_count, 'batches_updated': len(batches_updated_set)}
    except Exception as e:
        logger.error(f"[Barcode Reconciliation Error] Failed to reconcile barcode tags: {e}", exc_info=True)
        db.session.rollback()
        return {'reconciled_count': 0, 'batches_updated': 0, 'error': str(e)}




