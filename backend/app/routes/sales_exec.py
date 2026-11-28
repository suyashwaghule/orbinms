from flask import Blueprint, jsonify, request
from app import db
from app.models import Lead, User
from app.models_sales import BroadbandPlan
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta

sales_exec_bp = Blueprint('sales_exec', __name__)

# --- Stats ---
@sales_exec_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_stats():
    current_user_id = get_jwt_identity()
    
    # My Leads (Open)
    # Open leads are those not converted (installed) or cancelled
    my_leads_open = Lead.query.filter(
        Lead.assigned_to == current_user_id,
        Lead.status.notin_(['installed', 'cancelled'])
    ).count()
    

    


    # Pipeline Chart (Last 4 weeks)
    now = datetime.utcnow()
    labels = []
    new_data = []
    conv_data = []
    for i in range(3, -1, -1):
        start = now - timedelta(days=(i+1)*7)
        end = now - timedelta(days=i*7)
        labels.append(f"Week {4-i}")
        
        n_count = Lead.query.filter(
            Lead.assigned_to == current_user_id,
            Lead.created_at >= start,
            Lead.created_at <= end
        ).count()
        
        new_data.append(n_count)
        


    my_leads_converted = Lead.query.filter(
        Lead.assigned_to == current_user_id,
        Lead.status == 'installed'
    ).count()

    my_leads_total = Lead.query.filter(
        Lead.assigned_to == current_user_id
    ).count()

    return jsonify({
        'kpi': {
            'my_leads_open': my_leads_open,
            'my_leads_converted': my_leads_converted,
            'my_leads_total': my_leads_total
        },
        'pipeline_chart': {
            'labels': labels,
            'datasets': [
                {'label': 'New Leads', 'data': new_data, 'backgroundColor': '#2563eb', 'borderRadius': 4}
            ]
        }
    })

# --- Leads ---
@sales_exec_bp.route('/leads', methods=['GET'])
@jwt_required()
def get_leads():
    current_user_id = get_jwt_identity()
    status = request.args.get('status')
    
    query = Lead.query.filter_by(assigned_to=current_user_id)
    if status:
        # Map frontend badgestatus to backend status if needed, or assume consistent
        if status == 'open':
            query = query.filter(Lead.status.notin_(['installed', 'cancelled']))
        elif status == 'converted':
            query = query.filter_by(status='installed')
        else:
            query = query.filter_by(status=status)
            
    leads = query.order_by(Lead.created_at.desc()).limit(50).all()
    return jsonify([l.to_dict() for l in leads])

@sales_exec_bp.route('/leads', methods=['POST'])
@jwt_required()
def create_lead():
    current_user_id = get_jwt_identity()
    data = request.json
    
    from app.routes.sales import generate_lead_number
    lead_number = generate_lead_number('L')
    
    new_lead = Lead(
        lead_number=lead_number,
        name=data.get('name'),
        email=data.get('email'),
        phone=data.get('phone'),
        address=data.get('address'),
        plan_interest=data.get('plan_interest'),
        status='new',
        source=data.get('source', 'sales_exec'),
        assigned_to=current_user_id,

        notes=data.get('notes')
    )
    
    db.session.add(new_lead)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to create lead'}), 500
    
    return jsonify(new_lead.to_dict()), 201

@sales_exec_bp.route('/leads/<string:id>', methods=['GET'])
@jwt_required()
def get_lead(id):
    current_user_id = get_jwt_identity()
    lead = Lead.query.filter_by(lead_number=id, assigned_to=current_user_id).first_or_404()
    return jsonify(lead.to_dict())

@sales_exec_bp.route('/leads/<string:id>', methods=['PUT'])
@jwt_required()
def update_lead(id):
    current_user_id = get_jwt_identity()
    # allow search by lead_number or id
    lead = Lead.query.filter((Lead.lead_number == id) | (Lead.id == (int(id) if id.isdigit() else -1))).first_or_404()
    data = request.json or {}
    
    if 'name' in data and data['name']:
        lead.name = data['name'].strip()
    if 'phone' in data and data['phone']:
        lead.phone = data['phone'].strip()
    if 'email' in data:
        lead.email = data['email'].strip() if data['email'] else None
    if 'status' in data:
        lead.status = data['status']
    if 'plan_interest' in data:
        lead.plan_interest = data['plan_interest']
    if 'address' in data:
        lead.address = data['address']
    if 'notes' in data:
        lead.notes = data['notes']
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update lead'}), 500
    return jsonify({
        'success': True,
        'message': f'Lead {lead.lead_number} updated successfully',
        'data': lead.to_dict()
    })

@sales_exec_bp.route('/leads/<string:id>', methods=['DELETE'])
@jwt_required()
def delete_lead(id):
    current_user_id = get_jwt_identity()
    lead = Lead.query.filter((Lead.lead_number == id) | (Lead.id == (int(id) if id.isdigit() else -1))).first_or_404()
    lnum = lead.lead_number
    db.session.delete(lead)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to delete lead'}), 500
    return jsonify({
        'success': True,
        'message': f'Lead {lnum} deleted successfully'
    })

@sales_exec_bp.route('/plans', methods=['GET'])
@jwt_required()
def get_plans():
    plans = BroadbandPlan.query.filter_by(is_active=True).all()
    return jsonify([p.to_dict() for p in plans])
