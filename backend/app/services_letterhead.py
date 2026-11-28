"""
Universal Corporate Letterhead Management Service.

Provides centralized management and synchronization of corporate credentials,
brand assets, statutory numbers, bank details, and authorised signatory defaults
used across all IVM portals, printable letterheads, and backend PDF generators.
"""

import os
import copy
import logging
import uuid
from datetime import datetime
try:
    from app.utils_time import now_ist
except ImportError:
    from backend.app.utils_time import now_ist

logger = logging.getLogger(__name__)

try:
    from app.models import db, SystemSetting
except ImportError:
    from backend.app.models import db, SystemSetting

# Authoritative Factory Defaults for Joitex Telecom Pvt Ltd
DEFAULT_LETTERHEAD_CONFIG = {
    'name': 'JOITEX TELECOM PRIVATE LIMITED',
    'brandName': 'Joitex Fiber',
    'tagline': 'CONNECTING A BRIGHTER TOMORROW',
    'cin': 'U64200PN2021PTC199845',
    'gstin': '27AABCJ9821L1ZM',
    'pan': 'AABCJ9821L',
    'address': 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
    'phone': '+91 97300 02199',
    'nocPhone': '+91 97300 02199',
    'web': 'www.joitex.com',
    'email': 'info@joitex.com',
    'supportEmail': 'support@joitex.com',
    'logoUrl': '/favicon_io/android-chrome-512x512.png',
    'watermarkUrl': '/favicon_io/android-chrome-512x512.png',
    'watermarkOpacity': 0.08,
    'watermarkSize': 260,
    'watermarkEnabled': True,
    'defaultSignatory': 'Nikhil Kadam',
    'defaultSignatoryTitle': 'Authorised Signatory / Operations Head',
    'signatoryDepartment': 'Central Operations Directorate',
    'bankDetails': {
        'bankName': 'HDFC Bank Ltd',
        'branch': 'Kondhwa Budruk Branch, Pune',
        'accountName': 'JOITEX TELECOM PRIVATE LIMITED',
        'accountNumber': '50200067891234',
        'ifsc': 'HDFC0001234',
        'accountType': 'Current Account'
    }
}


def _deep_merge(base: dict, update: dict) -> dict:
    """Recursively merge dictionary update into a copy of base."""
    merged = copy.deepcopy(base)
    if not isinstance(update, dict):
        return merged
    for k, v in update.items():
        if isinstance(v, dict) and k in merged and isinstance(merged[k], dict):
            merged[k] = _deep_merge(merged[k], v)
        elif v is not None:
            merged[k] = v
    return merged


def get_letterhead_config() -> dict:
    """
    Retrieve active Universal Corporate Letterhead configuration.
    Falls back to authoritative Joitex defaults if not configured.
    """
    try:
        stored = SystemSetting.get_value('letterhead_config')
        if stored and isinstance(stored, dict):
            return _deep_merge(DEFAULT_LETTERHEAD_CONFIG, stored)

        # Legacy company fallback check
        comp_name = SystemSetting.get_value('companyName')
        comp_addr = SystemSetting.get_value('companyAddress')
        comp_gst = SystemSetting.get_value('companyGst')
        comp_pan = SystemSetting.get_value('companyPan')
        comp_phone = SystemSetting.get_value('companyPhone')
        comp_email = SystemSetting.get_value('companyEmail')

        cfg = copy.deepcopy(DEFAULT_LETTERHEAD_CONFIG)
        if comp_name:
            cfg['name'] = comp_name
        if comp_addr:
            cfg['address'] = comp_addr
        if comp_gst:
            cfg['gstin'] = comp_gst
        if comp_pan:
            cfg['pan'] = comp_pan
        if comp_phone:
            cfg['phone'] = comp_phone
        if comp_email:
            cfg['email'] = comp_email
        return cfg
    except Exception as e:
        logger.error(f"[Letterhead Service Error] Failed to read config: {e}", exc_info=True)
        return copy.deepcopy(DEFAULT_LETTERHEAD_CONFIG)


def save_letterhead_config(data: dict, updated_by: str = None) -> dict:
    """
    Persist updated Universal Corporate Letterhead configuration into SystemSetting.
    Also synchronizes common statutory fields into category='company'.
    """
    if not isinstance(data, dict):
        raise ValueError("Invalid payload: expected dictionary")

    current = get_letterhead_config()
    merged = _deep_merge(current, data)

    # Sanitize strings
    for field in ['name', 'brandName', 'tagline', 'cin', 'gstin', 'pan', 'address', 'phone', 'nocPhone', 'web', 'email', 'supportEmail', 'logoUrl', 'watermarkUrl', 'defaultSignatory', 'defaultSignatoryTitle', 'signatoryDepartment']:
        if field in merged and merged[field] is not None:
            merged[field] = str(merged[field]).strip()

    # Sanitize watermark opacity (clamp between 0.02 and 0.40)
    try:
        merged['watermarkOpacity'] = max(0.02, min(0.40, float(merged.get('watermarkOpacity', 0.14))))
    except (ValueError, TypeError):
        merged['watermarkOpacity'] = 0.14

    # Sanitize watermark size (clamp between 160 and 500)
    try:
        merged['watermarkSize'] = max(160, min(500, int(merged.get('watermarkSize', 320))))
    except (ValueError, TypeError):
        merged['watermarkSize'] = 320

    merged['watermarkEnabled'] = bool(merged.get('watermarkEnabled', True))

    # Save to SystemSetting under category 'letterhead'
    SystemSetting.set_value(
        key='letterhead_config',
        value=merged,
        category='letterhead',
        description='Universal Corporate Letterhead Configuration',
        updated_by=updated_by or 'System'
    )

    # Synchronize core legal entity fields with category='company'
    SystemSetting.set_value('companyName', merged.get('name'), category='company', updated_by=updated_by)
    SystemSetting.set_value('companyAddress', merged.get('address'), category='company', updated_by=updated_by)
    SystemSetting.set_value('companyGst', merged.get('gstin'), category='company', updated_by=updated_by)
    SystemSetting.set_value('companyPan', merged.get('pan'), category='company', updated_by=updated_by)
    SystemSetting.set_value('companyPhone', merged.get('phone'), category='company', updated_by=updated_by)
    SystemSetting.set_value('companyEmail', merged.get('email'), category='company', updated_by=updated_by)

    db.session.commit()
    logger.info(f"[Letterhead Service] Universal letterhead configuration saved by {updated_by}")
    return merged


def reset_letterhead_config(updated_by: str = None) -> dict:
    """Reset Universal Corporate Letterhead to official Joitex factory defaults."""
    default_cfg = copy.deepcopy(DEFAULT_LETTERHEAD_CONFIG)
    return save_letterhead_config(default_cfg, updated_by=updated_by)

# =============================================================================
# MULTIPLE COMPANY BRANDING & LETTERHEAD PRESETS
# =============================================================================
DEFAULT_BRANDING_PRESET = {
    'id': 'preset_default_joitex',
    'name': 'Joitex Telecom (Factory Default)',
    'is_default': True,
    'is_factory': True,
    'company_name': 'JOITEX TELECOM PRIVATE LIMITED',
    'brand_name': 'Joitex Fiber',
    'tagline': 'CONNECTING A BRIGHTER TOMORROW',
    'cin': 'U64200PN2021PTC199845',
    'gstin': '27AABCJ9821L1ZM',
    'pan': 'AABCJ9821L',
    'address': 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
    'phone': '+91 97300 02199',
    'email': 'info@joitex.com',
    'website': 'www.joitex.com',
    'footer_tagline': 'PEOPLE | NETWORKS | POSSIBILITIES',
    'logo_url': '/favicon_io/android-chrome-512x512.png',
    'watermark_url': '/favicon_io/android-chrome-512x512.png',
    'watermark_opacity': 0.04,
    'watermark_enabled': True,
    'bank_name': 'HDFC Bank Ltd',
    'bank_branch': 'Kondhwa Budruk Branch, Pune',
    'bank_account_no': '50200067891234',
    'bank_ifsc': 'HDFC0001234',
    'bank_account_type': 'Current Account',
    'upi_id': 'joitex@hdfcbank',
    'signatory_name': 'Nikhil Kadam',
    'signatory_title': 'Authorised Signatory / Operations Head',
    'signatory_company': 'JOITEX TELECOM PRIVATE LIMITED'
}


def get_all_branding_presets() -> list:
    """Retrieve all company branding and letterhead presets."""
    try:
        stored = SystemSetting.get_value('company_branding_presets')
        if stored and isinstance(stored, list) and len(stored) > 0:
            has_default = any(bool(p.get('is_default')) for p in stored)
            if not has_default and len(stored) > 0:
                stored[0]['is_default'] = True
            return stored
        return [copy.deepcopy(DEFAULT_BRANDING_PRESET)]
    except Exception as e:
        logger.error(f"[Letterhead Error] Failed to read branding presets: {e}", exc_info=True)
        return [copy.deepcopy(DEFAULT_BRANDING_PRESET)]


def get_branding_preset_by_id(preset_id: str, fallback_to_default: bool = False) -> dict:
    """Retrieve a specific branding preset by its ID."""
    presets = get_all_branding_presets()
    for p in presets:
        if p.get('id') == preset_id or (preset_id == 'default' and p.get('is_factory')):
            return p
    if fallback_to_default:
        for p in presets:
            if p.get('is_default'):
                return p
        return presets[0] if presets else copy.deepcopy(DEFAULT_BRANDING_PRESET)
    return None


def save_branding_preset(data: dict, updated_by: str = None) -> dict:
    """Create or update a branding preset."""
    if not isinstance(data, dict):
        raise ValueError("Invalid payload: expected dictionary")

    presets = get_all_branding_presets()
    preset_id = str(data.get('id') or '').strip()

    is_new = False
    if not preset_id:
        preset_id = f"preset_{uuid.uuid4().hex[:8]}"
        is_new = True

    make_default = bool(data.get('is_default', False))
    if make_default or len(presets) == 0:
        for p in presets:
            p['is_default'] = False

    cleaned = {
        'id': preset_id,
        'name': str(data.get('name') or data.get('company_name') or 'Custom Entity Preset').strip(),
        'is_default': make_default or (is_new and len(presets) == 0),
        'is_factory': bool(data.get('is_factory', False)),
        'company_name': str(data.get('company_name') or 'JOITEX TELECOM PRIVATE LIMITED').strip(),
        'brand_name': str(data.get('brand_name') or '').strip(),
        'tagline': str(data.get('tagline') or '').strip(),
        'cin': str(data.get('cin') or '').strip(),
        'gstin': str(data.get('gstin') or '').strip().upper(),
        'pan': str(data.get('pan') or '').strip().upper(),
        'address': str(data.get('address') or '').strip(),
        'phone': str(data.get('phone') or '').strip(),
        'email': str(data.get('email') or '').strip(),
        'website': str(data.get('website') or '').strip(),
        'footer_tagline': str(data.get('footer_tagline') or 'PEOPLE | NETWORKS | POSSIBILITIES').strip(),
        'logo_url': str(data.get('logo_url') or '').strip() or '/favicon_io/android-chrome-512x512.png',
        'watermark_url': str(data.get('watermark_url') or '').strip() or '/favicon_io/android-chrome-512x512.png',
        'watermark_opacity': float(data.get('watermark_opacity') or 0.04),
        'watermark_enabled': bool(data.get('watermark_enabled', True)),
        'bank_name': str(data.get('bank_name') or '').strip(),
        'bank_branch': str(data.get('bank_branch') or '').strip(),
        'bank_account_no': str(data.get('bank_account_no') or '').strip(),
        'bank_ifsc': str(data.get('bank_ifsc') or '').strip().upper(),
        'bank_account_type': str(data.get('bank_account_type') or 'Current Account').strip(),
        'upi_id': str(data.get('upi_id') or '').strip(),
        'signatory_name': str(data.get('signatory_name') or '').strip(),
        'signatory_title': str(data.get('signatory_title') or '').strip(),
        'signatory_company': str(data.get('signatory_company') or data.get('company_name') or '').strip(),
        'updated_at': now_ist().isoformat()
    }

    found = False
    for i, p in enumerate(presets):
        if p.get('id') == preset_id:
            presets[i] = cleaned
            found = True
            break
    if not found:
        cleaned['created_at'] = now_ist().isoformat()
        presets.append(cleaned)

    SystemSetting.set_value(
        key='company_branding_presets',
        value=presets,
        category='letterhead',
        description='Company Branding & Letterhead Presets',
        updated_by=updated_by or 'Finance Officer'
    )
    db.session.commit()
    return cleaned


def delete_branding_preset(preset_id: str, updated_by: str = None) -> tuple:
    """Delete a custom branding preset. Factory defaults cannot be deleted."""
    presets = get_all_branding_presets()
    target = None
    for p in presets:
        if p.get('id') == preset_id:
            target = p
            break
    if not target:
        return False, "Preset not found."
    if target.get('is_factory'):
        return False, "Factory default preset cannot be deleted."

    new_presets = [p for p in presets if p.get('id') != preset_id]
    if target.get('is_default') and len(new_presets) > 0:
        new_presets[0]['is_default'] = True

    SystemSetting.set_value(
        key='company_branding_presets',
        value=new_presets,
        category='letterhead',
        description='Company Branding & Letterhead Presets',
        updated_by=updated_by or 'Finance Officer'
    )
    db.session.commit()
    return True, "Preset deleted successfully."

