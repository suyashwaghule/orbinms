from flask import Blueprint, jsonify, request, abort, send_file
import io
from werkzeug.exceptions import NotFound, HTTPException
from app import db
from app.models_inventory import (
    Material, MaterialCategory, InventoryVendor, Store, Stock, MaterialSerial,
    PurchaseOrder, PurchaseOrderItem, GRN, GRNItem, Requisition, RequisitionItem,
    StockTransfer, StockTransferItem, FaultyMaterial, MaterialReturn, StockAdjustment, StockTransaction, AuditLog,
    InventoryItem, Engineer, MaterialIssue, MaterialIssueItem,
    BarcodeBatch, BarcodeTag
)
from app.models import User, Customer
from app.models_finance import Operator, CompanyCustomer
from app.services_inventory import (
    ensure_materials_schema,
    ensure_grn_schema, process_grn_receipt, update_grn_receipt, delete_grn_receipt, process_stock_transfer, reverse_and_delete_stock_transfer, process_stock_adjustment, log_audit,
    process_customer_dispatch, process_customer_return, process_material_return, update_material_return, delete_material_return, get_or_create_stock,
    generate_unique_serials_for_material, process_material_issue, update_material_issue_bag, cancel_material_issue, settle_engineer_bag, ensure_material_returns_schema,
    ensure_faulty_materials_schema, ensure_barcode_tags_schema, create_barcode_batch, void_barcode_tag, reactivate_barcode_tag,
    record_reprint_barcode_tags, delete_barcode_batch, reconcile_barcode_tags_with_inventory
)
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.routes.auth_utils import enforce_store_access, get_current_authenticated_user, permission_required
from datetime import datetime, date, timedelta
from app.utils_time import now_ist, today_ist, format_iso_ist, generate_ist_timestamp
import json
import logging

logger = logging.getLogger(__name__)

inventory_bp = Blueprint('inventory', __name__)

# --- Stats & KPI ---
@inventory_bp.route('/stats', methods=['GET'])
@inventory_bp.route('/analytics/dashboard', methods=['GET'])
@jwt_required()
def get_stats():
    materials = Material.query.all()
    # Separate hardware discrete units (pcs) from linear optical fiber cable (meters)
    total_hardware_pcs = sum(
        m.total_quantity for m in materials
        if (m.unit or 'pcs').strip().lower() != 'meters'
    )
    total_fiber_meters = sum(
        m.total_quantity for m in materials
        if (m.unit or 'pcs').strip().lower() == 'meters'
    )
    total_fiber_km = round(total_fiber_meters / 1000.0, 2)
    total_skus = len(materials)

    low_stock_count = sum(1 for m in materials if m.total_quantity > 0 and m.total_quantity <= m.reorder_point)
    out_of_stock_count = sum(1 for m in materials if m.total_quantity == 0)

    pending_requests = 0
    pending_returns = 0
    faulty_count = FaultyMaterial.query.filter(FaultyMaterial.status != 'RESOLVED').count()

    today_start = datetime.combine(today_ist(), datetime.min.time())
    todays_movements = StockTransaction.query.filter(StockTransaction.created_at >= today_start).count()

    # Category-wise metrics
    categories = {}
    for m in materials:
        cat_name = m.category_rel.name if m.category_rel else (m.category_name or 'General')
        if cat_name not in categories:
            categories[cat_name] = {'count': 0, 'value': 0.0}
        categories[cat_name]['count'] += m.total_quantity
        categories[cat_name]['value'] += (m.total_quantity * m.unit_price)

    chart_data = {
        'labels': list(categories.keys()),
        'quantity': [d['count'] for d in categories.values()],
        'value': [round(d['value'], 2) for d in categories.values()]
    }

    return jsonify({
        'kpi': {
            'total_stock': total_hardware_pcs, # strictly discrete hardware units (pcs)
            'total_hardware_pcs': total_hardware_pcs,
            'total_fiber_meters': round(total_fiber_meters, 2),
            'total_fiber_km': total_fiber_km,
            'total_skus': total_skus,
            'low_stock': low_stock_count,
            'out_of_stock': out_of_stock_count,
            'pending_requests': pending_requests,
            'pending_returns': pending_returns,
            'faulty_count': faulty_count,
            'todays_movements': todays_movements
        },
        'chart_data': chart_data
    })

# --- Notifications ---
@inventory_bp.route('/notifications', methods=['GET'])
@jwt_required()
def get_notifications():
    low_stock_items = Material.query.all()
    notifications = []
    for m in low_stock_items:
        if m.total_quantity == 0:
            notifications.append({'id': f"out-{m.id}", 'type': 'danger', 'title': 'Out of Stock Alert', 'message': f"Material '{m.name}' is completely out of stock.", 'time': 'Just now'})
        elif m.total_quantity <= m.reorder_point:
            notifications.append({'id': f"low-{m.id}", 'type': 'warning', 'title': 'Reorder Point Alert', 'message': f"Material '{m.name}' stock ({m.total_quantity} {m.unit}) is at or below dynamic reorder threshold ({m.reorder_point} {m.unit}).", 'time': 'Just now'})

    return jsonify(notifications)

# --- 1. Material Categories ---
@inventory_bp.route('/categories', methods=['GET'])
@jwt_required()
def get_categories():
    cats = MaterialCategory.query.order_by(MaterialCategory.name.asc()).all()
    return jsonify([c.to_dict() for c in cats])

@inventory_bp.route('/categories', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_category():
    data = request.json or {}
    name = (data.get('name') or '').strip()
    code = (data.get('code') or '').strip().upper()
    if not code:
        import re, uuid
        clean_name = re.sub(r'[^A-Za-z0-9]', '', name).upper()[:6]
        code = f"CAT-{clean_name or 'GEN'}-{uuid.uuid4().hex[:4].upper()}"
    else:
        import uuid

    if MaterialCategory.query.filter_by(name=name).first():
        return jsonify({'error': 'Category name must be unique'}), 400
    if MaterialCategory.query.filter_by(code=code).first():
        code = f"CAT-{uuid.uuid4().hex[:6].upper()}"

    cat_type = data.get('category_type', data.get('type', 'consumable'))
    if cat_type not in ['consumable', 'fixed_asset']:
        cat_type = 'consumable'

    cat = MaterialCategory(
        name=name,
        code=code,
        category_type=cat_type,
        description=data.get('description'),
        status=data.get('status', 'active')
    )
    db.session.add(cat)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to create category: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create category'}), 500
    log_audit(get_jwt_identity(), 'User', 'CREATE', 'CATEGORY', cat.id, new_val=cat.to_dict())
    return jsonify(cat.to_dict()), 201

@inventory_bp.route('/categories/<int:id>', methods=['GET'])
@jwt_required()
def get_category(id):
    cat = MaterialCategory.query.get_or_404(id)
    return jsonify(cat.to_dict())

@inventory_bp.route('/categories/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_category(id):
    cat = MaterialCategory.query.get_or_404(id)
    data = request.json or {}
    if 'name' in data and data['name']:
        new_name = data['name'].strip()
        existing = MaterialCategory.query.filter(MaterialCategory.name == new_name, MaterialCategory.id != id).first()
        if existing:
            return jsonify({'error': f"Category name '{new_name}' already exists"}), 400
        cat.name = new_name
    if 'category_type' in data or 'type' in data:
        new_type = data.get('category_type', data.get('type'))
        if new_type in ['consumable', 'fixed_asset']:
            cat.category_type = new_type
    if 'description' in data:
        cat.description = data['description']
    if 'status' in data:
        cat.status = data['status']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update category: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update category'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'CATEGORY', cat.id, new_val=cat.to_dict())
    return jsonify(cat.to_dict())

@inventory_bp.route('/categories/<int:id>/status', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def toggle_category_status(id):
    cat = MaterialCategory.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status', 'inactive' if cat.status == 'active' else 'active')
    cat.status = new_status
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to toggle category status: {e}", exc_info=True)
        return jsonify({'error': 'Failed to toggle category status'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'CATEGORY', cat.id, new_val={'status': new_status})
    return jsonify(cat.to_dict())

@inventory_bp.route('/categories/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_category(id):
    cat = MaterialCategory.query.get_or_404(id)
    mat_count = Material.query.filter_by(category_id=cat.id).count()
    if mat_count > 0:
        return jsonify({'error': f"Cannot delete category '{cat.name}' as it is currently assigned to {mat_count} material(s). Reassign them or deactivate the category instead."}), 400
    db.session.delete(cat)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to delete category: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete category'}), 500
    log_audit(get_jwt_identity(), 'User', 'DELETE', 'CATEGORY', cat.id)
    return jsonify({'message': f"Category '{cat.name}' deleted successfully"})

# --- 2. Vendors ---
@inventory_bp.route('/vendors', methods=['GET'])
@jwt_required()
def get_vendors():
    vendors = InventoryVendor.query.order_by(InventoryVendor.name.asc()).all()
    return jsonify([v.to_dict() for v in vendors])

@inventory_bp.route('/vendors/<int:id>', methods=['GET'])
@jwt_required()
def get_vendor(id):
    vendor = InventoryVendor.query.get_or_404(id)
    return jsonify(vendor.to_dict())

@inventory_bp.route('/vendors', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_vendor():
    data = request.json
    vendor = InventoryVendor(
        name=data['name'],
        contact_person=data.get('contact_person'),
        phone=data.get('phone') or data.get('mobile'),
        email=data.get('email'),
        address=data.get('address'),
        gst_number=data.get('gst_number'),
        default_warranty_terms=data.get('default_warranty_terms'),
        notes=data.get('notes'),
        status=data.get('status', 'active')
    )
    db.session.add(vendor)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to create vendor: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create vendor'}), 500
    log_audit(get_jwt_identity(), 'User', 'CREATE', 'VENDOR', vendor.id, new_val=vendor.to_dict())
    return jsonify(vendor.to_dict()), 201

@inventory_bp.route('/vendors/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_vendor(id):
    vendor = InventoryVendor.query.get_or_404(id)
    data = request.json or {}
    if 'name' in data and data['name']:
        vendor.name = data['name'].strip()
    if 'contact_person' in data:
        vendor.contact_person = data['contact_person']
    if 'phone' in data or 'mobile' in data:
        vendor.phone = data.get('phone') or data.get('mobile')
    if 'email' in data:
        vendor.email = data['email']
    if 'address' in data:
        vendor.address = data['address']
    if 'gst_number' in data:
        vendor.gst_number = data['gst_number']
    if 'default_warranty_terms' in data:
        vendor.default_warranty_terms = data['default_warranty_terms']
    if 'notes' in data:
        vendor.notes = data['notes']
    if 'status' in data:
        vendor.status = data['status']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update vendor: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update vendor'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'VENDOR', vendor.id, new_val=vendor.to_dict())
    return jsonify(vendor.to_dict())

@inventory_bp.route('/vendors/<int:id>/status', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def toggle_vendor_status(id):
    vendor = InventoryVendor.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status', 'inactive' if vendor.status == 'active' else 'active')
    vendor.status = new_status
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to toggle vendor status: {e}", exc_info=True)
        return jsonify({'error': 'Failed to toggle vendor status'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'VENDOR', vendor.id, new_val={'status': new_status})
    return jsonify(vendor.to_dict())

@inventory_bp.route('/vendors/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_vendor(id):
    vendor = InventoryVendor.query.get_or_404(id)
    po_count = PurchaseOrder.query.filter_by(vendor_id=id).count()
    grn_count = GRN.query.filter_by(vendor_id=id).count()
    
    if po_count > 0 or grn_count > 0:
        vendor.status = 'inactive'
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': 'Failed to deactivate vendor'}), 500
        log_audit(get_jwt_identity(), 'User', 'UPDATE', 'VENDOR', vendor.id, new_val={'status': 'inactive', 'note': 'Deactivated due to historical transactions'})
        return jsonify({'message': f"Vendor '{vendor.name}' has historical transactions and has been deactivated.", 'status': 'inactive'}), 200

    db.session.delete(vendor)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to delete vendor'}), 500
    log_audit(get_jwt_identity(), 'User', 'DELETE', 'VENDOR', vendor.id)
    return jsonify({'message': f"Vendor '{vendor.name}' deleted successfully"})

# --- 3. Stores ---
@inventory_bp.route('/stores', methods=['GET'])
@jwt_required()
def get_stores():
    stores = Store.query.order_by(Store.name.asc()).all()
    return jsonify([s.to_dict() for s in stores])

@inventory_bp.route('/stores/<int:id>', methods=['GET'])
@jwt_required()
def get_store(id):
    store = Store.query.get_or_404(id)
    return jsonify(store.to_dict())

@inventory_bp.route('/stores', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_store():
    data = request.json or {}
    code = str(data.get('code', '')).strip().upper()
    name = str(data.get('name', '')).strip()
    if not code or not name:
        return jsonify({'success': False, 'error': 'Store code and name are required.'}), 400

    if Store.query.filter_by(code=code).first():
        return jsonify({'error': 'Store code must be unique'}), 400

    parent_id = int(data['parent_id']) if data.get('parent_id') and str(data['parent_id']).isdigit() else None
    store_type = data.get('type') or data.get('store_type') or 'Main Warehouse'
    incharge = data.get('incharge') or data.get('storekeeper')

    store = Store(
        name=name,
        code=code,
        store_type=store_type,
        parent_id=parent_id,
        location=data.get('location'),
        storekeeper=incharge,
        contact=data.get('contact'),
        status=data.get('status', 'active')
    )
    db.session.add(store)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to create store: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create store'}), 500
    log_audit(get_jwt_identity(), 'User', 'CREATE', 'STORE', store.id, new_val=store.to_dict())
    return jsonify(store.to_dict()), 201

@inventory_bp.route('/stores/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_store(id):
    store = Store.query.get_or_404(id)
    data = request.json or {}
    if 'name' in data and data['name']:
        store.name = data['name'].strip()
    if 'type' in data or 'store_type' in data:
        store.store_type = data.get('type') or data.get('store_type')
    if 'parent_id' in data:
        pid = data.get('parent_id')
        store.parent_id = int(pid) if pid and str(pid).isdigit() and int(pid) != id else None
    if 'location' in data:
        store.location = data['location']
    if 'incharge' in data or 'storekeeper' in data:
        store.storekeeper = data.get('incharge') or data.get('storekeeper')
    if 'contact' in data:
        store.contact = data['contact']
    if 'status' in data:
        store.status = data['status']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update store: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update store'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'STORE', store.id, new_val=store.to_dict())
    return jsonify(store.to_dict())

@inventory_bp.route('/stores/<int:id>/status', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def toggle_store_status(id):
    store = Store.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status', 'inactive' if store.status == 'active' else 'active')
    store.status = new_status
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to toggle store status: {e}", exc_info=True)
        return jsonify({'error': 'Failed to toggle store status'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'STORE', store.id, new_val={'status': new_status})
    return jsonify(store.to_dict())

@inventory_bp.route('/stores/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_store(id):
    store = Store.query.get_or_404(id)
    active_stock = Stock.query.filter_by(store_id=store.id).filter(Stock.quantity > 0).first()
    if active_stock:
        return jsonify({'error': f"Cannot delete store '{store.name}' with positive stock balance ({active_stock.quantity} units of {active_stock.material_rel.name if active_stock.material_rel else 'material'}). Transfer or adjust stock first."}), 400

    has_tx = StockTransaction.query.filter_by(store_id=store.id).first() is not None
    has_grn = GRN.query.filter_by(store_id=store.id).first() is not None
    has_serials = MaterialSerial.query.filter_by(current_store_id=store.id).first() is not None

    if has_tx or has_grn or has_serials:
        store.status = 'inactive'
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': 'Failed to deactivate store'}), 500
        log_audit(get_jwt_identity(), 'User', 'UPDATE', 'STORE', store.id, new_val={'status': 'inactive', 'note': 'Decommissioned store with historical transactions'})
        return jsonify({'message': f"Store '{store.name}' has transaction history and has been decommissioned/deactivated.", 'status': 'inactive'}), 200

    Stock.query.filter_by(store_id=store.id).delete()
    db.session.delete(store)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to delete store'}), 500
    log_audit(get_jwt_identity(), 'User', 'DELETE', 'STORE', store.id)
    return jsonify({'message': f"Store '{store.name}' deleted successfully"})

# --- 4. Material Master (Items / Catalog) ---
def _safe_float(val, default=0.0):
    try:
        return float(val) if val is not None and str(val).strip() != '' else default
    except (ValueError, TypeError):
        return default

def _safe_int(val, default=0):
    try:
        return int(float(val)) if val is not None and str(val).strip() != '' else default
    except (ValueError, TypeError):
        return default

@inventory_bp.route('/items', methods=['GET'])
@inventory_bp.route('/materials', methods=['GET'])
@jwt_required()
def get_materials():
    try:
        ensure_materials_schema()
        category = request.args.get('category')
        status = request.args.get('status')
        mat_type = request.args.get('type')
        q = request.args.get('q') or request.args.get('search')

        query = Material.query
        if hasattr(Material, 'is_deleted'):
            query = query.filter((Material.is_deleted.is_(False)) | (Material.is_deleted == None))

        if category:
            cat_str = str(category).strip()
            if cat_str.isdigit():
                query = query.filter((Material.category_name == cat_str) | (Material.category_id == int(cat_str)))
            else:
                query = query.filter(Material.category_name == cat_str)
        if mat_type:
            query = query.filter_by(material_type=mat_type)
        if q:
            query = query.filter(Material.name.ilike(f"%{q.strip()}%"))

        items = query.all()
        results = []
        for m in items:
            try:
                results.append(m.to_dict())
            except Exception as ser_err:
                logger.error(f"[Inventory Error] Failed to serialize material #{getattr(m, 'id', 'unknown')}: {ser_err}", exc_info=True)
                results.append({
                    'id': getattr(m, 'id', 0),
                    'name': getattr(m, 'name', 'Unknown'),
                    'category_id': getattr(m, 'category_id', None),
                    'category': getattr(m, 'category_name', 'General') or 'General',
                    'category_name': getattr(m, 'category_name', 'General') or 'General',
                    'material_type': getattr(m, 'material_type', 'consumable'),
                    'type': getattr(m, 'material_type', 'consumable'),
                    'unit': getattr(m, 'unit', 'pcs'),
                    'unit_price': getattr(m, 'unit_price', 0.0),
                    'min_stock_alert': getattr(m, 'min_stock_alert', 10),
                    'description': getattr(m, 'description', '') or '',
                    'status': 'in_stock',
                    'is_active': getattr(m, 'status', 'active') == 'active',
                    'quantity': 0,
                    'total_quantity': 0,
                    'store_stocks': {},
                    'store_details': [],
                    'created_at': format_iso_ist(getattr(m, 'created_at', None))
                })

        if status:
            if status in ['instock', 'in_stock']:
                results = [r for r in results if r.get('status') == 'in_stock']
            elif status in ['low', 'low_stock']:
                results = [r for r in results if r.get('status') == 'low_stock']
            elif status in ['out', 'out_of_stock']:
                results = [r for r in results if r.get('status') == 'out_of_stock']
            elif status in ['active', 'inactive']:
                results = [r for r in results if (r.get('is_active') is True if status == 'active' else r.get('is_active') is False)]

        return jsonify(results), 200
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to get materials: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load materials catalog', 'message': str(e)}), 500

@inventory_bp.route('/items', methods=['POST'])
@inventory_bp.route('/materials', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_material():
    ensure_materials_schema()
    data = request.json or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'Material name is required'}), 400

    raw_cat_id = data.get('category_id')
    cat_id = int(raw_cat_id) if raw_cat_id is not None and str(raw_cat_id).strip().isdigit() else None
    cat_name = (data.get('category') or '').strip()
    if not cat_id and cat_name:
        c_obj = MaterialCategory.query.filter_by(name=cat_name).first()
        if c_obj: cat_id = c_obj.id
    elif cat_id and not cat_name:
        c_obj = MaterialCategory.query.get(cat_id)
        if c_obj: cat_name = c_obj.name

    safety_val = _safe_int(data.get('safety_stock') or data.get('min_stock_alert') or data.get('min_stock_level'), 10)
    mat = Material(
        name=name,
        category_id=cat_id,
        category_name=cat_name or 'General',
        material_type=data.get('type', data.get('material_type', 'consumable')),
        unit=data.get('unit', 'pcs'),
        unit_price=_safe_float(data.get('unit_price'), 0.0),
        min_stock_alert=safety_val,
        safety_stock=safety_val,
        daily_demand=_safe_float(data.get('daily_demand'), 0.0),
        lead_time_days=_safe_int(data.get('lead_time_days'), 0),
        description=data.get('description'),
        status='active'
    )
    db.session.add(mat)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to create material (attempt 1): {e}", exc_info=True)
        try:
            ensure_materials_schema(force=True)
            db.session.add(mat)
            db.session.commit()
        except Exception as retry_err:
            db.session.rollback()
            logger.error(f"[Inventory Error] Retry material creation failed: {retry_err}", exc_info=True)
            return jsonify({'error': 'Failed to create material', 'message': str(retry_err)}), 500

    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj:
        user_name = user_obj.name or user_obj.username or "User"

    # Handle multi-store opening stock allocation
    store_stocks = data.get('store_stocks')
    if store_stocks and isinstance(store_stocks, dict):
        for s_id, qty in store_stocks.items():
            try:
                s_id_int = int(s_id)
                qty_int = int(qty or 0)
                if qty_int > 0:
                    stk = Stock(material_id=mat.id, store_id=s_id_int, quantity=qty_int)
                    db.session.add(stk)
                    tx = StockTransaction(
                        material_id=mat.id,
                        store_id=s_id_int,
                        transaction_type='OPENING_STOCK',
                        quantity=qty_int,
                        reference_type='OPENING',
                        reference_id=f"MAT-{mat.id}",
                        performed_by=user_name,
                        balance_after=qty_int,
                        notes='Initial store opening stock'
                    )
                    db.session.add(tx)
            except (ValueError, TypeError):
                continue
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': 'Failed to save opening stock'}), 500
    else:
        init_qty = _safe_int(data.get('quantity'), 0)
        init_store_id = _safe_int(data.get('store_id'), None)
        if init_qty > 0 and init_store_id:
            stk = Stock(material_id=mat.id, store_id=init_store_id, quantity=init_qty)
            db.session.add(stk)
            tx = StockTransaction(
                material_id=mat.id,
                store_id=init_store_id,
                transaction_type='OPENING_STOCK',
                quantity=init_qty,
                reference_type='OPENING',
                reference_id=f"MAT-{mat.id}",
                performed_by=user_name,
                balance_after=init_qty,
                notes='Initial opening stock'
            )
            db.session.add(tx)
            try:
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                return jsonify({'error': 'Failed to save opening stock'}), 500

    log_audit(user_id, user_name, 'CREATE', 'MATERIAL', mat.id, new_val=mat.to_dict())
    return jsonify(mat.to_dict()), 201

@inventory_bp.route('/items/<int:id>', methods=['GET'])
@inventory_bp.route('/materials/<int:id>', methods=['GET'])
@jwt_required()
def get_material(id):
    mat = Material.query.get_or_404(id)
    return jsonify(mat.to_dict())

@inventory_bp.route('/items/<int:id>', methods=['PUT'])
@inventory_bp.route('/materials/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_material(id):
    mat = Material.query.get_or_404(id)
    data = request.json or {}

    if 'name' in data and data['name']:
        mat.name = data['name'].strip()
    if 'category_id' in data and data['category_id'] not in (None, '', 'null'):
        raw_cid = str(data['category_id']).strip()
        if raw_cid.isdigit():
            mat.category_id = int(raw_cid)
            c_obj = MaterialCategory.query.get(mat.category_id)
            if c_obj:
                mat.category_name = c_obj.name
    elif 'category' in data and data['category']:
        c_obj = MaterialCategory.query.filter_by(name=data['category']).first()
        if c_obj:
            mat.category_id = c_obj.id
            mat.category_name = c_obj.name
    if 'material_type' in data or 'type' in data:
        mat.material_type = data.get('material_type') or data.get('type')
    if 'unit' in data and data['unit']:
        mat.unit = data['unit'].strip()
    if 'unit_price' in data:
        mat.unit_price = _safe_float(data.get('unit_price'), 0.0)
    if 'safety_stock' in data or 'min_stock_alert' in data or 'min_stock_level' in data:
        val = _safe_int(data.get('safety_stock') or data.get('min_stock_alert') or data.get('min_stock_level'), 10)
        mat.safety_stock = val
        mat.min_stock_alert = val
    if 'daily_demand' in data:
        mat.daily_demand = _safe_float(data.get('daily_demand'), 0.0)
    if 'lead_time_days' in data:
        mat.lead_time_days = _safe_int(data.get('lead_time_days'), 0)
    if 'description' in data:
        mat.description = data['description']
    if 'status' in data:
        mat.status = data['status']

    # Update store stocks if provided
    store_stocks = data.get('store_stocks')
    if store_stocks and isinstance(store_stocks, dict):
        user_id = get_jwt_identity()
        user_name = "User"
        user_obj = User.query.get(user_id) if user_id else None
        if user_obj:
            user_name = user_obj.name or user_obj.username or "User"

        for s_id, qty in store_stocks.items():
            try:
                s_id_int = int(s_id)
                qty_int = max(0, int(qty or 0))
                stk = Stock.query.filter_by(material_id=mat.id, store_id=s_id_int).first()
                if not stk:
                    if qty_int > 0:
                        stk = Stock(material_id=mat.id, store_id=s_id_int, quantity=qty_int)
                        db.session.add(stk)
                        tx = StockTransaction(
                            material_id=mat.id,
                            store_id=s_id_int,
                            transaction_type='OPENING_STOCK',
                            quantity=qty_int,
                            reference_type='ADJUSTMENT',
                            reference_id=f"MAT-{mat.id}",
                            performed_by=user_name,
                            balance_after=qty_int,
                            notes='Store stock allocated'
                        )
                        db.session.add(tx)
                else:
                    diff = qty_int - stk.quantity
                    if diff != 0:
                        stk.quantity = qty_int
                        tx = StockTransaction(
                            material_id=mat.id,
                            store_id=s_id_int,
                            transaction_type='ADJUSTMENT' if diff > 0 else 'CONSUMPTION',
                            quantity=abs(diff),
                            reference_type='ADJUSTMENT',
                            reference_id=f"MAT-{mat.id}",
                            performed_by=user_name,
                            balance_after=qty_int,
                            notes=f"Store stock balance updated ({'+' if diff > 0 else ''}{diff})"
                        )
                        db.session.add(tx)
            except (ValueError, TypeError):
                continue

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update material'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'MATERIAL', mat.id, new_val=mat.to_dict())
    return jsonify(mat.to_dict())

@inventory_bp.route('/items/<int:id>/status', methods=['PUT'])
@inventory_bp.route('/materials/<int:id>/status', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def toggle_material_status(id):
    mat = Material.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status', 'inactive' if mat.status == 'active' else 'active')
    mat.status = new_status
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to toggle material status: {e}", exc_info=True)
        return jsonify({'error': 'Failed to toggle material status'}), 500
    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'MATERIAL', mat.id, new_val={'status': new_status})
    return jsonify(mat.to_dict())

@inventory_bp.route('/items/<int:id>', methods=['DELETE'])
@inventory_bp.route('/materials/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_material(id):
    mat = Material.query.get_or_404(id)
    if mat.total_quantity > 0:
        return jsonify({'error': f"Cannot delete material '{mat.name}' with positive stock balance ({mat.total_quantity} {mat.unit}). Adjust or consume stock first."}), 400

    has_tx = StockTransaction.query.filter_by(material_id=mat.id).first() is not None
    has_po = PurchaseOrderItem.query.filter_by(material_id=mat.id).first() is not None
    has_serials = MaterialSerial.query.filter_by(material_id=mat.id).first() is not None

    if has_tx or has_po or has_serials:
        mat.status = 'inactive'
        mat.is_deleted = True
        mat.deleted_at = datetime.utcnow()
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': 'Failed to deactivate material'}), 500
        log_audit(get_jwt_identity(), 'User', 'UPDATE', 'MATERIAL', mat.id, new_val={'status': 'inactive', 'is_deleted': True, 'note': 'Deactivated due to historical transactions'})
        return jsonify({'message': f"Material '{mat.name}' has transaction/audit history and has been deactivated.", 'status': 'inactive'}), 200

    Stock.query.filter_by(material_id=mat.id).delete()
    mat.is_deleted = True
    mat.deleted_at = datetime.utcnow()
    mat.status = 'inactive'
    db.session.delete(mat)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to delete material'}), 500
    log_audit(get_jwt_identity(), 'User', 'DELETE', 'MATERIAL', mat.id)
    return jsonify({'message': f"Material '{mat.name}' deleted successfully"})

# --- 5. Stock per Store ---
@inventory_bp.route('/stock', methods=['GET'])
@jwt_required()
def get_store_stock():
    store_id = request.args.get('store_id')
    query = Stock.query
    if store_id:
        query = query.filter_by(store_id=store_id)
    stocks = query.all()
    return jsonify([s.to_dict() for s in stocks])

# --- 6. Purchase Orders ---
@inventory_bp.route('/purchase-orders', methods=['GET'])
@jwt_required()
def get_purchase_orders():
    pos = PurchaseOrder.query.order_by(PurchaseOrder.created_at.desc()).all()
    return jsonify([p.to_dict() for p in pos])

@inventory_bp.route('/purchase-orders/<int:id>', methods=['GET'])
@jwt_required()
def get_purchase_order(id):
    po = PurchaseOrder.query.get_or_404(id)
    return jsonify(po.to_dict())

@inventory_bp.route('/purchase-orders', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_purchase_order():
    data = request.json or {}

    # Validation: Vendor
    vendor_id = data.get('vendor_id')
    if not vendor_id:
        return jsonify({'error': "Missing required field 'vendor_id'."}), 400
    vendor = InventoryVendor.query.get(vendor_id)
    if not vendor:
        return jsonify({'error': f"Vendor ID {vendor_id} does not exist."}), 400

    # Validation: Delivery Store
    store_id = data.get('delivery_store_id')
    if not store_id:
        return jsonify({'error': "Missing required field 'delivery_store_id'."}), 400
    store = Store.query.get(store_id)
    if not store:
        return jsonify({'error': f"Delivery Store ID {store_id} does not exist."}), 400

    # Validation: Expected Delivery Date
    exp_del = None
    if data.get('expected_delivery'):
        try:
            exp_del = datetime.strptime(str(data['expected_delivery']).strip(), '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return jsonify({'error': "Invalid date format for 'expected_delivery'. Expected 'YYYY-MM-DD'."}), 400

    # Validation: Items
    items = data.get('items')
    if not items or not isinstance(items, list) or len(items) == 0:
        return jsonify({'error': "At least one line item is required in 'items'."}), 400

    validated_items = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            return jsonify({'error': f"Line item #{idx + 1} must be an object."}), 400

        mat_id = item.get('material_id')
        if not mat_id:
            return jsonify({'error': f"Line item #{idx + 1} is missing required 'material_id'."}), 400
        mat = Material.query.get(mat_id)
        if not mat:
            return jsonify({'error': f"Line item #{idx + 1}: Material ID {mat_id} does not exist."}), 400

        try:
            qty = int(item.get('quantity', 0))
        except (ValueError, TypeError):
            return jsonify({'error': f"Line item #{idx + 1} ('{mat.name}'): Invalid quantity value."}), 400
        if qty <= 0:
            return jsonify({'error': f"Line item #{idx + 1} ('{mat.name}'): Quantity must be greater than 0."}), 400

        try:
            unit_price = float(item.get('unit_price', 0.0))
        except (ValueError, TypeError):
            return jsonify({'error': f"Line item #{idx + 1} ('{mat.name}'): Invalid unit price value."}), 400
        if unit_price < 0:
            return jsonify({'error': f"Line item #{idx + 1} ('{mat.name}'): Unit price cannot be negative."}), 400

        try:
            tax = float(item.get('tax', 0.0))
        except (ValueError, TypeError):
            tax = 0.0

        validated_items.append({
            'material_id': mat_id,
            'quantity': qty,
            'unit_price': unit_price,
            'tax': tax
        })

    po_num = generate_ist_timestamp('PO')
    try:
        gst_pct = float(data.get('gst_percent', 18.0))
    except (ValueError, TypeError):
        gst_pct = 18.0

    po = PurchaseOrder(
        po_number=po_num,
        vendor_id=vendor_id,
        delivery_store_id=store_id,
        expected_delivery=exp_del,
        gst_percent=gst_pct,
        notes=data.get('notes'),
        status='APPROVED'
    )
    db.session.add(po)
    db.session.flush()

    for item in validated_items:
        po_item = PurchaseOrderItem(
            po_id=po.id,
            material_id=item['material_id'],
            quantity=item['quantity'],
            unit_price=item['unit_price'],
            tax=item['tax']
        )
        db.session.add(po_item)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to create purchase order: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create purchase order'}), 500
    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj:
        user_name = user_obj.name or user_obj.username or "User"

    log_audit(user_id, user_name, 'CREATE', 'PURCHASE_ORDER', po.po_number, new_val=po.to_dict())
    return jsonify(po.to_dict()), 201

# --- 7. Goods Receipt Note (GRN) ---
@inventory_bp.route('/grn', methods=['GET'])
@jwt_required()
def get_grns():
    try:
        ensure_grn_schema()
        company = request.args.get('company')
        query = GRN.query
        if company:
            query = query.filter_by(receiving_company=company)

        # Store-scoped RBAC: If user is assigned to a specific store, scope query
        user = get_current_authenticated_user()
        if user and user.assigned_store_id:
            user_role = (user.role or '').strip().lower()
            if user_role not in ['admin', 'system admin', 'administrator']:
                query = query.filter_by(store_id=user.assigned_store_id)

        grns = query.order_by(GRN.created_at.desc()).all()
        result = []
        for g in grns:
            try:
                result.append(g.to_dict())
            except Exception as item_err:
                logger.warning(f"[Inventory Warning] Error serializing GRN #{getattr(g, 'id', 'unknown')}: {item_err}")
        return jsonify(result), 200
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to fetch GRNs: {e}", exc_info=True)
        return jsonify({'error': 'Failed to fetch GRN list', 'message': str(e)}), 500

@inventory_bp.route('/grn/<int:id>', methods=['GET'])
@jwt_required()
def get_grn_detail(id):
    try:
        ensure_grn_schema()
        grn = GRN.query.get_or_404(id)
        allowed, err_resp = enforce_store_access(grn.store_id)
        if not allowed:
            return err_resp
        return jsonify(grn.to_dict()), 200
    except NotFound:
        raise
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to fetch GRN {id}: {e}", exc_info=True)
        return jsonify({'error': f'Failed to fetch GRN {id}', 'message': str(e)}), 500

@inventory_bp.route('/grn/<int:id>/pdf', methods=['GET'])
@jwt_required(optional=True)
def download_grn_receipt_pdf(id):
    """
    Generate and stream official vector A4 Goods Receipt Note (GRN) PDF.
    Supports JWT Bearer token or '?token=' query parameter.
    """
    try:
        ensure_grn_schema()
        user = get_current_authenticated_user()
        if not user:
            token = request.args.get('token')
            if token:
                try:
                    from flask_jwt_extended import decode_token
                    decoded = decode_token(token)
                    user_id = decoded.get('sub')
                    user = User.query.get(user_id) if user_id else None
                except Exception:
                    pass
        if not user:
            return jsonify({'error': 'Unauthorized', 'message': 'Authentication required to download GRN PDF'}), 401

        grn = GRN.query.get_or_404(id)
        allowed, err_resp = enforce_store_access(grn.store_id)
        if not allowed:
            return err_resp

        from app.services_grn_pdf import generate_grn_receipt_pdf
        pdf_bytes, filename = generate_grn_receipt_pdf(grn, user_name=user.name or user.email or 'Storekeeper')

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )
    except NotFound:
        raise
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to generate GRN PDF for #{id}: {e}", exc_info=True)
        return jsonify({'error': f'Failed to generate GRN PDF: {str(e)}', 'message': str(e)}), 500

@inventory_bp.route('/receive', methods=['POST'])
@inventory_bp.route('/grn', methods=['POST'])
@permission_required('inventory:write')
def receive_grn():
    data = request.json or {}
    store_id = data.get('store_id')
    allowed, err_resp = enforce_store_access(store_id)
    if not allowed:
        return err_resp

    user = get_current_authenticated_user()
    user_id = user.id if user else get_jwt_identity()
    user_name = (user.name or user.email) if user else "User"

    try:
        grn = process_grn_receipt(data, user_id=user_id, user_name=user_name)
        return jsonify({'success': True, 'message': 'Stock received successfully', 'grn': grn.to_dict()}), 201
    except ValueError as ve:
        return jsonify({'error': str(ve), 'message': str(ve)}), 400
    except KeyError as ke:
        return jsonify({'error': f"Missing required parameter: {str(ke)}", 'message': f"Missing required parameter: {str(ke)}"}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to process GRN: {e}", exc_info=True)
        return jsonify({'error': f'Failed to process GRN: {str(e)}', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/grn/<int:id>', methods=['PUT'])
@permission_required('inventory:write')
def update_grn(id):
    grn = GRN.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(grn.store_id)
    if not allowed:
        return err_resp

    data = request.json or {}
    if data.get('store_id'):
        allowed2, err_resp2 = enforce_store_access(data.get('store_id'))
        if not allowed2:
            return err_resp2

    user = get_current_authenticated_user()
    user_id = user.id if user else get_jwt_identity()
    user_name = (user.name or user.email) if user else "User"

    try:
        grn = update_grn_receipt(id, data, user_id=user_id, user_name=user_name)
        return jsonify({'success': True, 'message': 'Purchased material receipt updated successfully', 'grn': grn.to_dict()}), 200
    except ValueError as ve:
        return jsonify({'error': str(ve), 'message': str(ve)}), 400
    except KeyError as ke:
        return jsonify({'error': f"Missing required parameter: {str(ke)}", 'message': f"Missing required parameter: {str(ke)}"}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to update GRN {id}: {e}", exc_info=True)
        return jsonify({'error': f'Failed to update GRN: {str(e)}', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/grn/<int:id>', methods=['DELETE'])
@permission_required('inventory:write')
def delete_grn(id):
    grn = GRN.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(grn.store_id)
    if not allowed:
        return err_resp

    user = get_current_authenticated_user()
    user_id = user.id if user else get_jwt_identity()
    user_name = (user.name or user.email) if user else "User"

    try:
        res = delete_grn_receipt(id, user_id=user_id, user_name=user_name)
        return jsonify(res), 200
    except ValueError as ve:
        return jsonify({'error': str(ve), 'message': str(ve)}), 400
    except KeyError as ke:
        return jsonify({'error': f"Missing required parameter: {str(ke)}", 'message': f"Missing required parameter: {str(ke)}"}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to delete GRN {id}: {e}", exc_info=True)
        return jsonify({'error': f'Failed to delete GRN: {str(e)}', 'message': 'Internal Server Error'}), 500

# --- 8. Serial Tracking & Lifecycle ---
@inventory_bp.route('/serials', methods=['GET'])
@jwt_required()
def get_serials():
    material_id = request.args.get('material_id')
    store_id = request.args.get('store_id')
    status = request.args.get('status')
    vendor_id = request.args.get('vendor_id')
    warranty_status = request.args.get('warranty_status')
    search = (request.args.get('search') or '').strip()

    query = MaterialSerial.query
    if material_id: query = query.filter_by(material_id=material_id)
    if store_id: query = query.filter_by(current_store_id=store_id)
    if vendor_id:
        try: query = query.filter_by(vendor_id=int(vendor_id))
        except Exception: pass
    if status:
        if status.upper() in ['ALLOCATED', 'ISSUED']:
            query = query.filter(MaterialSerial.status.in_(['ALLOCATED', 'ISSUED']))
        else:
            query = query.filter_by(status=status.upper())

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            db.or_(
                MaterialSerial.serial_number.ilike(search_term),
                MaterialSerial.pop_location.ilike(search_term),
                MaterialSerial.reseller_name.ilike(search_term),
                MaterialSerial.vendor_warranty_terms.ilike(search_term),
                MaterialSerial.warranty_notes.ilike(search_term),
                MaterialSerial.notes.ilike(search_term)
            )
        )

    serials = query.all()

    if warranty_status:
        w_st = warranty_status.upper()
        if w_st == 'ACTIVE':
            serials = [s for s in serials if s.warranty_status == 'ACTIVE']
        elif w_st == 'EXPIRING_SOON':
            serials = [s for s in serials if s.warranty_status == 'EXPIRING_SOON']
        elif w_st == 'EXPIRED':
            serials = [s for s in serials if s.warranty_status == 'EXPIRED']
        elif w_st == 'NO_WARRANTY':
            serials = [s for s in serials if s.warranty_status == 'NO_WARRANTY']
        elif w_st == 'UNDER_WARRANTY':
            serials = [s for s in serials if s.warranty_status in ['ACTIVE', 'EXPIRING_SOON']]

    return jsonify([s.to_dict() for s in serials])

@inventory_bp.route('/serials/<int:id>', methods=['PUT', 'PATCH'])
@jwt_required()
@permission_required('inventory:write')
def update_serial(id):
    ms = MaterialSerial.query.get_or_404(id)
    data = request.json or {}
    old_val = ms.to_dict()

    if 'status' in data and data['status']:
        ms.status = data['status']
    if 'target_type' in data:
        ms.target_type = data['target_type']
    if 'pop_location' in data:
        ms.pop_location = data['pop_location']
    if 'reseller_id' in data:
        ms.reseller_id = data['reseller_id']
    if 'reseller_name' in data:
        ms.reseller_name = data['reseller_name']
    if 'reseller_customer_name' in data:
        ms.reseller_customer_name = data['reseller_customer_name']
    if 'notes' in data:
        ms.notes = data['notes']
    if 'warranty_months' in data:
        try:
            ms.warranty_months = int(data['warranty_months'] or 0)
        except Exception:
            pass
    if 'warranty_start_date' in data:
        try:
            ms.warranty_start_date = datetime.strptime(str(data['warranty_start_date'])[:10], '%Y-%m-%d').date() if data['warranty_start_date'] else None
        except Exception:
            pass
    if 'warranty_expiry_date' in data:
        try:
            ms.warranty_expiry_date = datetime.strptime(str(data['warranty_expiry_date'])[:10], '%Y-%m-%d').date() if data['warranty_expiry_date'] else None
        except Exception:
            pass
    elif 'warranty_months' in data and ms.warranty_start_date and ms.warranty_months > 0:
        w_start = ms.warranty_start_date
        month_val = w_start.month - 1 + ms.warranty_months
        year_val = w_start.year + month_val // 12
        month_val = month_val % 12 + 1
        dim = [31, 29 if year_val % 4 == 0 and (year_val % 100 != 0 or year_val % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month_val - 1]
        day_val = min(w_start.day, dim)
        ms.warranty_expiry_date = date(year_val, month_val, day_val)

    if 'vendor_id' in data:
        try:
            ms.vendor_id = int(data['vendor_id']) if data['vendor_id'] else None
        except Exception:
            pass
    if 'vendor_warranty_terms' in data:
        ms.vendor_warranty_terms = (data['vendor_warranty_terms'] or '').strip()
    if 'warranty_notes' in data:
        ms.warranty_notes = (data['warranty_notes'] or '').strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update serial: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update serial'}), 500

    log_audit(get_jwt_identity(), 'User', 'UPDATE', 'MATERIAL_SERIAL', ms.id, old_val=old_val, new_val=ms.to_dict())
    return jsonify({'success': True, 'message': f'Serial {ms.serial_number} updated successfully', 'data': ms.to_dict()})

@inventory_bp.route('/serials/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_serial(id):
    ms = MaterialSerial.query.get_or_404(id)
    sn = ms.serial_number
    # Revert linked BarcodeTag if present
    bt = BarcodeTag.query.filter(db.func.upper(BarcodeTag.tag_number) == sn.strip().upper()).first()
    if bt and bt.status == 'INWARDED':
        bt.status = 'PENDING'
        bt.grn_id = None
        bt.grn_number = None
        bt.inward_at = None
        bt.inward_by = None
        b_obj = BarcodeBatch.query.get(bt.batch_id)
        if b_obj:
            b_obj.used_count = BarcodeTag.query.filter_by(batch_id=b_obj.id, status='INWARDED').count()
    db.session.delete(ms)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to delete serial: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete serial'}), 500
    log_audit(get_jwt_identity(), 'User', 'DELETE', 'MATERIAL_SERIAL', id)
    return jsonify({'success': True, 'message': f'Serial {sn} deleted successfully'})

# --- 8b. Dedicated Warranty Tracking & Management ---
@inventory_bp.route('/warranty/summary', methods=['GET'])
@jwt_required()
def get_warranty_summary():
    """
    Returns high-level summary KPIs for warranty tracking across all serialized hardware assets.
    """
    all_serials = MaterialSerial.query.all()
    total_serialized = len(all_serials)
    under_warranty = sum(1 for s in all_serials if s.warranty_status == 'ACTIVE')
    expiring_soon = sum(1 for s in all_serials if s.warranty_status == 'EXPIRING_SOON')
    expired = sum(1 for s in all_serials if s.warranty_status == 'EXPIRED')
    no_warranty = sum(1 for s in all_serials if s.warranty_status == 'NO_WARRANTY')

    summary_data = {
        'total_serialized': total_serialized,
        'under_warranty': under_warranty,
        'expiring_soon': expiring_soon,
        'expired': expired,
        'no_warranty': no_warranty
    }

    return jsonify({
        'success': True,
        **summary_data,
        'summary': summary_data
    })

@inventory_bp.route('/warranty/serials', methods=['GET'])
@jwt_required()
def get_warranty_serials():
    """
    Returns serialized assets specifically enriched for warranty auditing, RMA, and vendor term verification.
    """
    status = request.args.get('status')
    vendor_id = request.args.get('vendor_id')
    material_id = request.args.get('material_id')
    search = (request.args.get('search') or '').strip()

    query = MaterialSerial.query
    if material_id:
        query = query.filter_by(material_id=material_id)
    if vendor_id:
        try:
            query = query.filter_by(vendor_id=int(vendor_id))
        except Exception:
            pass

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            db.or_(
                MaterialSerial.serial_number.ilike(search_term),
                MaterialSerial.vendor_warranty_terms.ilike(search_term),
                MaterialSerial.warranty_notes.ilike(search_term),
                MaterialSerial.pop_location.ilike(search_term),
                MaterialSerial.reseller_name.ilike(search_term)
            )
        )

    serials = query.order_by(MaterialSerial.warranty_expiry_date.asc().nulls_last()).all()

    if status:
        st = status.upper()
        if st == 'ACTIVE':
            serials = [s for s in serials if s.warranty_status == 'ACTIVE']
        elif st == 'EXPIRING_SOON':
            serials = [s for s in serials if s.warranty_status == 'EXPIRING_SOON']
        elif st == 'EXPIRED':
            serials = [s for s in serials if s.warranty_status == 'EXPIRED']
        elif st == 'NO_WARRANTY':
            serials = [s for s in serials if s.warranty_status == 'NO_WARRANTY']
        elif st == 'UNDER_WARRANTY':
            serials = [s for s in serials if s.warranty_status in ['ACTIVE', 'EXPIRING_SOON']]

    return jsonify({
        'count': len(serials),
        'items': [s.to_dict() for s in serials]
    })

@inventory_bp.route('/serials/<int:id>/warranty', methods=['PUT', 'PATCH'])
@jwt_required()
@permission_required('inventory:write')
def update_serial_warranty(id):
    """
    Dedicated endpoint to update warranty parameters for a specific serial number.
    """
    ms = MaterialSerial.query.get_or_404(id)
    data = request.json or {}
    old_val = ms.to_dict()

    if 'warranty_months' in data:
        try:
            ms.warranty_months = int(data['warranty_months'] or 0)
        except Exception:
            pass

    if 'warranty_start_date' in data:
        try:
            ms.warranty_start_date = datetime.strptime(str(data['warranty_start_date'])[:10], '%Y-%m-%d').date() if data['warranty_start_date'] else None
        except Exception:
            pass

    if 'warranty_expiry_date' in data:
        try:
            ms.warranty_expiry_date = datetime.strptime(str(data['warranty_expiry_date'])[:10], '%Y-%m-%d').date() if data['warranty_expiry_date'] else None
        except Exception:
            pass
    elif 'warranty_months' in data and ms.warranty_start_date and ms.warranty_months > 0:
        w_start = ms.warranty_start_date
        month_val = w_start.month - 1 + ms.warranty_months
        year_val = w_start.year + month_val // 12
        month_val = month_val % 12 + 1
        dim = [31, 29 if year_val % 4 == 0 and (year_val % 100 != 0 or year_val % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month_val - 1]
        day_val = min(w_start.day, dim)
        ms.warranty_expiry_date = date(year_val, month_val, day_val)

    if 'vendor_id' in data:
        try:
            ms.vendor_id = int(data['vendor_id']) if data['vendor_id'] else None
        except Exception:
            pass

    if 'vendor_warranty_terms' in data:
        ms.vendor_warranty_terms = (data['vendor_warranty_terms'] or '').strip()

    if 'warranty_notes' in data:
        ms.warranty_notes = (data['warranty_notes'] or '').strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update warranty for serial {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update warranty'}), 500

    log_audit(get_jwt_identity(), 'User', 'UPDATE_WARRANTY', 'MATERIAL_SERIAL', ms.id, old_val=old_val, new_val=ms.to_dict())
    return jsonify({
        'success': True,
        'message': f'Warranty for serial {ms.serial_number} updated successfully',
        'data': ms.to_dict()
    })

@inventory_bp.route('/warranty/bulk-update', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def bulk_update_warranty():
    """
    Bulk update warranty start date, expiry date, vendor terms, and vendor for multiple serial numbers.
    """
    data = request.json or {}
    serial_ids = data.get('serial_ids', [])
    serial_numbers = data.get('serial_numbers', [])

    if not serial_ids and not serial_numbers:
        return jsonify({'error': 'No serial IDs or serial numbers provided for bulk update'}), 400

    query = MaterialSerial.query
    if serial_ids:
        query = query.filter(MaterialSerial.id.in_(serial_ids))
    elif serial_numbers:
        query = query.filter(MaterialSerial.serial_number.in_(serial_numbers))

    serials = query.all()
    if not serials:
        return jsonify({'error': 'No matching serial numbers found'}), 404

    w_start = None
    if data.get('warranty_start_date'):
        try:
            w_start = datetime.strptime(str(data['warranty_start_date'])[:10], '%Y-%m-%d').date()
        except Exception:
            pass

    w_months = None
    if 'warranty_months' in data and data['warranty_months'] is not None:
        try:
            w_months = int(data['warranty_months'] or 0)
        except Exception:
            pass

    w_expiry = None
    if data.get('warranty_expiry_date'):
        try:
            w_expiry = datetime.strptime(str(data['warranty_expiry_date'])[:10], '%Y-%m-%d').date()
        except Exception:
            pass

    v_id = None
    if 'vendor_id' in data and data['vendor_id'] is not None:
        try:
            v_id = int(data['vendor_id']) if data['vendor_id'] else None
        except Exception:
            pass

    v_terms = data.get('vendor_warranty_terms')
    if v_terms is not None:
        v_terms = str(v_terms).strip()

    w_notes = data.get('warranty_notes')
    if w_notes is not None:
        w_notes = str(w_notes).strip()

    updated_count = 0
    for s in serials:
        if w_start is not None:
            s.warranty_start_date = w_start
        if w_months is not None:
            s.warranty_months = w_months
        if w_expiry is not None:
            s.warranty_expiry_date = w_expiry
        elif w_months is not None and s.warranty_start_date and w_months > 0:
            start_d = s.warranty_start_date
            month_val = start_d.month - 1 + w_months
            year_val = start_d.year + month_val // 12
            month_val = month_val % 12 + 1
            dim = [31, 29 if year_val % 4 == 0 and (year_val % 100 != 0 or year_val % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month_val - 1]
            day_val = min(start_d.day, dim)
            s.warranty_expiry_date = date(year_val, month_val, day_val)

        if v_id is not None or ('vendor_id' in data and data['vendor_id'] is None):
            s.vendor_id = v_id
        if v_terms is not None:
            s.vendor_warranty_terms = v_terms
        if w_notes is not None:
            s.warranty_notes = w_notes
        updated_count += 1

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to bulk update warranty: {e}", exc_info=True)
        return jsonify({'error': 'Failed to execute bulk warranty update'}), 500

    log_audit(get_jwt_identity(), 'User', 'BULK_UPDATE_WARRANTY', 'MATERIAL_SERIAL', 0, new_val={'updated_count': updated_count})
    return jsonify({
        'success': True,
        'message': f'Successfully updated warranty for {updated_count} serial number(s)',
        'updated_count': updated_count
    })

@inventory_bp.route('/serials/generate', methods=['GET', 'POST'])
@jwt_required()
@permission_required('inventory:write')
def generate_serials():
    """Auto-generates sequential, unique serial numbers for a given material and quantity."""
    data = request.get_json(silent=True) or {}
    material_id = request.args.get('material_id') or data.get('material_id')
    qty = request.args.get('quantity') or data.get('quantity') or 1
    
    if not material_id:
        return jsonify({'error': 'material_id is required'}), 400
    
    material = Material.query.get_or_404(material_id)
    try:
        qty = int(qty)
        if qty <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({'error': 'quantity must be a positive integer'}), 400

    serials = generate_unique_serials_for_material(material, qty)
    return jsonify({
        'success': True,
        'material_id': material.id,
        'material_name': material.name,
        'quantity': len(serials),
        'serials': serials
    })

@inventory_bp.route('/serials/<string:sn>/history', methods=['GET'])
@jwt_required()
def get_serial_history(sn):
    ms = MaterialSerial.query.filter_by(serial_number=sn).first_or_404()
    txs = StockTransaction.query.filter_by(serial_number=sn).order_by(StockTransaction.created_at.asc()).all()
    return jsonify({
        'serial': ms.to_dict(),
        'history': [t.to_dict() for t in txs]
    })

# --- Hardware Outward Dispatch & Recovery Endpoints ---
@inventory_bp.route('/serials/dispatch', methods=['POST'])
@inventory_bp.route('/dispatch', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def dispatch_hardware():
    data = request.json or {}
    store_id = data.get('store_id')
    if store_id:
        allowed, err_resp = enforce_store_access(store_id)
        if not allowed:
            return err_resp

    sn_input = data.get('serial_number') or data.get('serial_id')
    if sn_input:
        ms_check = MaterialSerial.query.filter_by(serial_number=str(sn_input).strip()).first()
        if ms_check and ms_check.current_store_id:
            allowed, err_resp = enforce_store_access(ms_check.current_store_id)
            if not allowed:
                return err_resp

    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'

    try:
        ms = process_customer_dispatch(data, user_id=user_id, user_name=user_name)
        return jsonify({
            'success': True,
            'message': f"Serial '{ms.serial_number}' successfully dispatched (Material Outward recorded).",
            'serial': ms.to_dict()
        }), 200
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to dispatch hardware: {e}", exc_info=True)
        return jsonify({'error': 'Failed to dispatch hardware due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/serials/return', methods=['POST'])
@inventory_bp.route('/serials/recover', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def recover_customer_hardware():
    data = request.json or {}
    rec_store = data.get('store_id') or data.get('recovery_store_id')
    if rec_store:
        allowed, err_resp = enforce_store_access(rec_store)
        if not allowed:
            return err_resp

    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'

    try:
        ms = process_customer_return(data, user_id=user_id, user_name=user_name)
        return jsonify({
            'success': True,
            'message': f"Serial '{ms.serial_number}' successfully recovered and returned to inventory.",
            'serial': ms.to_dict()
        }), 200
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to recover hardware: {e}", exc_info=True)
        return jsonify({'error': 'Failed to recover hardware due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/serials/<string:sn>/lookup', methods=['GET'])
@inventory_bp.route('/lookup-item', methods=['GET'])
@jwt_required()
def lookup_serial(sn=None):
    if not sn:
        sn = request.args.get('code') or request.args.get('q') or ''
    sn = sn.strip()
    if not sn:
        return jsonify({'found': False, 'error': 'Code or serial number is required'}), 400

    # 1. Search in MaterialSerial (exact and case-insensitive)
    ms = MaterialSerial.query.filter_by(serial_number=sn).first()
    if not ms:
        ms = MaterialSerial.query.filter(db.func.lower(MaterialSerial.serial_number) == sn.lower()).first()

    if ms:
        data = ms.to_dict()
        data['found'] = True
        data['is_registered'] = True
        data['lookup_type'] = 'serial'
        return jsonify(data), 200

    # 2. Search in Material name
    mat = Material.query.filter(db.func.lower(Material.name) == sn.lower()).first()
    if not mat:
        mat = Material.query.filter(Material.name.ilike(f"%{sn}%")).first()

    if mat:
        return jsonify({
            'found': True,
            'is_registered': True,
            'lookup_type': 'material',
            'material_id': mat.id,
            'material_name': mat.name,
            'material_type': mat.material_type,
            'unit': mat.unit,
            'unit_price': mat.unit_price,
            'total_quantity': mat.total_quantity
        }), 200

    # 3. Neither found - legacy / untracked field serial
    return jsonify({
        'found': False,
        'is_registered': False,
        'lookup_type': 'unknown',
        'code': sn,
        'message': f"Serial '{sn}' is not previously recorded in IVM (legacy field item). It will be registered into store inventory upon return."
    }), 200

# --- 9. Requisitions ---
@inventory_bp.route('/requests', methods=['GET'])
@inventory_bp.route('/requisitions', methods=['GET'])
@jwt_required()
def get_requisitions():
    status = request.args.get('status')
    query = Requisition.query
    if status:
        query = query.filter_by(status=status.upper())
    reqs = query.order_by(Requisition.created_at.desc()).all()
    return jsonify([r.to_dict() for r in reqs])

@inventory_bp.route('/requests', methods=['POST'])
@inventory_bp.route('/requisitions', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_requisition():
    data = request.json or {}
    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'User'
    requested_by_name = data.get('requested_by_name') or user_name

    # Validation: Store IDs
    req_store_id = data.get('requesting_store_id')
    supply_store_id = data.get('supply_store_id')

    if not req_store_id:
        return jsonify({'error': "Missing required field 'requesting_store_id'."}), 400
    if not supply_store_id:
        return jsonify({'error': "Missing required field 'supply_store_id'."}), 400

    try:
        req_store_id = int(req_store_id)
        supply_store_id = int(supply_store_id)
    except (ValueError, TypeError):
        return jsonify({'error': "Store IDs must be valid integers."}), 400

    if req_store_id == supply_store_id:
        return jsonify({'error': "Requesting Store and Supply Store cannot be the same store. A store cannot request stock replenishment from itself."}), 400

    req_store = Store.query.get(req_store_id)
    if not req_store:
        return jsonify({'error': f"Requesting store ID {req_store_id} does not exist."}), 400
    supply_store = Store.query.get(supply_store_id)
    if not supply_store:
        return jsonify({'error': f"Supply store ID {supply_store_id} does not exist."}), 400

    # Validation: Items
    raw_items = data.get('items', [])
    if not raw_items or not isinstance(raw_items, list) or len(raw_items) == 0:
        return jsonify({'error': "At least one item is required in requisition."}), 400

    validated_items = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            return jsonify({'error': f"Line item #{idx + 1} must be an object."}), 400

        mat_id = item.get('material_id')
        if not mat_id and 'name' in item:
            m_obj = Material.query.filter_by(name=item['name']).first()
            if m_obj:
                mat_id = m_obj.id

        if not mat_id:
            return jsonify({'error': f"Line item #{idx + 1} is missing valid material identification."}), 400

        mat = Material.query.get(mat_id)
        if not mat:
            return jsonify({'error': f"Line item #{idx + 1}: Material ID {mat_id} does not exist."}), 400

        try:
            qty = int(item.get('quantity', item.get('qty', 0)))
        except (ValueError, TypeError):
            return jsonify({'error': f"Line item #{idx + 1} ('{mat.name}'): Invalid quantity value."}), 400
        if qty <= 0:
            return jsonify({'error': f"Line item #{idx + 1} ('{mat.name}'): Requested quantity must be greater than 0."}), 400

        validated_items.append((mat_id, qty))

    req_num = generate_ist_timestamp('REQ')
    req = Requisition(
        request_number=req_num,
        requesting_store_id=req_store_id,
        supply_store_id=supply_store_id,
        priority=data.get('priority', 'NORMAL').upper(),
        requested_by=user_id,
        requested_by_name=requested_by_name,
        notes=data.get('notes'),
        status='PENDING'
    )
    db.session.add(req)
    db.session.flush()

    for mat_id, qty in validated_items:
        ri = RequisitionItem(
            requisition_id=req.id,
            material_id=mat_id,
            quantity=qty
        )
        db.session.add(ri)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to create requisition: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create requisition'}), 500
    log_audit(user_id, requested_by_name, 'CREATE', 'REQUISITION', req.request_number, new_val=req.to_dict())
    return jsonify(req.to_dict()), 201

@inventory_bp.route('/requests/<int:id>/approve', methods=['POST'])
@inventory_bp.route('/requisitions/<int:id>/approve', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def approve_requisition(id):
    req = Requisition.query.get_or_404(id)
    if req.status not in ['PENDING', 'pending']:
        return jsonify({'error': 'Requisition already processed'}), 400
    req.status = 'APPROVED'
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to approve requisition: {e}", exc_info=True)
        return jsonify({'error': 'Failed to approve requisition'}), 500
    return jsonify(req.to_dict())

@inventory_bp.route('/requests/<int:id>/reject', methods=['POST'])
@inventory_bp.route('/requisitions/<int:id>/reject', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def reject_requisition(id):
    req = Requisition.query.get_or_404(id)
    if req.status not in ['PENDING', 'pending']:
        return jsonify({'error': 'Requisition already processed'}), 400
    req.status = 'REJECTED'
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to reject requisition: {e}", exc_info=True)
        return jsonify({'error': 'Failed to reject requisition'}), 500
    return jsonify(req.to_dict())

# --- 10. Stock Transfers ---
@inventory_bp.route('/transfers', methods=['GET'])
@jwt_required()
def get_transfers():
    transfers = StockTransfer.query.order_by(StockTransfer.created_at.desc()).all()
    return jsonify([t.to_dict() for t in transfers])

@inventory_bp.route('/transfers', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_transfer():
    data = request.json or {}
    from_store_id = data.get('from_store_id')
    allowed, err_resp = enforce_store_access(from_store_id)
    if not allowed:
        return err_resp

    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj: user_name = user_obj.name

    try:
        trf = process_stock_transfer(data, user_id=user_id, user_name=user_name)
        return jsonify({'message': 'Stock transfer completed', 'transfer': trf.to_dict()}), 201
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Transfer failed: {e}", exc_info=True)
        return jsonify({'error': 'Transfer failed due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/transfers/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_transfer(id):
    trf = StockTransfer.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(trf.from_store_id)
    if not allowed:
        return err_resp

    data = request.json or {}
    if 'notes' in data:
        trf.notes = data['notes']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update transfer: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update transfer'}), 500
    return jsonify({'success': True, 'message': 'Transfer updated successfully', 'transfer': trf.to_dict()})

@inventory_bp.route('/transfers/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_transfer(id):
    trf = StockTransfer.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(trf.from_store_id)
    if not allowed:
        return err_resp

    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj: user_name = user_obj.name

    try:
        res = reverse_and_delete_stock_transfer(id, user_id=user_id, user_name=user_name)
        return jsonify(res)
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to delete transfer: {e}", exc_info=True)
        return jsonify({'error': f'Failed to delete transfer: {str(e)}'}), 500

# --- 18. Faulty Materials ---
@inventory_bp.route('/faulty', methods=['GET'])
@jwt_required()
def get_faulty_materials():
    ensure_faulty_materials_schema()
    faulty_list = FaultyMaterial.query.order_by(FaultyMaterial.reported_at.desc()).all()
    return jsonify([f.to_dict() for f in faulty_list])

@inventory_bp.route('/faulty/<int:id>/status', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_faulty_status(id):
    ensure_faulty_materials_schema()
    fm = FaultyMaterial.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status', '').upper()
    if not new_status:
        return jsonify({'error': 'Status is required'}), 400

    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'

    old_status = fm.status
    fm.status = new_status
    fm.updated_at = now_ist()

    # If REPAIRED_WORKING or RESOLVED: Move to stock and remove from active faulty queue
    if new_status in ['REPAIRED_WORKING', 'RESOLVED']:
        target_store_id = fm.store_id
        if not target_store_id:
            first_store = Store.query.filter_by(status='active').first()
            if first_store:
                target_store_id = first_store.id
                fm.store_id = target_store_id

        if target_store_id:
            qty = fm.quantity if fm.quantity and fm.quantity > 0 else 1
            stk = get_or_create_stock(fm.material_id, target_store_id)
            stk.quantity += qty

            if fm.serial_number:
                ms = MaterialSerial.query.filter_by(serial_number=fm.serial_number).first()
                if ms:
                    ms.status = 'IN_STOCK'
                    ms.current_store_id = target_store_id
                    ms.current_engineer_id = None
                    ms.current_customer_id = None

            # Immutable Stock Transaction Ledger
            tx = StockTransaction(
                material_id=fm.material_id,
                store_id=target_store_id,
                transaction_type='REPAIR_RESTOCK',
                quantity=qty,
                reference_type='FAULTY_REPAIR',
                reference_id=fm.record_number,
                serial_number=fm.serial_number,
                performed_by=user_name,
                balance_after=stk.quantity,
                notes=f"Faulty item repaired & working. Restocked {qty} unit(s) of {fm.material.name if fm.material else 'material'}."
            )
            db.session.add(tx)

    elif new_status == 'REPLACED':
        replacement_serial = (data.get('replacement_serial_number') or data.get('replacement_serial') or '').strip()
        replacement_mat_id = data.get('replacement_material_id')
        replacement_notes = (data.get('replacement_notes') or '').strip()
        target_store_id = data.get('store_id') or fm.store_id

        if not target_store_id:
            first_store = Store.query.filter_by(status='active').first()
            target_store_id = first_store.id if first_store else 1
            fm.store_id = target_store_id

        # Target material: replacement_material_id if specified, otherwise original material
        target_mat_id = int(replacement_mat_id) if replacement_mat_id else fm.material_id
        target_mat = Material.query.get(target_mat_id) or fm.material

        # Save replacement metadata on FaultyMaterial
        fm.replacement_serial = replacement_serial or None
        fm.replacement_material_id = target_mat.id
        fm.replacement_notes = replacement_notes or None
        fm.store_id = target_store_id

        # 1. Mark original serial as REPLACED so it is retired from active circulation
        if fm.serial_number:
            old_ms = MaterialSerial.query.filter_by(serial_number=fm.serial_number).first()
            if old_ms:
                old_ms.status = 'REPLACED'
                old_ms.current_store_id = None
                old_ms.current_engineer_id = None
                old_ms.current_customer_id = None
                sku_desc = f" (Replacement: {target_mat.name})" if target_mat.id != fm.material_id else ""
                old_ms.notes = f"Exchanged by service center. Replacement ID: {replacement_serial or 'New Unit'}{sku_desc}. Faulty RMA {fm.record_number}"

        # 2. Register/activate replacement serial unit
        qty = fm.quantity if fm.quantity and fm.quantity > 0 else 1
        if replacement_serial:
            new_ms = MaterialSerial.query.filter_by(serial_number=replacement_serial).first()
            if new_ms:
                new_ms.status = 'IN_STOCK'
                new_ms.material_id = target_mat.id
                new_ms.current_store_id = target_store_id
                new_ms.current_engineer_id = None
                new_ms.current_customer_id = None
                new_ms.notes = f"Warranty replacement for {fm.serial_number or 'faulty item'} (Record {fm.record_number})"
            else:
                new_ms = MaterialSerial(
                    material_id=target_mat.id,
                    serial_number=replacement_serial,
                    status='IN_STOCK',
                    current_store_id=target_store_id,
                    ticket_number=fm.record_number,
                    notes=f"Warranty replacement for {fm.serial_number or 'faulty item'} (Record {fm.record_number})"
                )
                db.session.add(new_ms)

        # 3. Restock to store shelf
        stk = get_or_create_stock(target_mat.id, target_store_id)
        stk.quantity += qty

        # 4. Stock Transaction Ledger
        sku_changed_note = f" [Material changed from {fm.material.name} to {target_mat.name}]" if target_mat.id != fm.material_id else ""
        tx = StockTransaction(
            material_id=target_mat.id,
            store_id=target_store_id,
            transaction_type='REPLACEMENT_RESTOCK',
            quantity=qty,
            reference_type='FAULTY_REPLACEMENT',
            reference_id=fm.record_number,
            serial_number=replacement_serial or fm.serial_number,
            performed_by=user_name,
            balance_after=stk.quantity,
            notes=f"Service center replacement received.{sku_changed_note} Original: {fm.serial_number or fm.material.name} -> New: {replacement_serial or target_mat.name}. {replacement_notes}".strip()
        )
        db.session.add(tx)

    elif new_status in ['DAMAGED', 'SCRAPPED']:
        if fm.serial_number:
            ms = MaterialSerial.query.filter_by(serial_number=fm.serial_number).first()
            if ms:
                ms.status = new_status

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update faulty material: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update faulty material'}), 500
    log_audit(user_id, user_name, 'UPDATE', 'FAULTY_MATERIAL', fm.record_number,
              old_val={'status': old_status}, new_val=fm.to_dict())
    return jsonify(fm.to_dict())

@inventory_bp.route('/faulty/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_faulty_material(id):
    fm = FaultyMaterial.query.get_or_404(id)
    rec_num = fm.record_number
    db.session.delete(fm)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to delete faulty material: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete faulty material'}), 500
    log_audit(get_jwt_identity(), 'User', 'DELETE', 'FAULTY_MATERIAL', rec_num)
    return jsonify({'message': f'Faulty material record {rec_num} deleted successfully'}), 200

# --- 18b. Material Returns ---
@inventory_bp.route('/returns', methods=['GET'])
@jwt_required()
def get_material_returns():
    store_id = request.args.get('store_id')
    condition = request.args.get('condition')
    material_id = request.args.get('material_id')
    engineer_id = request.args.get('engineer_id')

    ensure_material_returns_schema()
    query = MaterialReturn.query
    if store_id:
        query = query.filter_by(store_id=store_id)
    if condition:
        query = query.filter_by(condition=condition.upper())
    if material_id:
        query = query.filter_by(material_id=material_id)
    if engineer_id:
        query = query.filter_by(engineer_id=engineer_id)

    returns = query.order_by(MaterialReturn.created_at.desc()).all()
    return jsonify([r.to_dict() for r in returns])

@inventory_bp.route('/returns', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_material_return():
    data = request.json or {}
    store_id = data.get('store_id') or data.get('destination_store_id')
    allowed, err_resp = enforce_store_access(store_id)
    if not allowed:
        return err_resp

    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj:
        user_name = user_obj.name

    try:
        ret = process_material_return(data, user_id=user_id, user_name=user_name)
        if isinstance(ret, list):
            return jsonify({
                'message': f"Successfully processed {len(ret)} returned item(s).",
                'count': len(ret),
                'returns': [r.to_dict() for r in ret]
            }), 201
        else:
            return jsonify({
                'message': f"Material return {ret.return_number} processed successfully ({ret.action_taken}).",
                'return': ret.to_dict()
            }), 201
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to process return: {e}", exc_info=True)
        return jsonify({'error': 'Failed to process return due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/returns/<int:id>', methods=['GET'])
@jwt_required()
def get_single_material_return(id):
    ret = MaterialReturn.query.get_or_404(id)
    return jsonify(ret.to_dict())

@inventory_bp.route('/returns/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_material_return_route(id):
    ret = MaterialReturn.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(ret.store_id)
    if not allowed:
        return err_resp

    data = request.json or {}
    if data.get('store_id'):
        allowed2, err_resp2 = enforce_store_access(data.get('store_id'))
        if not allowed2:
            return err_resp2

    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj:
        user_name = user_obj.name

    try:
        ret = update_material_return(id, data, user_id=user_id, user_name=user_name)
        return jsonify({
            'message': f"Material return {ret.return_number} updated successfully ({ret.action_taken}).",
            'return': ret.to_dict()
        }), 200
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to update return {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update return due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/returns/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_material_return_route(id):
    ret = MaterialReturn.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(ret.store_id)
    if not allowed:
        return err_resp

    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj:
        user_name = user_obj.name

    try:
        ret_num = delete_material_return(id, user_id=user_id, user_name=user_name)
        return jsonify({
            'message': f"Material return {ret_num} deleted and inventory re-balanced successfully."
        }), 200
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to delete return {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete return due to an internal server error', 'message': 'Internal Server Error'}), 500

# --- 18b. Engineers Master ---
@inventory_bp.route('/engineers', methods=['GET'])
@jwt_required()
def get_engineers():
    status = request.args.get('status')
    query = Engineer.query
    if status:
        query = query.filter_by(status=status.upper())
    engineers = query.order_by(Engineer.engineer_code.asc(), Engineer.name.asc()).all()
    
    eng_dicts = []
    for eng in engineers:
        d = eng.to_dict()
        issues_count = MaterialIssue.query.filter_by(engineer_id=eng.id, status='ISSUED').count()
        serials_count = MaterialSerial.query.filter_by(current_engineer_id=eng.id, status='ISSUED').count()
        d['issues_count'] = issues_count
        d['active_serials_count'] = serials_count
        eng_dicts.append(d)
    return jsonify(eng_dicts)

@inventory_bp.route('/engineers/<int:id>', methods=['GET'])
@jwt_required()
def get_engineer(id):
    eng = Engineer.query.get_or_404(id)
    d = eng.to_dict()
    issues_count = MaterialIssue.query.filter_by(engineer_id=eng.id, status='ISSUED').count()
    serials_count = MaterialSerial.query.filter_by(current_engineer_id=eng.id, status='ISSUED').count()
    d['issues_count'] = issues_count
    d['active_serials_count'] = serials_count
    return jsonify(d)

@inventory_bp.route('/engineers/next-code', methods=['GET'])
@jwt_required()
def get_next_engineer_code():
    count = Engineer.query.count() + 1
    next_code = f"ENG-{str(count).zfill(3)}"
    while Engineer.query.filter_by(engineer_code=next_code).first():
        count += 1
        next_code = f"ENG-{str(count).zfill(3)}"
    return jsonify({'next_code': next_code})

@inventory_bp.route('/engineers', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_engineer():
    data = request.json or {}
    name = (data.get('name') or '').strip()
    phone = (data.get('phone') or '').strip()
    if not name:
        return jsonify({'error': 'Engineer name is required'}), 400
    if not phone:
        return jsonify({'error': 'Mobile number is required'}), 400

    code = (data.get('engineer_code') or '').strip()
    if not code:
        count = Engineer.query.count() + 1
        code = f"ENG-{str(count).zfill(3)}"
        while Engineer.query.filter_by(engineer_code=code).first():
            count += 1
            code = f"ENG-{str(count).zfill(3)}"

    if Engineer.query.filter_by(engineer_code=code).first():
        return jsonify({'error': f"Engineer code '{code}' already exists"}), 400

    engineer = Engineer(
        engineer_code=code,
        name=name,
        phone=phone,
        email=(data.get('email') or '').strip() or None,
        department=(data.get('department') or 'Field Operations').strip(),
        notes=(data.get('notes') or '').strip() or None,
        status=(data.get('status') or 'ACTIVE').strip().upper()
    )
    db.session.add(engineer)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to create engineer: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create engineer'}), 500
    return jsonify({
        'message': f"Engineer '{engineer.name}' ({engineer.engineer_code}) created successfully.",
        'engineer': engineer.to_dict()
    }), 201

@inventory_bp.route('/engineers/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_engineer(id):
    eng = Engineer.query.get_or_404(id)
    data = request.json or {}
    if 'name' in data and data['name']:
        eng.name = data['name'].strip()
    if 'phone' in data and data['phone']:
        eng.phone = data['phone'].strip()
    if 'email' in data:
        eng.email = data['email'].strip() or None
    if 'department' in data and data['department']:
        eng.department = data['department'].strip()
    if 'notes' in data:
        eng.notes = data['notes'].strip() or None
    if 'status' in data and data['status']:
        eng.status = data['status'].strip().upper()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update engineer: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update engineer'}), 500
    return jsonify({
        'message': f"Engineer '{eng.name}' updated successfully.",
        'engineer': eng.to_dict()
    })

@inventory_bp.route('/engineers/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_engineer(id):
    eng = Engineer.query.get_or_404(id)
    issues_count = MaterialIssue.query.filter_by(engineer_id=eng.id).count()
    if issues_count > 0:
        eng.status = 'INACTIVE'
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': 'Failed to deactivate engineer'}), 500
        return jsonify({'message': f"Engineer '{eng.name}' has {issues_count} linked issues and was deactivated (status: INACTIVE)."})
    else:
        db.session.delete(eng)
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': 'Failed to delete engineer'}), 500
        return jsonify({'message': f"Engineer '{eng.name}' deleted successfully."})

# --- Resellers and Company Customers list for Inventory Outward & Returns ---
@inventory_bp.route('/resellers', methods=['GET'])
@jwt_required()
def get_inventory_resellers():
    """Returns active resellers/operators from the Finance module."""
    operators = Operator.query.filter_by(is_deleted=False).order_by(Operator.name.asc()).all()
    return jsonify([
        {
            'id': op.id,
            'operator_code': op.operator_code,
            'name': op.name,
            'contact_person': op.contact_person or '',
            'phone': op.phone or '',
            'area': op.area or '',
            'status': op.status or 'active'
        }
        for op in operators
    ])

@inventory_bp.route('/company-customers', methods=['GET'])
@jwt_required()
def get_inventory_company_customers():
    """Returns company direct subscribers from the Finance module."""
    q = request.args.get('q', '').strip()
    query = CompanyCustomer.query.filter_by(is_deleted=False)
    if q:
        search = f"%{q}%"
        query = query.filter(
            (CompanyCustomer.customer_name.ilike(search)) |
            (CompanyCustomer.username.ilike(search)) |
            (CompanyCustomer.phone.ilike(search))
        )
    customers = query.order_by(CompanyCustomer.customer_name.asc()).limit(100).all()
    return jsonify([
        {
            'id': c.id,
            'username': c.username,
            'customer_name': c.customer_name,
            'phone': c.phone,
            'plan': c.plan_name,
            'status': c.status
        }
        for c in customers
    ])

# --- 18c. Stock Outward / Material Issues to Engineers ---
@inventory_bp.route('/issues', methods=['GET'])
@jwt_required()
def get_material_issues():
    try:
        engineer_id = request.args.get('engineer_id')
        store_id = request.args.get('store_id')
        target_type = request.args.get('target_type')
        reseller_id = request.args.get('reseller_id')
        status = request.args.get('status')

        query = MaterialIssue.query
        if engineer_id and str(engineer_id).isdigit():
            query = query.filter_by(engineer_id=int(engineer_id))
        if store_id and str(store_id).isdigit():
            query = query.filter_by(store_id=int(store_id))
        if target_type:
            query = query.filter_by(target_type=target_type.strip().upper())
        if reseller_id and str(reseller_id).isdigit():
            query = query.filter_by(reseller_id=int(reseller_id))
        if status:
            query = query.filter_by(status=status.strip().upper())

        issues = query.order_by(MaterialIssue.created_at.desc()).all()
        return jsonify([i.to_dict() for i in issues])
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to fetch outward vouchers: {e}", exc_info=True)
        return jsonify({'error': 'Failed to fetch outward vouchers due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/issues/<int:id>', methods=['GET'])
@jwt_required()
def get_material_issue_detail(id):
    issue = MaterialIssue.query.get_or_404(id)
    return jsonify(issue.to_dict())

@inventory_bp.route('/issues', methods=['POST'])
@permission_required('inventory:write')
def create_material_issue():
    data = request.get_json(silent=True) or {}
    store_id = data.get('store_id')
    if not store_id:
        return jsonify({'error': 'Issuing store is required.'}), 400

    allowed, err_resp = enforce_store_access(store_id)
    if not allowed:
        return err_resp

    user_id = get_jwt_identity()
    user_name = "Inventory Manager"
    user_obj = User.query.get(int(user_id)) if (user_id and str(user_id).isdigit()) else None
    if user_obj:
        user_name = user_obj.name

    try:
        issue = process_material_issue(data, user_id=user_id, user_name=user_name)
        return jsonify({
            'message': f"Stock outward voucher {issue.issue_number} issued successfully.",
            'issue': issue.to_dict()
        }), 201
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to issue material: {e}", exc_info=True)
        return jsonify({'error': str(e) if str(e) else 'Failed to issue material due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/issues/<int:id>', methods=['PUT'])
@permission_required('inventory:write')
def update_material_issue(id):
    issue = MaterialIssue.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(issue.store_id)
    if not allowed:
        return err_resp

    data = request.json or {}
    user_id = get_jwt_identity()
    user_name = "Inventory Manager"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj:
        user_name = user_obj.name

    try:
        issue = update_material_issue_bag(id, data, user_id=user_id, user_name=user_name)
        return jsonify({
            'message': f"Morning handover bag {issue.issue_number} updated successfully.",
            'issue': issue.to_dict()
        })
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to update bag {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update bag due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/issues/<int:id>', methods=['DELETE'])
@permission_required('inventory:write')
def delete_material_issue(id):
    issue = MaterialIssue.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(issue.store_id)
    if not allowed:
        return err_resp

    user_id = get_jwt_identity()
    user_name = "User"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj: user_name = user_obj.name

    try:
        res = cancel_material_issue(id, user_id=user_id, user_name=user_name)
        return jsonify(res), 200
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to delete dispatch {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete dispatch due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/issues/<int:id>/settle', methods=['POST'])
@permission_required('inventory:write')
def settle_issue_bag(id):
    issue = MaterialIssue.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(issue.store_id)
    if not allowed:
        return err_resp

    data = request.json or {}
    user_id = get_jwt_identity()
    user_name = "Inventory Manager"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj:
        user_name = user_obj.name

    try:
        issue = settle_engineer_bag(id, data, user_id=user_id, user_name=user_name)
        msg = f"Engineer bag {issue.issue_number} partially settled. Retained items remain in active bag float." if issue.status == 'PARTIALLY_SETTLED' else f"Engineer bag {issue.issue_number} settled and finalized successfully."
        return jsonify({
            'message': msg,
            'issue': issue.to_dict()
        })
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to settle engineer bag {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to settle engineer bag due to an internal server error', 'message': 'Internal Server Error'}), 500

# --- 18d. Reseller Stock Expenses & Consumption Engine ---
@inventory_bp.route('/reseller-expenses', methods=['GET'])
@jwt_required()
def get_reseller_stock_expenses():
    """
    Calculates reseller-wise company stock expenses:
    Total materials/hardware consumed, total value in INR, breakdown of items, and recent issues.
    E.g.: 'Reseller 1 consumed 75,555 worth item or stock'
    """
    operators = Operator.query.filter_by(is_deleted=False).order_by(Operator.name.asc()).all()
    all_issues = MaterialIssue.query.filter_by(target_type='RESELLER', status='ISSUED').all()
    all_returns = MaterialReturn.query.filter_by(target_type='RESELLER').all()

    total_company_stock_expense = 0.0
    reseller_summaries = []

    for op in operators:
        op_issues = [i for i in all_issues if i.reseller_id == op.id or (i.reseller_name and i.reseller_name.lower() == op.name.lower())]
        op_returns = [r for r in all_returns if r.reseller_id == op.id or (r.reseller_name and r.reseller_name.lower() == op.name.lower())]

        gross_value = sum(i.total_amount for i in op_issues)
        
        returned_value = 0.0
        for r in op_returns:
            mat = r.material
            price = float(mat.unit_price if mat and mat.unit_price else 0.0)
            returned_value += (r.quantity * price)

        net_expense = max(0.0, gross_value - returned_value)
        total_company_stock_expense += net_expense

        materials_map = {}
        total_units = 0
        for i in op_issues:
            for it in i.items:
                m_name = it.material.name if it.material else 'Unknown Material'
                m_unit = it.material.unit if it.material else 'pcs'
                total_units += it.quantity
                if m_name not in materials_map:
                    materials_map[m_name] = {'name': m_name, 'unit': m_unit, 'quantity': 0, 'total_value': 0.0}
                materials_map[m_name]['quantity'] += it.quantity
                materials_map[m_name]['total_value'] += it.total_price

        reseller_summaries.append({
            'reseller_id': op.id,
            'operator_code': op.operator_code,
            'name': op.name,
            'phone': op.phone or '',
            'area': op.area or '',
            'contact_person': op.contact_person or '',
            'issues_count': len(op_issues),
            'returns_count': len(op_returns),
            'total_units_issued': total_units,
            'gross_issued_value': round(gross_value, 2),
            'returned_value': round(returned_value, 2),
            'net_stock_expense': round(net_expense, 2),
            'materials_breakdown': list(materials_map.values()),
            'recent_issues': [i.to_dict() for i in sorted(op_issues, key=lambda x: x.created_at or datetime.min, reverse=True)[:5]]
        })

    reseller_summaries.sort(key=lambda x: x['net_stock_expense'], reverse=True)

    return jsonify({
        'total_company_reseller_expense': round(total_company_stock_expense, 2),
        'active_resellers_count': len(operators),
        'resellers_with_stock_count': sum(1 for r in reseller_summaries if r['net_stock_expense'] > 0),
        'resellers': reseller_summaries
    })

# --- 19. Stock Adjustments ---
@inventory_bp.route('/adjustments', methods=['GET'])
@jwt_required()
def get_adjustments():
    adjs = StockAdjustment.query.order_by(StockAdjustment.created_at.desc()).all()
    return jsonify([a.to_dict() for a in adjs])

@inventory_bp.route('/adjustments', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_adjustment():
    data = request.json or {}
    store_id = data.get('store_id')
    allowed, err_resp = enforce_store_access(store_id)
    if not allowed:
        return err_resp

    user_id = get_jwt_identity()
    user_name = "Admin"
    user_obj = User.query.get(user_id) if user_id else None
    if user_obj: user_name = user_obj.name

    try:
        adj = process_stock_adjustment(data, user_id=user_id, user_name=user_name)
        return jsonify({'message': 'Stock adjustment saved successfully', 'adjustment': adj.to_dict()}), 201
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Stock adjustment failed: {e}", exc_info=True)
        return jsonify({'error': 'Stock adjustment failed due to an internal server error', 'message': 'Internal Server Error'}), 500

@inventory_bp.route('/adjustments/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('inventory:write')
def update_adjustment(id):
    adj = StockAdjustment.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(adj.store_id)
    if not allowed:
        return err_resp

    data = request.json or {}
    if 'reason' in data:
        adj.reason = data['reason']
    if 'notes' in data:
        adj.notes = data['notes']
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to update adjustment: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update adjustment'}), 500
    return jsonify({'success': True, 'message': 'Adjustment updated successfully', 'adjustment': adj.to_dict()})

@inventory_bp.route('/adjustments/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_adjustment(id):
    adj = StockAdjustment.query.get_or_404(id)
    allowed, err_resp = enforce_store_access(adj.store_id)
    if not allowed:
        return err_resp

    stk = Stock.query.filter_by(material_id=adj.material_id, store_id=adj.store_id).first()
    if stk:
        stk.quantity = adj.old_quantity
    anum = adj.adjustment_number
    db.session.delete(adj)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to delete adjustment: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete adjustment'}), 500
    return jsonify({'success': True, 'message': f'Adjustment {anum} reverted and deleted successfully'})

# --- 20. Stock Ledger / Transactions ---
@inventory_bp.route('/transactions', methods=['GET'])
@jwt_required()
def get_transactions():
    mat_id = request.args.get('material_id')
    store_id = request.args.get('store_id')
    tx_type = request.args.get('type')

    query = StockTransaction.query
    if mat_id: query = query.filter_by(material_id=mat_id)
    if store_id: query = query.filter_by(store_id=store_id)
    if tx_type: query = query.filter_by(transaction_type=tx_type.upper())

    txs = query.order_by(StockTransaction.created_at.desc()).limit(100).all()
    return jsonify([t.to_dict() for t in txs])

# --- 25. Audit Logs ---
@inventory_bp.route('/audit-logs', methods=['GET'])
@jwt_required()
def get_audit_logs():
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(100).all()
    return jsonify([l.to_dict() for l in logs])

# --- 26. Reports ---
@inventory_bp.route('/reports', methods=['GET'])
@jwt_required()
def get_reports():
    report_type = request.args.get('type', 'current_stock')

    if report_type == 'current_stock':
        stocks = Stock.query.all()
        return jsonify([s.to_dict() for s in stocks])
    elif report_type == 'low_stock':
        stocks = Stock.query.all()
        return jsonify([s.to_dict() for s in stocks if s.quantity <= s.min_stock])
    elif report_type == 'out_of_stock':
        stocks = Stock.query.filter_by(quantity=0).all()
        return jsonify([s.to_dict() for s in stocks])
    elif report_type == 'stock_ledger':
        txs = StockTransaction.query.order_by(StockTransaction.created_at.desc()).limit(200).all()
        return jsonify([t.to_dict() for t in txs])
    else:
        return jsonify({'error': 'Invalid report type'}), 400

# --- Auxiliary Endpoints ---

@inventory_bp.route('/customers', methods=['GET'])
@jwt_required()
def get_customers():
    q = request.args.get('q', '').strip()
    query = Customer.query
    if q:
        search = f"%{q}%"
        query = query.filter((Customer.name.ilike(search)) | (Customer.customer_id.ilike(search)) | (Customer.phone.ilike(search)))
    customers = query.order_by(Customer.name.asc()).limit(150).all()
    return jsonify([{'id': c.id, 'customer_id': c.customer_id, 'name': c.name, 'phone': c.phone, 'email': c.email or '', 'address': c.address or ''} for c in customers])

# --- 360-Degree Immutable Serial Audit History Endpoint ---
@inventory_bp.route('/serials/<string:serial_number>/audit-history', methods=['GET'])
@jwt_required()
def get_serial_audit_history(serial_number):
    ms = MaterialSerial.query.filter_by(serial_number=serial_number).first_or_404()
    logs = AuditLog.query.filter(AuditLog.details.like(f'%{serial_number}%')).order_by(AuditLog.timestamp.desc()).all()
    
    return jsonify({
        'serial': ms.to_dict(),
        'history': [l.to_dict() for l in logs]
    })

# --- Report Lost Hardware Endpoint ---
@inventory_bp.route('/serials/<int:id>/report-loss', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def report_lost_serial(id):
    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'
    
    data = request.json or {}
    notes = data.get('notes', 'Item reported lost during transit/field operation')
    
    ms = MaterialSerial.query.get_or_404(id)
    ms.status = 'LOST'
    
    log_audit(user_id, user_name, 'UPDATE', 'MATERIAL_SERIAL', ms.id, new_val={'status': 'LOST', 'notes': notes})
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Inventory Error] Failed to report lost serial: {e}", exc_info=True)
        return jsonify({'error': 'Failed to report lost serial'}), 500
    
    return jsonify({
        'success': True,
        'message': f'Serial {ms.serial_number} reported lost. Loss write-off record logged.',
        'serial': ms.to_dict()
    }), 200

# ==============================================================================
# --- 37. Barcode Asset Tag Manager Endpoints ---
# ==============================================================================

@inventory_bp.route('/barcode-batches/reconcile', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def trigger_barcode_reconciliation():
    """Explicitly trigger the Reconciliation Engine to sync pending tags with inwarded stock."""
    ensure_barcode_tags_schema()
    res = reconcile_barcode_tags_with_inventory()
    return jsonify({
        'success': True,
        'message': f"Reconciliation complete: {res.get('reconciled_count', 0)} tags synchronized.",
        **res
    })

@inventory_bp.route('/barcode-batches/summary-kpis', methods=['GET'])
@jwt_required()
def get_barcode_batches_kpis():
    """Returns top-level KPI metrics for Barcode Asset Tag Manager."""
    ensure_barcode_tags_schema()
    reconcile_barcode_tags_with_inventory()
    batches = BarcodeBatch.query.all()
    total_batches = len(batches)
    total_tags = sum(b.total_quantity or 0 for b in batches)
    total_inwarded = sum(b.used_count or 0 for b in batches)
    total_voided = sum(b.void_count or 0 for b in batches)
    total_pending = max(0, total_tags - total_inwarded - total_voided)

    return jsonify({
        'total_batches': total_batches,
        'total_tags_generated': total_tags,
        'total_inwarded_green': total_inwarded,
        'total_pending_red': total_pending,
        'total_voided_gray': total_voided
    })

@inventory_bp.route('/barcode-batches', methods=['GET'])
@jwt_required()
def get_barcode_batches():
    """List barcode batches with filtering, search, and pagination."""
    ensure_barcode_tags_schema()
    reconcile_barcode_tags_with_inventory()
    material_id = request.args.get('material_id')
    store_id = request.args.get('store_id')
    status_filter = request.args.get('status')
    search = (request.args.get('search') or '').strip().lower()

    query = BarcodeBatch.query.order_by(BarcodeBatch.created_at.desc())

    if material_id:
        query = query.filter_by(material_id=int(material_id))
    if store_id:
        query = query.filter_by(store_id=int(store_id))

    batches = query.all()

    # Apply search filter
    if search:
        batches = [
            b for b in batches
            if search in (b.batch_number or '').lower()
            or (b.material and search in (b.material.name or '').lower())
            or (b.notes and search in (b.notes or '').lower())
        ]

    # Apply status filter
    if status_filter == 'COMPLETED':
        batches = [b for b in batches if b.pending_count == 0 and b.used_count > 0]
    elif status_filter == 'PENDING':
        batches = [b for b in batches if b.pending_count > 0]
    elif status_filter == 'VOIDED':
        batches = [b for b in batches if b.void_count > 0]

    return jsonify({
        'count': len(batches),
        'items': [b.to_dict(include_tags=False) for b in batches]
    })

@inventory_bp.route('/barcode-batches', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def create_new_barcode_batch():
    """Create a new batch of pre-printed barcode tags."""
    ensure_barcode_tags_schema()
    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'

    data = request.json or {}
    material_id = data.get('material_id')
    quantity = data.get('quantity')
    store_id = data.get('store_id')
    notes = data.get('notes')

    if not material_id:
        return jsonify({'error': 'material_id is required'}), 400
    if not quantity:
        return jsonify({'error': 'quantity is required'}), 400

    try:
        batch = create_barcode_batch(
            material_id=int(material_id),
            quantity=int(quantity),
            store_id=int(store_id) if store_id else None,
            notes=notes,
            user_id=user_id,
            user_name=user_name
        )
        return jsonify({
            'success': True,
            'message': f"Batch '{batch.batch_number}' generated successfully with {batch.total_quantity} tags.",
            'batch': batch.to_dict(include_tags=True)
        }), 201
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to create barcode batch: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create barcode batch'}), 500

@inventory_bp.route('/barcode-batches/<int:id>', methods=['GET'])
@jwt_required()
def get_barcode_batch_detail(id):
    """Retrieve full batch details including tags for the Virtual Color Board."""
    ensure_barcode_tags_schema()
    reconcile_barcode_tags_with_inventory()
    batch = BarcodeBatch.query.get_or_404(id)
    return jsonify({
        'batch': batch.to_dict(include_tags=True)
    })

@inventory_bp.route('/barcode-batches/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('inventory:write')
def delete_barcode_batch_endpoint(id):
    """Delete / Cancel a barcode batch."""
    ensure_barcode_tags_schema()
    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'

    try:
        delete_barcode_batch(id, user_id=user_id, user_name=user_name)
        return jsonify({
            'success': True,
            'message': 'Barcode batch deleted successfully.'
        })
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to delete barcode batch {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete barcode batch'}), 500

@inventory_bp.route('/barcode-batches/<int:id>/reprint', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def reprint_barcode_batch(id):
    """
    Record reprint event and return printable tag list.
    Body: { scope: 'all' | 'pending' | 'selected', tag_ids: [...] }
    """
    ensure_barcode_tags_schema()
    batch = BarcodeBatch.query.get_or_404(id)
    data = request.json or {}
    scope = data.get('scope', 'all')
    tag_ids = data.get('tag_ids', [])

    if scope == 'pending':
        target_tags = [t for t in batch.tags if t.status == 'PENDING']
    elif scope == 'selected' and tag_ids:
        target_tags = [t for t in batch.tags if t.id in tag_ids]
    else:
        target_tags = [t for t in batch.tags if t.status != 'VOIDED']

    record_reprint_barcode_tags(batch.id, [t.id for t in target_tags])

    return jsonify({
        'success': True,
        'batch_number': batch.batch_number,
        'material_name': batch.material.name if batch.material else 'Hardware Item',
        'tags_count': len(target_tags),
        'tags': [t.to_dict() for t in target_tags]
    })

@inventory_bp.route('/barcode-tags/<int:id>/void', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def void_single_tag(id):
    """Mark a barcode tag VOID (sticker damaged, ruined, or lost before inward)."""
    ensure_barcode_tags_schema()
    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'

    data = request.json or {}
    reason = data.get('reason', 'Label damaged or lost before inward entry')

    try:
        tag = void_barcode_tag(id, reason=reason, user_id=user_id, user_name=user_name)
        return jsonify({
            'success': True,
            'message': f"Tag '{tag.tag_number}' marked as VOIDED.",
            'tag': tag.to_dict()
        })
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to void tag {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to void tag'}), 500

@inventory_bp.route('/barcode-tags/<int:id>/reactivate', methods=['POST'])
@jwt_required()
@permission_required('inventory:write')
def reactivate_single_tag(id):
    """Reactivate a voided tag back to PENDING."""
    ensure_barcode_tags_schema()
    user_id = get_jwt_identity()
    user_obj = User.query.get(user_id) if user_id else None
    user_name = user_obj.name if user_obj else 'System'

    try:
        tag = reactivate_barcode_tag(id, user_id=user_id, user_name=user_name)
        return jsonify({
            'success': True,
            'message': f"Tag '{tag.tag_number}' reactivated back to PENDING.",
            'tag': tag.to_dict()
        })
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[Inventory Error] Failed to reactivate tag {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to reactivate tag'}), 500

@inventory_bp.route('/barcode-tags/pending', methods=['GET'])
@jwt_required()
def get_pending_barcode_tags():
    """Retrieve all unused/pending pre-printed tags for quick import into GRN receiving."""
    ensure_barcode_tags_schema()
    material_id = request.args.get('material_id')
    query = BarcodeTag.query.filter_by(status='PENDING')
    if material_id:
        query = query.filter_by(material_id=int(material_id))

    tags = query.order_by(BarcodeTag.id.asc()).limit(500).all()
    return jsonify({
        'count': len(tags),
        'tags': [t.to_dict() for t in tags]
    })


