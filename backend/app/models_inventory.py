from app import db
from app.utils_time import format_iso_ist, today_ist
from datetime import datetime, date
import json

class BaseModel(db.Model):
    __abstract__ = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

# --- 1. Material Category ---
class MaterialCategory(BaseModel):
    __tablename__ = 'categories'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    code = db.Column(db.String(50), unique=True, nullable=False)
    category_type = db.Column(db.String(50), default='consumable') # 'consumable', 'fixed_asset'
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default='active') # 'active', 'inactive'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    materials = db.relationship('Material', backref='category_rel', lazy=True)

    def to_dict(self):
        cat_type = self.category_type or 'consumable'
        return {
            'id': self.id,
            'name': self.name,
            'code': self.code,
            'category_type': cat_type,
            'type': cat_type,
            'description': self.description,
            'status': self.status,
            'material_count': len(self.materials) if self.materials else 0,
            'created_at': format_iso_ist(self.created_at)
        }

# --- 2. Vendor ---
class InventoryVendor(BaseModel):
    __tablename__ = 'inventory_vendors'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    contact_person = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    email = db.Column(db.String(100))
    address = db.Column(db.Text)
    gst_number = db.Column(db.String(50))
    default_warranty_terms = db.Column(db.String(255), nullable=True)
    notes = db.Column(db.Text)
    status = db.Column(db.String(20), default='active') # 'active', 'inactive'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'contact_person': self.contact_person,
            'phone': self.phone,
            'email': self.email,
            'address': self.address,
            'gst_number': self.gst_number,
            'default_warranty_terms': getattr(self, 'default_warranty_terms', '') or '',
            'notes': self.notes,
            'status': self.status,
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at)
        }

# --- 3. Store ---
class Store(BaseModel):
    __tablename__ = 'stores'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(50), unique=True, nullable=False)
    store_type = db.Column(db.String(50), default='Main Warehouse') # 'Main Warehouse', 'Regional Store', 'Sub-Store', 'Transit / Van'
    parent_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    location = db.Column(db.String(200))
    storekeeper = db.Column(db.String(100))
    contact = db.Column(db.String(50))
    status = db.Column(db.String(20), default='active') # 'active', 'inactive'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    parent_rel = db.relationship('Store', remote_side=[id], backref='sub_stores', lazy=True)
    stocks = db.relationship('Stock', backref='store_rel', lazy=True)

    @property
    def total_stock(self):
        return sum(s.quantity for s in self.stocks) if self.stocks else 0

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'code': self.code,
            'type': self.store_type or 'Main Warehouse',
            'store_type': self.store_type or 'Main Warehouse',
            'parent_id': self.parent_id,
            'parent_store': self.parent_rel.name if self.parent_rel else 'None (Primary)',
            'incharge': self.storekeeper or 'None',
            'storekeeper': self.storekeeper or 'None',
            'location': self.location or 'None',
            'contact': self.contact,
            'status': self.status,
            'total_stock': self.total_stock,
            'created_at': format_iso_ist(self.created_at)
        }

# --- 3b. Engineer Master ---
class Engineer(BaseModel):
    __tablename__ = 'engineers'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    engineer_code = db.Column(db.String(50), unique=True, nullable=False) # e.g. ENG-001, ENG-002
    name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(100), nullable=True)
    status = db.Column(db.String(20), default='ACTIVE') # ACTIVE, INACTIVE
    department = db.Column(db.String(50), default='Field Operations')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'engineer_code': self.engineer_code,
            'name': self.name,
            'phone': self.phone,
            'email': self.email or '',
            'status': self.status or 'ACTIVE',
            'department': self.department or 'Field Operations',
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at)
        }

# --- 4. Material Master ---
class Material(BaseModel):
    __tablename__ = 'materials'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'), nullable=True)
    category_name = db.Column(db.String(50)) # Fallback string if category entity is optional
    material_type = db.Column(db.String(20), nullable=False, default='consumable') # 'consumable', 'serialized'
    unit = db.Column(db.String(20), nullable=False, default='pcs') # 'meters', 'pcs', 'box', 'set'
    unit_price = db.Column(db.Float, default=0.0)
    min_stock_alert = db.Column(db.Integer, default=10)
    daily_demand = db.Column(db.Float, default=5.0)
    lead_time_days = db.Column(db.Integer, default=7)
    safety_stock = db.Column(db.Integer, default=15)
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default='active')
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    stocks = db.relationship('Stock', backref='material_rel', lazy=True, cascade='all, delete-orphan')
    serials = db.relationship('MaterialSerial', backref='material_rel', lazy=True, cascade='all, delete-orphan')

    @property
    def total_quantity(self):
        return sum(s.quantity for s in self.stocks) if self.stocks else 0

    @property
    def item_code(self):
        return ""

    @item_code.setter
    def item_code(self, val):
        pass

    @property
    def sku(self):
        return ""

    @sku.setter
    def sku(self, val):
        pass

    @property
    def quantity(self):
        return self.total_quantity

    @property
    def safety_threshold(self):
        if self.safety_stock is not None and self.safety_stock > 0:
            return self.safety_stock
        return self.min_stock_alert or 10

    @property
    def reorder_point(self):
        return self.safety_threshold

    def to_dict(self):
        cat_name = self.category_rel.name if self.category_rel else (self.category_name or 'General')
        tot_qty = self.total_quantity
        threshold = self.safety_threshold
        status = 'in_stock'
        if tot_qty == 0:
            status = 'out_of_stock'
        elif tot_qty <= threshold:
            status = 'low_stock'

        store_stocks = {s.store_id: s.quantity for s in self.stocks} if self.stocks else {}
        store_details = [
            {
                'store_id': s.store_id,
                'store_name': s.store_rel.name if s.store_rel else f"Store {s.store_id}",
                'quantity': s.quantity,
                'min_stock': s.min_stock
            }
            for s in self.stocks
        ] if self.stocks else []

        return {
            'id': self.id,
            'name': self.name,
            'category_id': self.category_id,
            'category': cat_name,
            'category_name': cat_name,
            'material_type': self.material_type,
            'type': self.material_type,
            'unit': self.unit,
            'unit_price': self.unit_price,
            'min_stock_alert': threshold,
            'min_stock_level': threshold,
            'safety_stock': threshold,
            'reorder_point': threshold,
            'needs_reorder': tot_qty <= threshold,
            'description': self.description,
            'status': status,
            'is_active': (self.status == 'active') and not bool(getattr(self, 'is_deleted', False)),
            'is_deleted': bool(getattr(self, 'is_deleted', False)),
            'quantity': tot_qty,
            'total_quantity': tot_qty,
            'store_stocks': store_stocks,
            'store_details': store_details,
            'created_at': format_iso_ist(self.created_at)
        }

# Alias for backward compatibility
InventoryItem = Material

# --- 5. Stock (Store Level) ---
class Stock(BaseModel):
    __tablename__ = 'stock'
    __table_args__ = (
        db.UniqueConstraint('material_id', 'store_id', name='uq_material_store'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    quantity = db.Column(db.Integer, default=0, nullable=False)
    min_stock = db.Column(db.Integer, default=5)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def status(self):
        if self.quantity == 0:
            return 'OUT OF STOCK'
        elif self.quantity <= self.min_stock:
            return 'LOW STOCK'
        return 'IN STOCK'

    def to_dict(self):
        return {
            'id': self.id,
            'material_id': self.material_id,
            'material_name': self.material_rel.name if self.material_rel else 'Unknown',
            'material_type': self.material_rel.material_type if self.material_rel else 'consumable',
            'unit': self.material_rel.unit if self.material_rel else 'pcs',
            'store_id': self.store_id,
            'store_name': self.store_rel.name if self.store_rel else 'Unknown',
            'quantity': self.quantity,
            'min_stock': self.min_stock,
            'status': self.status,
            'updated_at': format_iso_ist(self.updated_at)
        }

# --- 6. Serial Tracking ---
class MaterialSerial(BaseModel):
    __tablename__ = 'material_serials'
    __table_args__ = (
        db.Index('idx_serial_number_status_store', 'serial_number', 'status', 'current_store_id'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    serial_number = db.Column(db.String(100), unique=True, nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    current_store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    current_engineer_id = db.Column(db.Integer, db.ForeignKey('engineers.id'), nullable=True)
    current_customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=True)
    ticket_number = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(30), default='IN_STOCK') 
    # Canonical Statuses: 'IN_STOCK', 'ALLOCATED', 'IN_USE', 'RETURNED', 'FAULTY', 'REPAIR', 'SCRAPPED', 'LOST'
    target_type = db.Column(db.String(30), default='POP_LOCATION')
    reseller_id = db.Column(db.Integer, nullable=True)
    reseller_name = db.Column(db.String(150), nullable=True)
    reseller_customer_name = db.Column(db.String(150), nullable=True)
    pop_location = db.Column(db.String(255), nullable=True)
    warranty_months = db.Column(db.Integer, default=0)
    warranty_start_date = db.Column(db.Date, nullable=True)
    warranty_expiry_date = db.Column(db.Date, nullable=True)
    warranty_notes = db.Column(db.String(255), nullable=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey('inventory_vendors.id'), nullable=True)
    vendor_warranty_terms = db.Column(db.String(255), nullable=True)
    grn_id = db.Column(db.Integer, db.ForeignKey('grns.id'), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    received_date = db.Column(db.DateTime, default=datetime.utcnow)
    issue_date = db.Column(db.DateTime, nullable=True)
    consumption_date = db.Column(db.DateTime, nullable=True)
    return_date = db.Column(db.DateTime, nullable=True)
    fault_date = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Optional relationships
    current_store = db.relationship('Store', foreign_keys=[current_store_id], lazy=True)
    current_engineer = db.relationship('Engineer', foreign_keys=[current_engineer_id], lazy=True)
    current_customer = db.relationship('Customer', foreign_keys=[current_customer_id], lazy=True)
    vendor = db.relationship('InventoryVendor', foreign_keys=[vendor_id], lazy=True)
    grn = db.relationship('GRN', foreign_keys=[grn_id], lazy=True)

    @property
    def warranty_days_remaining(self):
        w_expiry = getattr(self, 'warranty_expiry_date', None)
        if w_expiry:
            t = today_ist()
            return (w_expiry - t).days
        return None

    @property
    def warranty_status(self):
        w_expiry = getattr(self, 'warranty_expiry_date', None)
        w_months = getattr(self, 'warranty_months', 0) or 0
        if w_expiry:
            t = today_ist()
            if w_expiry < t:
                return 'EXPIRED'
            elif (w_expiry - t).days <= 30:
                return 'EXPIRING_SOON'
            return 'ACTIVE'
        elif w_months > 0:
            return 'ACTIVE'
        return 'NO_WARRANTY'

    def to_dict(self):
        eng_name = None
        if self.current_engineer_id:
            try:
                eng_rec = Engineer.query.get(self.current_engineer_id)
                if eng_rec:
                    eng_name = eng_rec.name
            except Exception:
                pass
            if not eng_name and self.current_engineer:
                eng_name = self.current_engineer.name

        w_status = self.warranty_status
        vendor_name = self.vendor.name if self.vendor else (self.grn.vendor.name if (self.grn and self.grn.vendor) else None)

        return {
            'id': self.id,
            'serial_number': self.serial_number,
            'material_id': self.material_id,
            'material_name': self.material_rel.name if self.material_rel else 'Unknown',
            'current_store_id': self.current_store_id,
            'current_store_name': self.current_store.name if self.current_store else None,
            'current_engineer_id': self.current_engineer_id,
            'current_engineer_name': eng_name,
            'current_customer_id': self.current_customer_id,
            'current_customer_code': self.current_customer.customer_id if self.current_customer else None,
            'current_customer_name': self.current_customer.name if self.current_customer else None,
            'current_customer_phone': self.current_customer.phone if self.current_customer else None,
            'current_customer_address': self.current_customer.address if self.current_customer else None,
            'target_type': self.target_type or 'POP_LOCATION',
            'pop_location': getattr(self, 'pop_location', None) or '',
            'reseller_id': self.reseller_id,
            'reseller_name': self.reseller_name,
            'reseller_customer_name': self.reseller_customer_name,
            'vendor_id': self.vendor_id,
            'vendor_name': vendor_name,
            'vendor_warranty_terms': getattr(self, 'vendor_warranty_terms', '') or '',
            'grn_id': self.grn_id,
            'grn_number': self.grn.grn_number if self.grn else None,
            'warranty_months': getattr(self, 'warranty_months', 0) or 0,
            'warranty_start_date': format_iso_ist(getattr(self, 'warranty_start_date', None)),
            'warranty_expiry_date': format_iso_ist(getattr(self, 'warranty_expiry_date', None)),
            'warranty_notes': getattr(self, 'warranty_notes', '') or '',
            'warranty_status': w_status,
            'warranty_days_remaining': self.warranty_days_remaining,
            'notes': self.notes,
            'ticket_number': self.ticket_number,
            'status': 'ALLOCATED' if self.status == 'ISSUED' else self.status,
            'raw_status': self.status,
            'received_date': format_iso_ist(self.received_date),
            'issue_date': format_iso_ist(self.issue_date),
            'consumption_date': format_iso_ist(self.consumption_date),
            'return_date': format_iso_ist(self.return_date),
            'fault_date': format_iso_ist(self.fault_date)
        }

# --- 7. Purchase Orders ---
class PurchaseOrder(BaseModel):
    __tablename__ = 'purchase_orders'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    po_number = db.Column(db.String(50), unique=True, nullable=False)
    vendor_id = db.Column(db.Integer, db.ForeignKey('inventory_vendors.id'), nullable=False)
    delivery_store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    expected_delivery = db.Column(db.Date)
    gst_percent = db.Column(db.Float, default=18.0)
    notes = db.Column(db.Text)
    status = db.Column(db.String(30), default='DRAFT') # DRAFT, PENDING, APPROVED, PARTIALLY_RECEIVED, RECEIVED, CANCELLED
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    vendor = db.relationship('InventoryVendor', lazy=True)
    delivery_store = db.relationship('Store', lazy=True)
    items = db.relationship('PurchaseOrderItem', backref='po_rel', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        subtotal = sum(i.quantity * i.unit_price for i in self.items) if self.items else 0.0
        tax = subtotal * (self.gst_percent / 100.0)
        total = subtotal + tax
        return {
            'id': self.id,
            'po_number': self.po_number,
            'vendor_id': self.vendor_id,
            'vendor_name': self.vendor.name if self.vendor else 'Unknown',
            'delivery_store_id': self.delivery_store_id,
            'delivery_store_name': self.delivery_store.name if self.delivery_store else 'Unknown',
            'expected_delivery': format_iso_ist(self.expected_delivery),
            'gst_percent': self.gst_percent,
            'subtotal': subtotal,
            'tax': tax,
            'total': total,
            'notes': self.notes,
            'status': self.status,
            'items': [i.to_dict() for i in self.items] if self.items else [],
            'created_at': format_iso_ist(self.created_at)
        }

class PurchaseOrderItem(BaseModel):
    __tablename__ = 'purchase_order_items'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    po_id = db.Column(db.Integer, db.ForeignKey('purchase_orders.id'), nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    received_quantity = db.Column(db.Integer, default=0)
    unit_price = db.Column(db.Float, default=0.0)
    tax = db.Column(db.Float, default=0.0)

    material = db.relationship('Material', lazy=True)

    def to_dict(self):
        total = (self.quantity * self.unit_price) + self.tax
        return {
            'id': self.id,
            'po_id': self.po_id,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown',
            'material_type': self.material.material_type if self.material else 'consumable',
            'unit': self.material.unit if self.material else 'pcs',
            'quantity': self.quantity,
            'received_quantity': self.received_quantity,
            'unit_price': self.unit_price,
            'tax': self.tax,
            'total': total
        }

# --- 8. Goods Receipt Note (GRN) ---
class GRN(BaseModel):
    __tablename__ = 'grns'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    grn_number = db.Column(db.String(50), unique=True, nullable=False)
    receiving_company = db.Column(db.String(50), default='Joitex') # 'Joitex', 'Spacelink'
    po_id = db.Column(db.Integer, db.ForeignKey('purchase_orders.id'), nullable=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey('inventory_vendors.id'), nullable=False)
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    invoice_number = db.Column(db.String(50))
    invoice_date = db.Column(db.Date)
    subtotal = db.Column(db.Float, default=0.0)
    has_gst = db.Column(db.Boolean, default=False)
    gst_rate = db.Column(db.Float, default=0.0)
    gst_amount = db.Column(db.Float, default=0.0)
    total_amount = db.Column(db.Float, default=0.0)
    physical_invoice_total = db.Column(db.Float, default=0.0)
    is_verified = db.Column(db.Boolean, default=False)
    received_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    po = db.relationship('PurchaseOrder', lazy=True)
    vendor = db.relationship('InventoryVendor', lazy=True)
    store = db.relationship('Store', lazy=True)
    receiver = db.relationship('User', lazy=True)
    items = db.relationship('GRNItem', backref='grn_rel', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        receiver_name = 'System'
        if self.receiver:
            try:
                receiver_name = getattr(self.receiver, 'name', None) or getattr(self.receiver, 'username', None) or 'System'
            except Exception:
                receiver_name = 'System'

        po_num = None
        if self.po:
            try:
                po_num = getattr(self.po, 'po_number', None)
            except Exception:
                po_num = None

        vendor_nm = 'Unknown'
        if self.vendor:
            try:
                vendor_nm = getattr(self.vendor, 'name', 'Unknown') or 'Unknown'
            except Exception:
                vendor_nm = 'Unknown'

        store_nm = 'Unknown'
        if self.store:
            try:
                store_nm = getattr(self.store, 'name', 'Unknown') or 'Unknown'
            except Exception:
                store_nm = 'Unknown'

        items_list = []
        calc_subtotal = 0.0
        calc_gst = 0.0
        if self.items:
            for item in self.items:
                try:
                    d_item = item.to_dict()
                    items_list.append(d_item)
                    qty = float(getattr(item, 'quantity', 0) or 0)
                    u_price = float(getattr(item, 'unit_price', 0.0) or 0.0)
                    t_price = float(getattr(item, 'total_price', 0.0) or (qty * u_price))
                    g_rate = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                    g_amt = round(t_price * (g_rate / 100.0), 2)
                    calc_subtotal += t_price
                    calc_gst += g_amt
                except Exception:
                    pass

        sub_val = float(getattr(self, 'subtotal', 0.0) or 0.0)
        if sub_val <= 0 and calc_subtotal > 0:
            sub_val = round(calc_subtotal, 2)

        gst_val = float(getattr(self, 'gst_amount', 0.0) or 0.0)
        if gst_val <= 0 and calc_gst > 0:
            gst_val = round(calc_gst, 2)

        has_gst_val = bool(getattr(self, 'has_gst', False)) or (gst_val > 0)

        effective_rate = float(getattr(self, 'gst_rate', 0.0) or 0.0)
        if effective_rate <= 0 and sub_val > 0 and gst_val > 0:
            effective_rate = round((gst_val / sub_val) * 100.0, 2)

        tot_val = float(getattr(self, 'total_amount', 0.0) or 0.0)
        if gst_val > 0 and (tot_val <= sub_val or tot_val == 0.0):
            tot_val = round(sub_val + gst_val, 2)
        elif sub_val > 0 and tot_val == 0.0:
            tot_val = round(sub_val + gst_val, 2)

        phys_val = float(getattr(self, 'physical_invoice_total', 0.0) or 0.0)
        if gst_val > 0 and (phys_val <= sub_val or phys_val == 0.0):
            phys_val = tot_val

        return {
            'id': self.id,
            'grn_number': self.grn_number,
            'receiving_company': getattr(self, 'receiving_company', 'Joitex') or 'Joitex',
            'po_id': self.po_id,
            'po_number': po_num,
            'vendor_id': self.vendor_id,
            'vendor_name': vendor_nm,
            'store_id': self.store_id,
            'store_name': store_nm,
            'invoice_number': self.invoice_number,
            'invoice_date': format_iso_ist(self.invoice_date),
            'subtotal': sub_val,
            'has_gst': has_gst_val,
            'gst_rate': effective_rate,
            'gst_amount': gst_val,
            'total_amount': tot_val,
            'physical_invoice_total': phys_val,
            'is_verified': bool(getattr(self, 'is_verified', False)),
            'received_by': self.received_by,
            'receiver_name': receiver_name,
            'notes': self.notes,
            'items': items_list,
            'created_at': format_iso_ist(self.created_at)
        }

class GRNItem(BaseModel):
    __tablename__ = 'grn_items'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    grn_id = db.Column(db.Integer, db.ForeignKey('grns.id'), nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit_price = db.Column(db.Float, default=0.0)
    total_price = db.Column(db.Float, default=0.0)
    gst_rate = db.Column(db.Float, default=0.0)
    warranty_months = db.Column(db.Integer, default=0)
    warranty_start_date = db.Column(db.Date, nullable=True)
    warranty_expiry_date = db.Column(db.Date, nullable=True)
    vendor_warranty_terms = db.Column(db.String(255), nullable=True)
    warranty_notes = db.Column(db.String(255), nullable=True)
    condition = db.Column(db.String(20), default='GOOD') # GOOD, DAMAGED, FAULTY
    serials_json = db.Column(db.Text) # JSON list of serials

    material = db.relationship('Material', lazy=True)

    @property
    def serials(self):
        try: return json.loads(self.serials_json) if self.serials_json else []
        except: return []

    def to_dict(self):
        u_price = getattr(self, 'unit_price', 0.0) or 0.0
        qty = getattr(self, 'quantity', 1) or 1
        t_price = getattr(self, 'total_price', 0.0) or round(qty * u_price, 2)
        w_expiry = getattr(self, 'warranty_expiry_date', None)
        w_start = getattr(self, 'warranty_start_date', None)
        w_months = getattr(self, 'warranty_months', 0) or 0
        g_rate = getattr(self, 'gst_rate', 0.0) or 0.0
        gst_amt = round(t_price * (g_rate / 100.0), 2)
        total_tax = round(t_price + gst_amt, 2)

        mat_name = 'Unknown'
        mat_type = 'consumable'
        mat_unit = 'pcs'
        if self.material:
            try:
                mat_name = getattr(self.material, 'name', 'Unknown') or 'Unknown'
                mat_type = getattr(self.material, 'material_type', 'consumable') or 'consumable'
                mat_unit = getattr(self.material, 'unit', 'pcs') or 'pcs'
            except Exception:
                pass

        return {
            'id': self.id,
            'grn_id': self.grn_id,
            'material_id': self.material_id,
            'material_name': mat_name,
            'material_type': mat_type,
            'unit': mat_unit,
            'quantity': qty,
            'unit_price': u_price,
            'total_price': t_price,
            'gst_rate': g_rate,
            'gst_amount': gst_amt,
            'total_with_tax': total_tax,
            'warranty_months': w_months,
            'warranty_start_date': format_iso_ist(w_start),
            'warranty_expiry_date': format_iso_ist(w_expiry),
            'vendor_warranty_terms': getattr(self, 'vendor_warranty_terms', '') or '',
            'warranty_notes': getattr(self, 'warranty_notes', '') or '',
            'condition': self.condition,
            'serials': self.serials
        }

# --- 9. Requisition ---
class Requisition(BaseModel):
    __tablename__ = 'requisitions'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    request_number = db.Column(db.String(50), unique=True, nullable=False)
    requesting_store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    supply_store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    priority = db.Column(db.String(20), default='NORMAL') # LOW, NORMAL, HIGH, URGENT
    requested_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    requested_by_name = db.Column(db.String(100)) # Fallback if user model doesn't match
    notes = db.Column(db.Text)
    status = db.Column(db.String(20), default='PENDING') # DRAFT, PENDING, APPROVED, REJECTED, ISSUED, COMPLETED
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    requesting_store = db.relationship('Store', foreign_keys=[requesting_store_id], lazy=True)
    supply_store = db.relationship('Store', foreign_keys=[supply_store_id], lazy=True)
    requester = db.relationship('User', foreign_keys=[requested_by], lazy=True)
    items = db.relationship('RequisitionItem', backref='requisition_rel', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        req_name = self.requester.name if self.requester else (self.requested_by_name or 'Engineer/User')
        return {
            'id': self.id,
            'request_number': self.request_number,
            'requesting_store_id': self.requesting_store_id,
            'requesting_store_name': self.requesting_store.name if self.requesting_store else 'Branch Store',
            'supply_store_id': self.supply_store_id,
            'supply_store_name': self.supply_store.name if self.supply_store else 'Main Office',
            'priority': self.priority,
            'requested_by': self.requested_by,
            'requested_by_name': req_name,
            'engineer_name': req_name,
            'notes': self.notes,
            'status': self.status,
            'items': [i.to_dict() for i in self.items] if self.items else [],
            'created_at': format_iso_ist(self.created_at)
        }

class RequisitionItem(BaseModel):
    __tablename__ = 'requisition_items'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    requisition_id = db.Column(db.Integer, db.ForeignKey('requisitions.id'), nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)

    material = db.relationship('Material', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'requisition_id': self.requisition_id,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown',
            'material_type': self.material.material_type if self.material else 'consumable',
            'quantity': self.quantity
        }

# Maintain StockRequest compatible view/alias if needed
StockRequest = Requisition

# --- 10. Stock Transfer ---
class StockTransfer(BaseModel):
    __tablename__ = 'stock_transfers'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    transfer_number = db.Column(db.String(50), unique=True, nullable=False)
    from_store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    to_store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    performed_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    status = db.Column(db.String(20), default='COMPLETED')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    from_store = db.relationship('Store', foreign_keys=[from_store_id], lazy=True)
    to_store = db.relationship('Store', foreign_keys=[to_store_id], lazy=True)
    performer = db.relationship('User', foreign_keys=[performed_by], lazy=True)
    items = db.relationship('StockTransferItem', backref='transfer_rel', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'transfer_number': self.transfer_number,
            'from_store_id': self.from_store_id,
            'from_store_name': self.from_store.name if self.from_store else 'Unknown',
            'to_store_id': self.to_store_id,
            'to_store_name': self.to_store.name if self.to_store else 'Unknown',
            'performed_by': self.performed_by,
            'performed_by_name': self.performer.name if self.performer else 'System',
            'status': self.status,
            'notes': self.notes,
            'items': [i.to_dict() for i in self.items] if self.items else [],
            'created_at': format_iso_ist(self.created_at)
        }

class StockTransferItem(BaseModel):
    __tablename__ = 'stock_transfer_items'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    transfer_id = db.Column(db.Integer, db.ForeignKey('stock_transfers.id'), nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    serials_json = db.Column(db.Text)

    material = db.relationship('Material', lazy=True)

    @property
    def serials(self):
        try: return json.loads(self.serials_json) if self.serials_json else []
        except: return []

    def to_dict(self):
        return {
            'id': self.id,
            'transfer_id': self.transfer_id,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown',
            'material_type': self.material.material_type if self.material else 'consumable',
            'quantity': self.quantity,
            'unit': self.material.unit if self.material and hasattr(self.material, 'unit') and self.material.unit else 'pcs',
            'serials': self.serials
        }

# --- 11. Stock Outward / Material Issue to Engineer ---
class MaterialIssue(BaseModel):
    __tablename__ = 'material_issues'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    issue_number = db.Column(db.String(50), unique=True, nullable=False) # e.g. ISS-2026-001
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    engineer_id = db.Column(db.Integer, db.ForeignKey('engineers.id'), nullable=False)
    
    # Destination / Target: 'POP_LOCATION', 'RESELLER', 'BUILDING_NAME', 'SETUP_LOCATION'
    target_type = db.Column(db.String(30), nullable=False, default='POP_LOCATION')
    company_customer_id = db.Column(db.Integer, nullable=True)
    company_customer_name = db.Column(db.String(150), nullable=True)
    reseller_id = db.Column(db.Integer, nullable=True) # ID of Operator in Finance module
    reseller_name = db.Column(db.String(150), nullable=True)
    reseller_customer_name = db.Column(db.String(150), nullable=True) # Plain text name of reseller customer
    
    total_amount = db.Column(db.Float, default=0.0) # Total value of goods issued (₹)
    status = db.Column(db.String(20), default='ISSUED') # ISSUED, IN_BAG, PARTIALLY_SETTLED, CANCELLED
    issued_by = db.Column(db.String(100), default='Inventory Manager')
    issue_date = db.Column(db.DateTime, default=datetime.utcnow)
    notes = db.Column(db.Text)
    settlement_history_json = db.Column(db.Text, nullable=True) # JSON list of incremental settlement sessions
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    store = db.relationship('Store', lazy=True)
    engineer = db.relationship('Engineer', lazy=True)
    items = db.relationship('MaterialIssueItem', backref='issue_rel', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        settle_history = []
        if getattr(self, 'settlement_history_json', None):
            try:
                settle_history = json.loads(self.settlement_history_json)
            except Exception:
                settle_history = []

        return {
            'id': self.id,
            'issue_number': self.issue_number,
            'store_id': self.store_id,
            'store_name': self.store.name if self.store else 'Unknown Store',
            'engineer_id': self.engineer_id,
            'engineer_name': self.engineer.name if self.engineer else 'Unknown Engineer',
            'engineer_code': self.engineer.engineer_code if self.engineer else '',
            'engineer_phone': self.engineer.phone if self.engineer else '',
            'target_type': self.target_type or 'POP_LOCATION',
            'destination_details': self.company_customer_name or '',
            'company_customer_id': self.company_customer_id,
            'company_customer_name': self.company_customer_name or '',
            'reseller_id': self.reseller_id,
            'reseller_name': self.reseller_name or '',
            'reseller_customer_name': self.reseller_customer_name or '',
            'total_amount': self.total_amount or 0.0,
            'status': self.status,
            'issued_by': self.issued_by or 'Inventory Manager',
            'issue_date': format_iso_ist(self.issue_date or self.created_at),
            'notes': self.notes or '',
            'settlement_history': settle_history,
            'items': [i.to_dict() for i in self.items] if self.items else [],
            'created_at': format_iso_ist(self.created_at)
        }

class MaterialIssueItem(BaseModel):
    __tablename__ = 'material_issue_items'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    issue_id = db.Column(db.Integer, db.ForeignKey('material_issues.id'), nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit_price = db.Column(db.Float, default=0.0)
    total_price = db.Column(db.Float, default=0.0)
    serials_json = db.Column(db.Text)

    material = db.relationship('Material', lazy=True)

    @property
    def serials(self):
        try:
            return json.loads(self.serials_json) if self.serials_json else []
        except:
            return []

    def to_dict(self):
        return {
            'id': self.id,
            'issue_id': self.issue_id,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown Material',
            'material_type': self.material.material_type if self.material else 'consumable',
            'unit': self.material.unit if self.material else 'pcs',
            'quantity': self.quantity,
            'unit_price': self.unit_price,
            'total_price': self.total_price,
            'serials': self.serials
        }

# --- 18. Faulty Material ---
class FaultyMaterial(BaseModel):
    __tablename__ = 'faulty_materials'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    record_number = db.Column(db.String(50), unique=True, nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    engineer_id = db.Column(db.Integer, db.ForeignKey('engineers.id'), nullable=True)
    serial_number = db.Column(db.String(100), nullable=True)
    quantity = db.Column(db.Integer, default=1)
    status = db.Column(db.String(30), default='REPORTED')
    # REPORTED, UNDER_INSPECTION, APPROVED, REPAIR, REPLACEMENT, SCRAPPED, RESOLVED, REJECTED
    reason = db.Column(db.Text)
    replacement_serial = db.Column(db.String(100), nullable=True)
    replacement_material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=True)
    replacement_notes = db.Column(db.Text, nullable=True)
    reported_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    material = db.relationship('Material', foreign_keys=[material_id], lazy=True)
    replacement_material = db.relationship('Material', foreign_keys=[replacement_material_id], lazy=True)
    store = db.relationship('Store', lazy=True)
    engineer = db.relationship('Engineer', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'record_number': self.record_number,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown Material',
            'store_id': self.store_id,
            'store_name': self.store.name if self.store else 'N/A',
            'engineer_id': self.engineer_id,
            'engineer_name': self.engineer.name if self.engineer else 'N/A',
            'serial_number': self.serial_number,
            'quantity': self.quantity,
            'status': self.status,
            'reason': self.reason,
            'replacement_serial': self.replacement_serial,
            'replacement_material_id': self.replacement_material_id,
            'replacement_material_name': self.replacement_material.name if self.replacement_material else None,
            'replacement_notes': self.replacement_notes,
            'reported_at': format_iso_ist(self.reported_at),
            'updated_at': format_iso_ist(self.updated_at)
        }

# --- 19. Stock Adjustment ---
class StockAdjustment(BaseModel):
    __tablename__ = 'stock_adjustments'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    adjustment_number = db.Column(db.String(50), unique=True, nullable=False)
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    old_quantity = db.Column(db.Integer, nullable=False)
    new_quantity = db.Column(db.Integer, nullable=False)
    adjustment_quantity = db.Column(db.Integer, nullable=False) # e.g. +10 or -10
    reason = db.Column(db.String(100), nullable=False) 
    # Physical stock mismatch, Opening stock, Damaged material, Lost material, Data correction, Inventory audit
    performed_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    store = db.relationship('Store', lazy=True)
    material = db.relationship('Material', lazy=True)
    performer = db.relationship('User', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'adjustment_number': self.adjustment_number,
            'store_id': self.store_id,
            'store_name': self.store.name if self.store else 'Unknown Store',
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown Material',
            'old_quantity': self.old_quantity,
            'new_quantity': self.new_quantity,
            'adjustment_quantity': self.adjustment_quantity,
            'reason': self.reason,
            'performed_by': self.performed_by,
            'performed_by_name': self.performer.name if self.performer else 'System',
            'notes': self.notes,
            'created_at': format_iso_ist(self.created_at)
        }

# --- 19b. Material Returns ---
class MaterialReturn(BaseModel):
    __tablename__ = 'material_returns'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    return_number = db.Column(db.String(50), unique=True, nullable=False)
    engineer_id = db.Column(db.Integer, db.ForeignKey('engineers.id'), nullable=True)
    engineer_name = db.Column(db.String(100), nullable=True)
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=False)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    serial_number = db.Column(db.String(100), nullable=True)
    quantity = db.Column(db.Integer, default=1, nullable=False)
    condition = db.Column(db.String(20), nullable=False) # 'GOOD', 'FAULTY', 'DAMAGED'
    action_taken = db.Column(db.String(100)) # 'RESTOCKED', 'MOVED_TO_FAULTY', 'HELD_AS_DAMAGED'
    target_type = db.Column(db.String(30), default='POP_LOCATION') # 'POP_LOCATION' or 'RESELLER'
    pop_location = db.Column(db.String(255), nullable=True)
    reseller_id = db.Column(db.Integer, nullable=True)
    reseller_name = db.Column(db.String(150), nullable=True)
    reseller_customer_name = db.Column(db.String(150), nullable=True)
    status = db.Column(db.String(30), default='COMPLETED')
    reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    engineer = db.relationship('Engineer', lazy=True)
    store = db.relationship('Store', lazy=True)
    material = db.relationship('Material', lazy=True)

    def to_dict(self):
        eng_name = self.engineer.name if self.engineer else (self.engineer_name or 'N/A')
        return {
            'id': self.id,
            'return_number': self.return_number,
            'engineer_id': self.engineer_id,
            'engineer_name': eng_name,
            'store_id': self.store_id,
            'store_name': self.store.name if self.store else 'N/A',
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown Material',
            'material_type': self.material.material_type if self.material else 'consumable',
            'unit': self.material.unit if self.material else 'pcs',
            'serial_number': self.serial_number,
            'quantity': self.quantity,
            'condition': self.condition,
            'action_taken': self.action_taken,
            'target_type': getattr(self, 'target_type', 'POP_LOCATION') or 'POP_LOCATION',
            'pop_location': getattr(self, 'pop_location', None) or '',
            'reseller_id': getattr(self, 'reseller_id', None),
            'reseller_name': getattr(self, 'reseller_name', None) or '',
            'reseller_customer_name': getattr(self, 'reseller_customer_name', None) or '',
            'status': self.status,
            'reason': self.reason,
            'created_at': format_iso_ist(self.created_at)
        }

# --- 20. Stock Transaction / Immutable Stock Ledger ---
class StockTransaction(BaseModel):
    __tablename__ = 'stock_transactions'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    engineer_id = db.Column(db.Integer, db.ForeignKey('engineers.id'), nullable=True)
    transaction_type = db.Column(db.String(30), nullable=False)
    # OPENING_STOCK, PURCHASE_RECEIPT, TRANSFER_IN, TRANSFER_OUT, REQUISITION_ISSUE, 
    # ENGINEER_ISSUE, CONSUMPTION, RETURN_IN, FAULTY_OUT, FAULTY_IN, ADJUSTMENT_IN, ADJUSTMENT_OUT, SCRAP
    quantity = db.Column(db.Integer, nullable=False) # positive for IN, negative for OUT
    reference_type = db.Column(db.String(50)) # GRN, PO, TRANSFER, ISSUE, CONSUMPTION, RETURN, ADJUSTMENT
    reference_id = db.Column(db.String(100)) # ID or Number
    serial_number = db.Column(db.Text)
    performed_by = db.Column(db.String(100)) # User name or ID
    balance_after = db.Column(db.Integer, default=0)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    material = db.relationship('Material', lazy=True)
    store = db.relationship('Store', lazy=True)
    engineer = db.relationship('Engineer', lazy=True)
    item = db.relationship('Material', foreign_keys=[material_id], lazy=True, overlaps="material") # Compatibility alias

    @property
    def item_id(self):
        return self.material_id

    def to_dict(self):
        return {
            'id': self.id,
            'material_id': self.material_id,
            'item_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown Material',
            'item_name': self.material.name if self.material else 'Unknown Material',
            'store_id': self.store_id,
            'store_name': self.store.name if self.store else 'N/A',
            'engineer_id': self.engineer_id,
            'engineer_name': self.engineer.name if self.engineer else None,
            'transaction_type': self.transaction_type,
            'quantity': self.quantity,
            'reference_type': self.reference_type,
            'reference': self.reference_id or '',
            'reference_id': self.reference_id or '',
            'serial_number': self.serial_number,
            'performed_by': self.performed_by or 'System',
            'balance_after': self.balance_after,
            'notes': self.notes,
            'created_at': format_iso_ist(self.created_at)
        }

# --- 25. Audit Log ---
class AuditLog(BaseModel):
    __tablename__ = 'audit_logs'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    user_name = db.Column(db.String(100))
    action = db.Column(db.String(50), nullable=False) 
    # CREATE, UPDATE, DELETE, APPROVE, REJECT, RECEIVE, TRANSFER, ALLOCATE, ISSUE, CONSUME, RETURN, FAULT, ADJUST
    module = db.Column(db.String(50), default='Inventory')
    record_id = db.Column(db.String(50))
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    ip_address = db.Column(db.String(50))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_name': self.user_name or 'System',
            'action': self.action,
            'module': self.module,
            'record_id': self.record_id,
            'old_value': self.old_value,
            'new_value': self.new_value,
            'ip_address': self.ip_address,
            'timestamp': format_iso_ist(self.timestamp)
        }

# --- 26. Pre-Printed Barcode Asset Tags & Batch Staging ---
class BarcodeBatch(BaseModel):
    __tablename__ = 'barcode_batches'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    batch_number = db.Column(db.String(60), unique=True, nullable=False, index=True)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    total_quantity = db.Column(db.Integer, nullable=False, default=1)
    used_count = db.Column(db.Integer, default=0)
    void_count = db.Column(db.Integer, default=0)
    created_by = db.Column(db.String(100), default='System')
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    material = db.relationship('Material', foreign_keys=[material_id], lazy=True)
    store = db.relationship('Store', foreign_keys=[store_id], lazy=True)
    tags = db.relationship('BarcodeTag', backref='batch', lazy=True, cascade='all, delete-orphan', order_by='BarcodeTag.id.asc()')

    @property
    def pending_count(self):
        tot = self.total_quantity or 0
        used = self.used_count or 0
        void = self.void_count or 0
        return max(0, tot - used - void)

    def to_dict(self, include_tags=False):
        d = {
            'id': self.id,
            'batch_number': self.batch_number,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown Material',
            'material_unit': self.material.unit if self.material else 'pcs',
            'store_id': self.store_id,
            'store_name': self.store.name if self.store else 'All Stores',
            'total_quantity': self.total_quantity,
            'used_count': self.used_count,
            'void_count': self.void_count,
            'pending_count': self.pending_count,
            'created_by': self.created_by or 'System',
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at)
        }
        if include_tags:
            d['tags'] = [t.to_dict() for t in self.tags]
        return d


class BarcodeTag(BaseModel):
    __tablename__ = 'barcode_tags'
    __table_args__ = (
        db.Index('idx_barcode_tag_number', 'tag_number'),
        db.Index('idx_barcode_batch_status', 'batch_id', 'status'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(db.Integer, db.ForeignKey('barcode_batches.id'), nullable=False)
    tag_number = db.Column(db.String(100), unique=True, nullable=False, index=True)
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False)
    status = db.Column(db.String(30), default='PENDING', index=True)  # PENDING, INWARDED, VOIDED
    grn_id = db.Column(db.Integer, db.ForeignKey('grns.id'), nullable=True)
    grn_number = db.Column(db.String(50), nullable=True)
    inward_at = db.Column(db.DateTime, nullable=True)
    inward_by = db.Column(db.String(100), nullable=True)
    print_count = db.Column(db.Integer, default=1)
    last_printed_at = db.Column(db.DateTime, default=datetime.utcnow)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    material = db.relationship('Material', foreign_keys=[material_id], lazy=True)
    grn = db.relationship('GRN', foreign_keys=[grn_id], lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'batch_id': self.batch_id,
            'tag_number': self.tag_number,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else 'Unknown Material',
            'status': self.status or 'PENDING',
            'grn_id': self.grn_id,
            'grn_number': self.grn_number or (self.grn.grn_number if self.grn else None),
            'inward_at': format_iso_ist(self.inward_at) if self.inward_at else None,
            'inward_by': self.inward_by,
            'print_count': self.print_count or 1,
            'last_printed_at': format_iso_ist(self.last_printed_at) if self.last_printed_at else None,
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at)
        }


