
_payroll_tables_ensured = False

def ensure_payroll_tables():
    """Defensive guard ensuring payroll tables exist in PostgreSQL once per worker process."""
    global _payroll_tables_ensured
    if _payroll_tables_ensured:
        return
    try:
        from app import db
        from app.models_finance import PayrollStaff, MonthlyPayrollRecord
        db.create_all()
        _payroll_tables_ensured = True
    except Exception:
        try:
            from app import db
            db.session.rollback()
        except Exception:
            pass

import os
import re
import json
import calendar
from datetime import datetime, date
from flask import jsonify, request, send_file, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from io import BytesIO, StringIO
import csv

from app import db
from app.models import User
from app.models_inventory import Engineer
from app.models_finance import PayrollStaff, MonthlyPayrollRecord, CompanyExpense
from app.utils_time import now_ist, today_ist, format_iso_ist
from app.routes.auth_utils import permission_required


def generate_salary_voucher_no(expense_date=None):
    """Generate sequential salary voucher code SAL-YYYY-XXXX."""
    year = expense_date.year if expense_date else today_ist().year
    prefix = f"SAL-{year}-"
    
    last_rec = MonthlyPayrollRecord.query.filter(
        MonthlyPayrollRecord.voucher_no.like(f"{prefix}%")
    ).order_by(MonthlyPayrollRecord.id.desc()).first()

    if last_rec and last_rec.voucher_no:
        try:
            last_seq = int(last_rec.voucher_no.split('-')[-1])
            return f"{prefix}{last_seq + 1:04d}"
        except Exception:
            pass

    # Also check CompanyExpense to avoid voucher collision
    last_exp = CompanyExpense.query.filter(
        CompanyExpense.voucher_no.like(f"{prefix}%")
    ).order_by(CompanyExpense.id.desc()).first()

    if last_exp and last_exp.voucher_no:
        try:
            last_seq = int(last_exp.voucher_no.split('-')[-1])
            return f"{prefix}{last_seq + 1:04d}"
        except Exception:
            pass

    return f"{prefix}0001"


def register_payroll_routes(bp):
    """Registers Staff Directory, Attendance, Overtime, Commission and Salary Payroll routes."""

    # =========================================================================
    # 1. STAFF DIRECTORY MANAGEMENT (ADD, EDIT, DELETE, LIST)
    # =========================================================================

    @bp.route('/payroll/staff', methods=['GET'])
    @jwt_required(optional=True)
    def get_payroll_staff():
        """Retrieve active payroll staff members with optional search and department filters."""
        ensure_payroll_tables()
        query = PayrollStaff.query.filter_by(is_deleted=False)

        search = request.args.get('search', '').strip()
        dept = request.args.get('department', '').strip()

        if search:
            pat = f"%{search}%"
            query = query.filter(
                (PayrollStaff.name.ilike(pat)) |
                (PayrollStaff.designation.ilike(pat)) |
                (PayrollStaff.phone.ilike(pat)) |
                (PayrollStaff.account_number.ilike(pat)) |
                (PayrollStaff.bank_name.ilike(pat))
            )

        if dept and dept.lower() != 'all':
            query = query.filter(PayrollStaff.department.ilike(dept))

        staff_list = query.order_by(PayrollStaff.name.asc()).all()
        return jsonify({
            'success': True,
            'staff': [s.to_dict() for s in staff_list],
            'count': len(staff_list)
        }), 200

    @bp.route('/payroll/staff', methods=['POST'])
    @jwt_required()
    @permission_required('finance:write')
    def create_payroll_staff():
        """Create a new staff member in the payroll master with bank account credentials."""
        data = request.get_json(silent=True) or {}

        name = str(data.get('name', '')).strip()
        if not name:
            return jsonify({'success': False, 'error': 'Staff full name is required.'}), 400

        designation = str(data.get('designation', '')).strip() or 'Staff Member'
        department = str(data.get('department', '')).strip() or 'Operations'
        phone = str(data.get('phone', '')).strip()
        email = str(data.get('email', '')).strip()
        
        # Joining date
        joining_date_val = None
        j_date_str = str(data.get('joining_date', '')).strip()
        if j_date_str:
            try:
                joining_date_val = datetime.strptime(j_date_str, '%Y-%m-%d').date()
            except ValueError:
                pass

        try:
            actual_salary = float(data.get('actual_salary', 0.0) or 0.0)
            if actual_salary < 0:
                actual_salary = 0.0
        except ValueError:
            return jsonify({'success': False, 'error': 'Invalid actual salary amount.'}), 400

        try:
            ot_rate = float(data.get('ot_rate_per_hour', 100.0) or 100.0)
        except ValueError:
            ot_rate = 100.0

        bank_name = str(data.get('bank_name', '')).strip()
        account_number = str(data.get('account_number', '')).strip()
        ifsc_code = str(data.get('ifsc_code', '')).strip().upper()
        account_holder_name = str(data.get('account_holder_name', '')).strip() or name

        user_id = data.get('user_id')
        engineer_id = data.get('engineer_id')

        new_staff = PayrollStaff(
            name=name,
            designation=designation,
            department=department,
            phone=phone,
            email=email,
            joining_date=joining_date_val,
            actual_salary=actual_salary,
            ot_rate_per_hour=ot_rate,
            bank_name=bank_name,
            account_number=account_number,
            ifsc_code=ifsc_code,
            account_holder_name=account_holder_name,
            user_id=int(user_id) if user_id else None,
            engineer_id=int(engineer_id) if engineer_id else None,
            is_active=True,
            is_deleted=False
        )

        db.session.add(new_staff)
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Failed to create staff member: {str(e)}'}), 500

        return jsonify({
            'success': True,
            'message': f"Staff member '{name}' created successfully.",
            'staff': new_staff.to_dict()
        }), 201

    @bp.route('/payroll/staff/<int:id>', methods=['GET'])
    @jwt_required()
    def get_staff_detail(id):
        """Retrieve details of a single staff member."""
        staff = PayrollStaff.query.filter_by(id=id, is_deleted=False).first_or_404()
        return jsonify({'success': True, 'staff': staff.to_dict()}), 200

    @bp.route('/payroll/staff/<int:id>', methods=['PUT'])
    @jwt_required()
    @permission_required('finance:write')
    def update_payroll_staff(id):
        """Update staff member profile, compensation or bank details."""
        staff = PayrollStaff.query.filter_by(id=id, is_deleted=False).first_or_404()
        data = request.get_json(silent=True) or {}

        if 'name' in data:
            name = str(data['name']).strip()
            if name:
                staff.name = name

        if 'designation' in data:
            staff.designation = str(data['designation']).strip()

        if 'department' in data:
            staff.department = str(data['department']).strip()

        if 'phone' in data:
            staff.phone = str(data['phone']).strip()

        if 'email' in data:
            staff.email = str(data['email']).strip()

        if 'joining_date' in data:
            j_date = str(data['joining_date']).strip()
            if j_date:
                try:
                    staff.joining_date = datetime.strptime(j_date, '%Y-%m-%d').date()
                except ValueError:
                    pass
            else:
                staff.joining_date = None

        if 'actual_salary' in data:
            try:
                amt = float(data['actual_salary'])
                if amt >= 0:
                    staff.actual_salary = amt
            except ValueError:
                pass

        if 'ot_rate_per_hour' in data:
            try:
                ot = float(data['ot_rate_per_hour'])
                if ot >= 0:
                    staff.ot_rate_per_hour = ot
            except ValueError:
                pass

        if 'bank_name' in data:
            staff.bank_name = str(data['bank_name']).strip()

        if 'account_number' in data:
            staff.account_number = str(data['account_number']).strip()

        if 'ifsc_code' in data:
            staff.ifsc_code = str(data['ifsc_code']).strip().upper()

        if 'account_holder_name' in data:
            staff.account_holder_name = str(data['account_holder_name']).strip()

        if 'is_active' in data:
            staff.is_active = bool(data['is_active'])

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Failed to update staff: {str(e)}'}), 500

        return jsonify({
            'success': True,
            'message': f"Staff member '{staff.name}' updated successfully.",
            'staff': staff.to_dict()
        }), 200

    @bp.route('/payroll/staff/<int:id>', methods=['DELETE'])
    @jwt_required()
    @permission_required('finance:write')
    def delete_payroll_staff(id):
        """Soft-delete a staff member from payroll (removes from active directory & future months)."""
        staff = PayrollStaff.query.filter_by(id=id, is_deleted=False).first_or_404()
        staff.is_deleted = True
        staff.is_active = False
        staff.deleted_at = datetime.utcnow()

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Failed to delete staff member: {str(e)}'}), 500

        return jsonify({
            'success': True,
            'message': f"Staff member '{staff.name}' removed from payroll."
        }), 200

    @bp.route('/payroll/available-system-users', methods=['GET'])
    @jwt_required()
    def get_available_system_users():
        """
        List existing system users and engineers who can optionally be imported into the staff master.
        This provides selective onboarding without unconditionally dumping all accounts into payroll.
        """
        try:
            existing_names = {s.name.strip().lower() for s in PayrollStaff.query.filter_by(is_deleted=False).all()}

            available = []
            # Query users safely
            try:
                users = User.query.filter_by(is_deleted=False).all()
            except Exception:
                users = User.query.all()

            for u in users:
                if getattr(u, 'is_deleted', False):
                    continue
                name_clean = (u.name or '').strip()
                if not name_clean or name_clean.lower() in existing_names:
                    continue
                available.append({
                    'source': 'user',
                    'source_id': u.id,
                    'name': name_clean,
                    'designation': getattr(u, 'role', 'Staff Member') or 'Staff Member',
                    'department': getattr(u, 'department', 'Operations') or 'Operations',
                    'phone': getattr(u, 'phone', '') or '',
                    'email': u.email or '',
                    'already_imported': False
                })

            # Query engineers safely
            try:
                engineers = Engineer.query.all()
            except Exception:
                engineers = []

            for eng in engineers:
                if getattr(eng, 'status', 'ACTIVE') == 'INACTIVE':
                    continue
                name_clean = (eng.name or '').strip()
                if not name_clean or name_clean.lower() in existing_names or any(a['name'].lower() == name_clean.lower() for a in available):
                    continue
                available.append({
                    'source': 'engineer',
                    'source_id': eng.id,
                    'name': name_clean,
                    'designation': 'Field Engineer',
                    'department': getattr(eng, 'department', 'Field Operations') or 'Field Operations',
                    'phone': getattr(eng, 'phone', '') or '',
                    'email': getattr(eng, 'email', '') or '',
                    'already_imported': False
                })

            return jsonify({
                'success': True,
                'available_users': available,
                'count': len(available)
            }), 200
        except Exception as e:
            return jsonify({
                'success': False,
                'error': f"Failed to retrieve available system users: {str(e)}",
                'available_users': [],
                'count': 0
            }), 500

    @bp.route('/payroll/staff/import-system-user', methods=['POST'])
    @jwt_required()
    @permission_required('finance:write')
    def import_system_user():
        """Selectively import a system user or engineer into the payroll staff list with base salary."""
        data = request.get_json(silent=True) or {}

        name = str(data.get('name', '')).strip()
        if not name:
            return jsonify({'success': False, 'error': 'Staff name is required.'}), 400

        # Check duplicate by name
        existing = PayrollStaff.query.filter(
            PayrollStaff.name.ilike(name),
            PayrollStaff.is_deleted == False
        ).first()
        if existing:
            return jsonify({'success': False, 'error': f"Staff member '{name}' is already in the payroll directory."}), 400

        actual_salary = 0.0
        try:
            actual_salary = float(data.get('actual_salary', 0.0) or 0.0)
        except ValueError:
            pass

        designation = str(data.get('designation', '')).strip() or 'Staff Member'
        department = str(data.get('department', '')).strip() or 'Operations'
        phone = str(data.get('phone', '')).strip()
        email = str(data.get('email', '')).strip()
        bank_name = str(data.get('bank_name', '')).strip()
        account_number = str(data.get('account_number', '')).strip()
        ifsc_code = str(data.get('ifsc_code', '')).strip().upper()

        j_date_val = None
        j_date_str = str(data.get('joining_date', '')).strip()
        if j_date_str:
            try:
                j_date_val = datetime.strptime(j_date_str, '%Y-%m-%d').date()
            except ValueError:
                pass

        user_id = data.get('user_id')
        engineer_id = data.get('engineer_id')

        staff = PayrollStaff(
            name=name,
            designation=designation,
            department=department,
            phone=phone,
            email=email,
            joining_date=j_date_val,
            actual_salary=actual_salary,
            ot_rate_per_hour=float(data.get('ot_rate_per_hour', 100.0) or 100.0),
            bank_name=bank_name,
            account_number=account_number,
            ifsc_code=ifsc_code,
            account_holder_name=name,
            user_id=int(user_id) if user_id else None,
            engineer_id=int(engineer_id) if engineer_id else None,
            is_active=True,
            is_deleted=False
        )
        db.session.add(staff)
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Failed to import staff: {str(e)}'}), 500

        return jsonify({
            'success': True,
            'message': f"Imported '{name}' into staff payroll directory.",
            'staff': staff.to_dict()
        }), 201

    # =========================================================================
    # 2. MONTHLY SALARY REPORT SHEET (ATTENDANCE, OT, COMMISSIONS, TOTALS)
    # =========================================================================

    @bp.route('/payroll/sheet', methods=['GET'])
    @jwt_required(optional=True)
    def get_monthly_payroll_sheet():
        ensure_payroll_tables()
        """
        Retrieve complete salary report for the requested month (e.g. 2026-09).
        Initializes missing staff monthly records with default full attendance.
        Calculates earned basic, OT, commissions, and final payable amounts.
        """
        month = request.args.get('month', '').strip()
        if not month:
            month = today_ist().strftime('%Y-%m')

        if not re.match(r'^\d{4}-\d{2}$', month):
            return jsonify({'success': False, 'error': 'Invalid month format (YYYY-MM required)'}), 400

        try:
            y, m = map(int, month.split('-'))
            total_month_days = calendar.monthrange(y, m)[1]
        except Exception:
            total_month_days = 30

        # Query all active staff
        active_staff = PayrollStaff.query.filter_by(is_active=True, is_deleted=False).order_by(PayrollStaff.id.asc()).all()

        # Query existing monthly records for this month
        existing_records = MonthlyPayrollRecord.query.filter_by(month=month).all()
        existing_by_staff_id = {r.staff_id: r for r in existing_records}

        added_any = False
        for s in active_staff:
            if s.id not in existing_by_staff_id:
                # Target disbursement voucher code
                t_date = date(y, m, min(today_ist().day, total_month_days))
                v_no = generate_salary_voucher_no(t_date)

                new_rec = MonthlyPayrollRecord(
                    month=month,
                    staff_id=s.id,
                    staff_name=s.name,
                    designation=s.designation,
                    department=s.department,
                    joining_date=s.joining_date,
                    actual_salary=s.actual_salary,
                    total_days=total_month_days,
                    present_days=float(total_month_days),
                    paid_leaves=0.0,
                    unpaid_leaves=0.0,
                    payable_days=float(total_month_days),
                    earned_basic=s.actual_salary,
                    ot_hours=0.0,
                    ot_rate=s.ot_rate_per_hour or 100.0,
                    ot_amount=0.0,
                    ot_notes='',
                    lead_commission=0.0,
                    commission_details_json='[]',
                    other_allowances=0.0,
                    deductions=0.0,
                    final_salary=s.actual_salary,
                    bank_name=s.bank_name,
                    account_number=s.account_number,
                    ifsc_code=s.ifsc_code,
                    payment_status='PENDING',
                    paid_amount=0.0,
                    payment_mode='BANK_TRANSFER',
                    payment_date=None,
                    reference_no='',
                    payment_history_json='[]',
                    voucher_no=v_no,
                    notes='',
                    is_deleted=False
                )
                db.session.add(new_rec)
                added_any = True

        if added_any:
            try:
                db.session.commit()
            except Exception as e:
                db.session.rollback()

        # Query active records for this month
        records_query = MonthlyPayrollRecord.query.filter_by(month=month, is_deleted=False)

        search = request.args.get('search', '').strip()
        dept = request.args.get('department', '').strip()
        status = request.args.get('status', '').strip().upper()

        if search:
            pat = f"%{search}%"
            records_query = records_query.filter(
                (MonthlyPayrollRecord.staff_name.ilike(pat)) |
                (MonthlyPayrollRecord.designation.ilike(pat)) |
                (MonthlyPayrollRecord.account_number.ilike(pat)) |
                (MonthlyPayrollRecord.bank_name.ilike(pat)) |
                (MonthlyPayrollRecord.voucher_no.ilike(pat))
            )

        if dept and dept.lower() != 'all':
            records_query = records_query.filter(MonthlyPayrollRecord.department.ilike(dept))

        if status and status != 'ALL':
            records_query = records_query.filter(MonthlyPayrollRecord.payment_status == status)

        records = records_query.order_by(MonthlyPayrollRecord.id.asc()).all()

        # All records for stats
        all_month_records = MonthlyPayrollRecord.query.filter_by(month=month, is_deleted=False).all()

        total_actual_basic = sum(r.actual_salary for r in all_month_records)
        total_earned_basic = sum(r.earned_basic for r in all_month_records)
        total_ot = sum(r.ot_amount for r in all_month_records)
        total_commission = sum(r.lead_commission for r in all_month_records)
        total_final = sum(r.final_salary for r in all_month_records)
        total_paid = sum(r.paid_amount for r in all_month_records)
        total_pending = sum(max(0.0, r.final_salary - r.paid_amount) for r in all_month_records)

        stats = {
            'month': month,
            'total_staff': len(all_month_records),
            'total_actual_basic': round(total_actual_basic, 2),
            'total_earned_basic': round(total_earned_basic, 2),
            'total_ot': round(total_ot, 2),
            'total_commission': round(total_commission, 2),
            'total_final_salary': round(total_final, 2),
            'total_paid': round(total_paid, 2),
            'total_pending': round(total_pending, 2),
            'paid_count': sum(1 for r in all_month_records if r.payment_status == 'PAID'),
            'pending_count': sum(1 for r in all_month_records if r.payment_status != 'PAID')
        }

        return jsonify({
            'success': True,
            'month': month,
            'stats': stats,
            'records': [r.to_dict() for r in records],
            'count': len(records)
        }), 200

    @bp.route('/payroll/records/<int:id>', methods=['GET'])
    @jwt_required()
    def get_payroll_record(id):
        """Get single monthly payroll record details."""
        rec = MonthlyPayrollRecord.query.filter_by(id=id, is_deleted=False).first_or_404()
        return jsonify({'success': True, 'record': rec.to_dict()}), 200

    @bp.route('/payroll/records/<int:id>', methods=['PUT'])
    @jwt_required()
    @permission_required('finance:write')
    def update_payroll_record(id):
        """
        Update attendance days, overtime hours/rate, or new lead commission details.
        Recalculates earned basic and final salary automatically.
        """
        rec = MonthlyPayrollRecord.query.filter_by(id=id, is_deleted=False).first_or_404()
        data = request.get_json(silent=True) or {}

        # Attendance Updates
        if 'total_days' in data:
            try:
                td = int(data['total_days'])
                if td > 0:
                    rec.total_days = td
            except ValueError:
                pass

        if 'present_days' in data:
            try:
                rec.present_days = float(data['present_days'])
            except ValueError:
                pass

        if 'paid_leaves' in data:
            try:
                rec.paid_leaves = float(data['paid_leaves'])
            except ValueError:
                pass

        if 'unpaid_leaves' in data:
            try:
                rec.unpaid_leaves = float(data['unpaid_leaves'])
            except ValueError:
                pass

        if 'actual_salary' in data:
            try:
                amt = float(data['actual_salary'])
                if amt >= 0:
                    rec.actual_salary = amt
            except ValueError:
                pass

        # Overtime Updates
        if 'ot_hours' in data:
            try:
                rec.ot_hours = float(data['ot_hours'])
            except ValueError:
                pass

        if 'ot_rate' in data:
            try:
                rec.ot_rate = float(data['ot_rate'])
            except ValueError:
                pass

        if 'ot_amount' in data:
            try:
                rec.ot_amount = float(data['ot_amount'])
            except ValueError:
                pass

        if 'ot_notes' in data:
            rec.ot_notes = str(data['ot_notes']).strip()

        # Lead Commission & Closed Connections Updates
        if 'lead_commission' in data:
            try:
                rec.lead_commission = float(data['lead_commission'])
            except ValueError:
                pass

        if 'commission_details' in data:
            val = data['commission_details']
            if isinstance(val, (list, dict)):
                rec.commission_details_json = json.dumps(val)
                # Auto-sum itemized connections closed if lead_commission was not explicitly passed
                if 'lead_commission' not in data and isinstance(val, list):
                    rec.lead_commission = sum(float(item.get('amount', 0) or 0) for item in val if isinstance(item, dict))

        # Adjustments
        if 'other_allowances' in data:
            try:
                rec.other_allowances = float(data['other_allowances'])
            except ValueError:
                pass

        if 'deductions' in data:
            try:
                rec.deductions = float(data['deductions'])
            except ValueError:
                pass

        # Bank Snapshot updates
        if 'bank_name' in data:
            rec.bank_name = str(data['bank_name']).strip()
        if 'account_number' in data:
            rec.account_number = str(data['account_number']).strip()
        if 'ifsc_code' in data:
            rec.ifsc_code = str(data['ifsc_code']).strip().upper()

        if 'notes' in data:
            rec.notes = str(data['notes']).strip()

        # Recalculate full totals
        rec.calculate_totals()

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Failed to update payroll record: {str(e)}'}), 500

        return jsonify({
            'success': True,
            'message': f"Updated payroll record for '{rec.staff_name}'. Final Salary: INR {rec.final_salary:,.2f}",
            'record': rec.to_dict()
        }), 200

    @bp.route('/payroll/records/<int:id>/pay', methods=['POST'])
    @jwt_required()
    @permission_required('finance:write')
    def pay_salary_record(id):
        """
        Record salary disbursement payment with mandatory UTR/reference, mode, date and amount.
        Handles full or partial disbursements and records immutable audit history.
        """
        rec = MonthlyPayrollRecord.query.filter_by(id=id, is_deleted=False).first_or_404()
        data = request.get_json(silent=True) or {}

        try:
            pay_amount = float(data.get('amount', 0.0) or 0.0)
            if pay_amount <= 0:
                return jsonify({'success': False, 'error': 'Payment amount must be greater than zero.'}), 400
        except ValueError:
            return jsonify({'success': False, 'error': 'Invalid payment amount.'}), 400

        current_balance = max(0.0, rec.final_salary - rec.paid_amount)
        if pay_amount > current_balance + 0.01:
            return jsonify({
                'success': False,
                'error': f"Payment amount (INR {pay_amount:,.2f}) exceeds outstanding salary balance (INR {current_balance:,.2f})."
            }), 400

        pay_mode = str(data.get('payment_mode', 'BANK_TRANSFER')).strip().upper() or 'BANK_TRANSFER'
        ref_no = str(data.get('reference_no', '')).strip()

        if pay_mode != 'CASH' and not ref_no:
            return jsonify({
                'success': False,
                'error': f"Transaction reference / UTR number is mandatory for {pay_mode} disbursements."
            }), 400

        pay_date_val = today_ist()
        date_str = str(data.get('payment_date', '')).strip()
        if date_str:
            try:
                pay_date_val = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                pass

        user_notes = str(data.get('notes', '')).strip()

        identity = get_jwt_identity()
        user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
        recorded_by = user.name if user and user.name else 'Finance Officer'

        # Parse and append to history
        history = []
        try:
            if rec.payment_history_json:
                history = json.loads(rec.payment_history_json)
        except Exception:
            history = []

        history_entry = {
            'id': f"TXN-{int(datetime.utcnow().timestamp())}",
            'date': pay_date_val.isoformat(),
            'amount': round(pay_amount, 2),
            'mode': pay_mode,
            'reference': ref_no or 'CASH',
            'notes': user_notes,
            'recorded_by': recorded_by,
            'created_at': format_iso_ist(datetime.utcnow())
        }
        history.append(history_entry)

        rec.paid_amount = round(rec.paid_amount + pay_amount, 2)
        rec.payment_mode = pay_mode
        rec.payment_date = pay_date_val
        rec.reference_no = ref_no or 'CASH'
        rec.payment_history_json = json.dumps(history)

        if rec.paid_amount >= rec.final_salary - 0.01:
            rec.payment_status = 'PAID'
        else:
            rec.payment_status = 'PARTIALLY_PAID'

        # Also create or sync a CompanyExpense entry so cash outflow is reflected in global accounts
        exp_voucher = rec.voucher_no or generate_salary_voucher_no(pay_date_val)
        existing_exp = CompanyExpense.query.filter_by(voucher_no=exp_voucher).first()
        if not existing_exp:
            new_exp = CompanyExpense(
                voucher_no=exp_voucher,
                category='salary',
                title=f"{rec.month} Staff Salary - {rec.staff_name}",
                expense_month=rec.month,
                expense_date=pay_date_val,
                amount=rec.final_salary,
                paid_amount=rec.paid_amount,
                payment_status=rec.payment_status,
                payment_mode=pay_mode,
                payment_date=pay_date_val,
                reference_no=ref_no or 'CASH',
                paid_to=rec.staff_name,
                beneficiary_type='EMPLOYEE',
                employee_name=rec.staff_name,
                department=rec.department,
                is_recurring=False, # Managed in Payroll module
                notes=f"Disbursed via Staff Payroll Portal. {user_notes}".strip(),
                recorded_by=recorded_by,
                payment_history_json=json.dumps(history)
            )
            db.session.add(new_exp)
        else:
            existing_exp.paid_amount = rec.paid_amount
            existing_exp.payment_status = rec.payment_status
            existing_exp.payment_mode = pay_mode
            existing_exp.payment_date = pay_date_val
            existing_exp.reference_no = ref_no or 'CASH'
            existing_exp.payment_history_json = json.dumps(history)

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Failed to process salary payment: {str(e)}'}), 500

        return jsonify({
            'success': True,
            'message': f"Payment of INR {pay_amount:,.2f} recorded for '{rec.staff_name}'. Status: {rec.payment_status}",
            'record': rec.to_dict()
        }), 200

    @bp.route('/payroll/records/<int:id>', methods=['DELETE'])
    @jwt_required()
    @permission_required('finance:write')
    def remove_payroll_record_from_month(id):
        """Remove a staff member from this specific month's payroll sheet (Rule 13 soft-delete)."""
        rec = MonthlyPayrollRecord.query.filter_by(id=id, is_deleted=False).first_or_404()
        rec.is_deleted = True
        rec.deleted_at = datetime.utcnow()

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Failed to remove record: {str(e)}'}), 500

        return jsonify({
            'success': True,
            'message': f"Removed '{rec.staff_name}' from {rec.month} salary sheet."
        }), 200

    # =========================================================================
    # 3. EXPORT EXCEL & CSV (EXACT FORMAT MATCHING USER SPREADSHEET)
    # =========================================================================

    @bp.route('/payroll/export-csv', methods=['GET'])
    @jwt_required(optional=True)
    def export_payroll_csv():
        """
        Export monthly salary report as CSV mirroring the exact columns and layout:
        Sr no., Name, DESIGNATION, Joining Date, Actual Salary, OVERTIME 100/ Per Hour, OVERTIME SALARY,
        ACCOUNT DETAILS, IFSC CODE, BANK ACCOUNT NAME, FINAL SALARY, plus Connections Closed breakdown.
        """
        user_id = get_jwt_identity()
        if not user_id:
            query_token = request.args.get('token')
            if query_token:
                from flask_jwt_extended import decode_token
                try:
                    decoded = decode_token(query_token)
                    user_id = decoded.get('sub')
                except Exception:
                    pass
        if not user_id:
            return jsonify({'success': False, 'error': 'Unauthorized: Please log in to export CSV.'}), 401
        month = request.args.get('month', '').strip() or today_ist().strftime('%Y-%m')
        records = MonthlyPayrollRecord.query.filter_by(month=month, is_deleted=False).order_by(MonthlyPayrollRecord.id.asc()).all()

        output = StringIO()
        writer = csv.writer(output)

        # Title Banner
        month_label = month
        try:
            y, m = map(int, month.split('-'))
            month_label = f"{calendar.month_name[m].upper()} {y}"
        except Exception:
            pass

        writer.writerow([f"Salary Report {month_label}"])
        writer.writerow([])

        # Table Header
        writer.writerow([
            "Sr no.",
            "Name",
            "DESIGNATION",
            "Joining Date",
            "Actual Salary",
            "OVERTIME 100/ Per Hour",
            "OVERTIME SALARY",
            "ACCOUNT DETAILS",
            "IFSC CODE",
            "BANK ACCOUNT NAME",
            "FINAL SALARY"
        ])

        total_actual = 0.0
        total_ot = 0.0
        total_final = 0.0

        all_commissions = []

        for idx, r in enumerate(records, 1):
            j_date = r.joining_date.strftime('%d-%b-%y') if r.joining_date else '-'
            ot_desc = r.ot_notes or (f"{r.ot_hours} Hours OT" if r.ot_hours > 0 else "")

            writer.writerow([
                idx,
                r.staff_name,
                r.designation or '',
                j_date,
                f"{r.actual_salary:.2f}",
                ot_desc,
                f"{r.ot_amount:.2f}",
                r.account_number or '',
                r.ifsc_code or '',
                r.bank_name or '',
                f"{r.final_salary:.2f}"
            ])

            total_actual += r.actual_salary
            total_ot += r.ot_amount
            total_final += r.final_salary

            # Collect connection commissions
            try:
                comm_list = json.loads(r.commission_details_json or '[]')
                if comm_list:
                    all_commissions.append((r.staff_name, comm_list))
            except Exception:
                pass

        # Totals Row
        writer.writerow([
            "",
            "Total",
            "",
            "",
            f"{total_actual:.2f}",
            "",
            f"{total_ot:.2f}",
            "",
            "",
            "Total",
            f"{total_final:.2f}"
        ])

        # Bottom section: Connections Closed per employee (matching user Excel sheet)
        if all_commissions:
            writer.writerow([])
            writer.writerow([])
            for staff_name, comm_list in all_commissions:
                writer.writerow([f"Connections Closed By {staff_name}"])
                comm_sum = 0.0
                for c_idx, c_item in enumerate(comm_list, 1):
                    c_cust = c_item.get('customer', c_item.get('client_name', 'Lead'))
                    c_plan = c_item.get('plan', c_item.get('speed', 'Plan'))
                    c_amt = float(c_item.get('amount', 0.0) or 0.0)
                    comm_sum += c_amt
                    writer.writerow([c_idx, c_cust, c_plan, f"{c_amt:.2f}"])
                writer.writerow(["", "Total Commission", "", f"{comm_sum:.2f}"])
                writer.writerow([])

        output.seek(0)
        filename = f"Salary_Report_{month.replace('-', '_')}.csv"

        return send_file(
            BytesIO(output.getvalue().encode('utf-8-sig')),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )

