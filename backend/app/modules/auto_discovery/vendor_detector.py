"""Extensible Vendor Identification Plugin Registry (sysObjectID + sysDescr + MIB + OUI)."""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .discovery_utils import lookup_mac_oui, normalize_mac


@dataclass
class VendorPlugin:
    """Declarative vendor fingerprint adapter; new vendors register via register_vendor_plugin()."""
    vendor_name: str
    sys_object_id_prefixes: Tuple[str, ...] = ()
    sys_descr_patterns: Tuple[str, ...] = ()
    model_patterns: Tuple[Tuple[str, str], ...] = ()  # (regex, default_device_type)
    enterprise_probe_oids: Tuple[str, ...] = ()
    default_monitoring_vendor: str = ''

    def match(
        self,
        sys_object_id: str = '',
        sys_descr: str = '',
        enterprise_hits: Optional[Dict[str, Any]] = None,
        mac_oui_vendor: Optional[str] = None,
    ) -> Tuple[float, str, List[Dict[str, Any]]]:
        """Return (score_0_to_1, extracted_model, evidence_items)."""
        score = 0.0
        model = ''
        evidence: List[Dict[str, Any]] = []
        clean_oid = (sys_object_id or '').strip().lstrip('.')
        descr = (sys_descr or '').strip()

        for prefix in self.sys_object_id_prefixes:
            p = prefix.lstrip('.')
            if clean_oid == p or clean_oid.startswith(p + '.'):
                score += 0.68
                evidence.append({'signal': 'sysObjectID', 'value': clean_oid, 'weight': 0.68, 'vendor': self.vendor_name})
                break

        for pat in self.sys_descr_patterns:
            if re.search(pat, descr, re.IGNORECASE):
                score += 0.42
                evidence.append({'signal': 'sysDescr', 'value': descr[:120], 'weight': 0.42, 'vendor': self.vendor_name})
                break

        for pat, _ in self.model_patterns:
            m = re.search(pat, descr, re.IGNORECASE)
            if m:
                model = m.group(1) if m.lastindex else m.group(0)
                model = model.strip(' ,;-')[:80]
                break

        if enterprise_hits:
            for eoid in self.enterprise_probe_oids:
                if eoid in enterprise_hits and enterprise_hits[eoid] is not None:
                    score += 0.30
                    evidence.append({'signal': 'enterprise_mib', 'value': eoid, 'weight': 0.30, 'vendor': self.vendor_name})
                    break

        if mac_oui_vendor and mac_oui_vendor.lower() == self.vendor_name.lower():
            # Strict rule: OUI is supplementary evidence only (+0.15); never triggers identification alone.
            score += 0.15
            evidence.append({'signal': 'mac_oui', 'value': mac_oui_vendor, 'weight': 0.15, 'vendor': self.vendor_name})

        return min(1.0, round(score, 2)), model, evidence


VENDOR_PLUGINS: List[VendorPlugin] = [
    VendorPlugin(
        vendor_name='Huawei',
        sys_object_id_prefixes=('1.3.6.1.4.1.2011',),
        sys_descr_patterns=(r'\bhuawei\b', r'\bvrp\b', r'\bsmartax\b', r'\bma56\d{2}', r'\bma58\d{2}', r'\bcloudengine\b'),
        model_patterns=(
            (r'\b(MA58\d{2}[A-Z0-9-]*|MA56\d{2}[A-Z0-9-]*)\b', 'OLT'),
            (r'\b(CloudEngine\s*\S+|CE\d{4}\S*|S\d{4}[A-Z0-9-]*)\b', 'Switch'),
            (r'\b(NE\d{2}[A-Z0-9-]*|AR\d{3,4}[A-Z0-9-]*|NetEngine\s*\S+)\b', 'Router'),
            (r'\b(USG\d{3,4}\S*|Eudemon\S*)\b', 'Firewall'),
        ),
        enterprise_probe_oids=('1.3.6.1.4.1.2011.6.128.1.1.2.43.1.3',),
        default_monitoring_vendor='Huawei',
    ),
    VendorPlugin(
        vendor_name='ZTE',
        sys_object_id_prefixes=('1.3.6.1.4.1.3902',),
        sys_descr_patterns=(r'\bzte\b', r'\bzxa10\b', r'\bzxr10\b', r'\bzxros\b'),
        model_patterns=(
            (r'\b(ZXA10\s*C\d{3,4}[A-Z0-9-]*|C[36]\d{2})\b', 'OLT'),
            (r'\b(ZXR10\s*[A-Z0-9-]+)\b', 'Router'),
            (r'\b(ZXHN\s*[A-Z0-9-]+)\b', 'ONU/ONT'),
        ),
        enterprise_probe_oids=('1.3.6.1.4.1.3902.1012.3.11.4.1.2',),
        default_monitoring_vendor='ZTE',
    ),
    VendorPlugin(
        vendor_name='FiberHome',
        sys_object_id_prefixes=('1.3.6.1.4.1.5875',),
        sys_descr_patterns=(r'\bfiberhome\b', r'\ban55\d{2}', r'\ban60\d{2}', r'\ban51\d{2}'),
        model_patterns=(
            (r'\b(AN5516-\d+|AN6000-\d+|AN5116-\d+|AN5006[A-Z0-9-]*)\b', 'OLT'),
            (r'\b(HG\d{3,4}[A-Z0-9-]*)\b', 'ONU/ONT'),
        ),
        enterprise_probe_oids=('1.3.6.1.4.1.5875.800.3.9.3.1',),
        default_monitoring_vendor='FiberHome',
    ),
    VendorPlugin(
        vendor_name='VSOL',
        sys_object_id_prefixes=('1.3.6.1.4.1.37950',),
        sys_descr_patterns=(r'\bv[\-\s]?sol\b', r'\bsyrotech\b', r'\bv1600[gd]\S*', r'\bsy-gpon', r'\bsy-epon'),
        model_patterns=(
            (r'\b(V1600[GD]\S*|SY-GPON-\S*|SY-EPON-\S*|OLT-\S+)\b', 'OLT'),
            (r'\b(V280\d\S*|HG\d{3,4}\S*)\b', 'ONU/ONT'),
        ),
        enterprise_probe_oids=('1.3.6.1.4.1.37950.1.1.6.1.1.1.1.5', '1.3.6.1.4.1.37950.1.1.5.10.12.5.11.0'),
        default_monitoring_vendor='SyROtech',
    ),
    VendorPlugin(
        vendor_name='MikroTik',
        sys_object_id_prefixes=('1.3.6.1.4.1.14988',),
        sys_descr_patterns=(r'\brouteros\b', r'\bmikrotik\b', r'\bccr\d+', r'\bcrs\d+', r'\brb\d+'),
        model_patterns=(
            (r'\b(CCR\d{3,4}[A-Z0-9+-]*|RB\d{3,4}[A-Z0-9+-]*)\b', 'Router'),
            (r'\b(CRS\d{3,4}[A-Z0-9+-]*|CSS\d{3}[A-Z0-9+-]*)\b', 'Switch'),
        ),
        enterprise_probe_oids=('1.3.6.1.4.1.14988.1.1.4.4.0',),
        default_monitoring_vendor='MikroTik',
    ),
    VendorPlugin(
        vendor_name='Cisco',
        sys_object_id_prefixes=('1.3.6.1.4.1.9',),
        sys_descr_patterns=(r'\bcisco\b', r'\bios[\-\s]?xe\b', r'\bnx-os\b', r'\bcatalyst\b', r'\basr\s*\d+', r'\basa\s*\d+'),
        model_patterns=(
            (r'\b(Catalyst\s*\S+|WS-C\S+|C9\d{3}\S*|C3\d{3}\S*|C2960\S*|Nexus\s*\S+|N9K-\S+)\b', 'Switch'),
            (r'\b(ASR\s*\d+\S*|ISR\s*\d+\S*|C\d{4}(?:-|\b)\S*)\b', 'Router'),
            (r'\b(ASA\s*\d+\S*|FPR\d+\S*|Firepower\s*\S+)\b', 'Firewall'),
            (r'\b(AIR-AP\S*|C91\d{2}\S*)\b', 'Wireless Access Point'),
        ),
        enterprise_probe_oids=('1.3.6.1.4.1.9.9.23.1.2.1.1.6',),
        default_monitoring_vendor='Cisco',
    ),
    VendorPlugin(
        vendor_name='TP-Link',
        sys_object_id_prefixes=('1.3.6.1.4.1.11863',),
        sys_descr_patterns=(r'\btp-?link\b', r'\bjetstream\b', r'\bomada\b', r'\btl-sg\d+', r'\bt\d{4}g-'),
        model_patterns=(
            (r'\b(TL-SG\d+\S*|SG\d{4}\S*|T\d{4}G\S*)\b', 'Switch'),
            (r'\b(ER\d{4}\S*|TL-ER\S*)\b', 'Router'),
            (r'\b(EAP\d{3}\S*)\b', 'Wireless Access Point'),
        ),
        default_monitoring_vendor='TP-Link',
    ),
    VendorPlugin(
        vendor_name='Ubiquiti',
        sys_object_id_prefixes=('1.3.6.1.4.1.41112', '1.3.6.1.4.1.4413'),
        sys_descr_patterns=(r'\bubiquiti\b', r'\bunifi\b', r'\bedgerouter\b', r'\bedgeswitch\b', r'\bubi\b', r'\bufiber\b', r'\bairos\b'),
        model_patterns=(
            (r'\b(UF-OLT\S*|UFiber\S*)\b', 'OLT'),
            (r'\b(ER-\S+|EdgeRouter\S*|UDM\S*|USG\S*)\b', 'Router'),
            (r'\b(USW\S*|ES-\S+|EdgeSwitch\S*)\b', 'Switch'),
            (r'\b(UAP\S*|U6-\S*|U7-\S*|NanoBeam\S*|LiteBeam\S*|Rocket\S*)\b', 'Wireless Access Point'),
        ),
        default_monitoring_vendor='Ubiquiti',
    ),
    VendorPlugin(
        vendor_name='Juniper',
        sys_object_id_prefixes=('1.3.6.1.4.1.2636',),
        sys_descr_patterns=(r'\bjuniper\b', r'\bjunos\b'),
        model_patterns=(
            (r'\b(MX\d{2,4}\S*|PTX\d+\S*|ACX\d+\S*)\b', 'Router'),
            (r'\b(EX\d{4}\S*|QFX\d{4}\S*)\b', 'Switch'),
            (r'\b(SRX\d{3,4}\S*)\b', 'Firewall'),
        ),
        default_monitoring_vendor='Juniper',
    ),
    VendorPlugin(
        vendor_name='Nokia',
        sys_object_id_prefixes=('1.3.6.1.4.1.6527', '1.3.6.1.4.1.28458', '1.3.6.1.4.1.94', '1.3.6.1.4.1.637'),
        sys_descr_patterns=(r'\bnokia\b', r'\balcatel\b', r'\btimetra\b', r'\bsr\s*os\b', r'\b7360\s*isam\b', r'\b7750\b'),
        model_patterns=(
            (r'\b(7360\s*ISAM\S*|7362\s*ISAM\S*|ISAM\s*FX-\d+)\b', 'OLT'),
            (r'\b(7750\s*SR\S*|7250\s*IXR\S*|7705\s*SAR\S*)\b', 'Router'),
            (r'\b(7210\s*SAS\S*)\b', 'Switch'),
        ),
        default_monitoring_vendor='Nokia',
    ),
    VendorPlugin(
        vendor_name='Dasan',
        sys_object_id_prefixes=('1.3.6.1.4.1.6296',),
        sys_descr_patterns=(r'\bdasan\b', r'\bv58\d{2}', r'\bv81\d{2}', r'\bv82\d{2}', r'\bsle-?gpon\b'),
        model_patterns=((r'\b(V58\d{2}[A-Z0-9-]*|V81\d{2}[A-Z0-9-]*|V82\d{2}[A-Z0-9-]*)\b', 'OLT'),),
        enterprise_probe_oids=('1.3.6.1.4.1.6296.101.23.3.1.1.4',),
        default_monitoring_vendor='Dasan',
    ),
    VendorPlugin(
        vendor_name='BDCOM',
        sys_object_id_prefixes=('1.3.6.1.4.1.3320',),
        sys_descr_patterns=(r'\bbdcom\b', r'\bgp36\d{2}', r'\bp3310\b', r'\bp3616\b'),
        model_patterns=((r'\b(GP36\d{2}[A-Z0-9-]*|P3310[A-Z0-9-]*|P3616[A-Z0-9-]*)\b', 'OLT'),),
        enterprise_probe_oids=('1.3.6.1.4.1.3320.101.10.1.1.26',),
        default_monitoring_vendor='BDCOM',
    ),
    VendorPlugin(
        vendor_name='C-Data',
        sys_object_id_prefixes=('1.3.6.1.4.1.34592', '1.3.6.1.4.1.17409'),
        sys_descr_patterns=(r'\bc-?data\b', r'\bfd16\d{2}', r'\bfd12\d{2}'),
        model_patterns=((r'\b(FD1[26]\d{2}[A-Z0-9-]*)\b', 'OLT'),),
        enterprise_probe_oids=('1.3.6.1.4.1.34592.1.3.100.12.2.1.1.3',),
        default_monitoring_vendor='C-Data',
    ),
    VendorPlugin(
        vendor_name='Calix',
        sys_object_id_prefixes=('1.3.6.1.4.1.6321', '1.3.6.1.4.1.6066'),
        sys_descr_patterns=(r'\bcalix\b', r'\baxos\b', r'\be7-\d+\b'),
        model_patterns=((r'\b(E7-\d+[A-Z0-9-]*|AXOS\S*)\b', 'OLT'),),
        enterprise_probe_oids=('1.3.6.1.4.1.6321.1.2.4.2.6.1.1.2',),
        default_monitoring_vendor='Calix',
    ),
    VendorPlugin(
        vendor_name='DZS / Zhone',
        sys_object_id_prefixes=('1.3.6.1.4.1.5504', '1.3.6.1.4.1.1795'),
        sys_descr_patterns=(r'\bzhone\b', r'\bdzs\b', r'\bmxk-?f\d+'),
        model_patterns=((r'\b(MXK-F\d+[A-Z0-9-]*)\b', 'OLT'),),
        enterprise_probe_oids=('1.3.6.1.4.1.5504.2.5.43.1.2.1.5',),
        default_monitoring_vendor='DZS / Zhone',
    ),
    VendorPlugin(
        vendor_name='Raisecom',
        sys_object_id_prefixes=('1.3.6.1.4.1.8886',),
        sys_descr_patterns=(r'\braisecom\b', r'\biscom\d+'),
        model_patterns=((r'\b(ISCOM\d+[A-Z0-9-]*)\b', 'OLT'),),
        default_monitoring_vendor='Raisecom',
    ),
    VendorPlugin(
        vendor_name='ZyXEL',
        sys_object_id_prefixes=('1.3.6.1.4.1.890',),
        sys_descr_patterns=(r'\bzyxel\b', r'\bolt14\d{2}'),
        model_patterns=((r'\b(OLT14\d{2}[A-Z0-9-]*)\b', 'OLT'),),
        default_monitoring_vendor='ZyXEL',
    ),
]


def register_vendor_plugin(plugin: VendorPlugin) -> None:
    """Register an additional vendor plugin dynamically without modifying core engine code."""
    for idx, existing in enumerate(VENDOR_PLUGINS):
        if existing.vendor_name.lower() == plugin.vendor_name.lower():
            VENDOR_PLUGINS[idx] = plugin
            return
    VENDOR_PLUGINS.append(plugin)


def detect_vendor(
    sys_object_id: str = '',
    sys_descr: str = '',
    mac_address: str = '',
    enterprise_hits: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Identify device vendor & model using weighted SNMP sysObjectID, sysDescr,
    enterprise MIB evidence, and supplementary MAC OUI lookup.
    Strictly refuses to assert vendor from MAC OUI alone.
    """
    norm_mac = normalize_mac(mac_address)
    mac_oui_vendor = lookup_mac_oui(norm_mac) if norm_mac else None

    best_vendor = 'Unknown'
    best_model = 'Unknown'
    best_score = 0.0
    best_plugin: Optional[VendorPlugin] = None
    best_evidence: List[Dict[str, Any]] = []

    for plugin in VENDOR_PLUGINS:
        score, model, evidence = plugin.match(
            sys_object_id=sys_object_id,
            sys_descr=sys_descr,
            enterprise_hits=enterprise_hits,
            mac_oui_vendor=mac_oui_vendor,
        )
        # Disambiguate SyROtech vs VSOL sharing 37950
        if plugin.vendor_name == 'VSOL' and 'syrotech' in (sys_descr or '').lower():
            vendor_label = 'SyROtech'
        else:
            vendor_label = plugin.vendor_name

        if score > best_score:
            best_score = score
            best_vendor = vendor_label
            best_model = model or 'Unknown'
            best_plugin = plugin
            best_evidence = evidence

    # Fallback to OrbiNMS 516-PEN SQLite MIB Catalog before returning Unknown
    has_snmp_identity = bool((sys_object_id or '').strip() or (sys_descr or '').strip() or enterprise_hits)
    if has_snmp_identity and best_score < 0.30 and (sys_object_id or '').strip():
        try:
            from app.monitoring.v2.mib_catalog import mib_catalog
            ent = mib_catalog.resolve_enterprise(sys_object_id)
            if ent and ent.get('vendor'):
                v_label = ent['vendor'].replace('-', ' ').title() if ent['vendor'].islower() else ent['vendor']
                return {
                    'vendor': v_label,
                    'model': 'Unknown',
                    'confidence': 0.65,
                    'evidence': [{
                        'signal': 'mib_catalog_pen',
                        'value': f"PEN {ent.get('pen')} ({ent.get('symbol') or ent['vendor']})",
                        'weight': 0.65,
                        'vendor': v_label,
                    }],
                    'plugin': None,
                    'mac_oui_hint': mac_oui_vendor or '',
                }
        except Exception:
            pass

    # Critical guard: Do NOT identify vendor from MAC OUI alone (< 0.30 without SNMP signals)
    if not has_snmp_identity or best_score < 0.30:
        hint_evidence = []
        if mac_oui_vendor:
            hint_evidence.append({
                'signal': 'mac_oui_hint_only',
                'value': mac_oui_vendor,
                'weight': 0.15,
                'note': 'Insufficient without SNMP sysObjectID/sysDescr',
            })
        return {
            'vendor': 'Unknown',
            'model': 'Unknown',
            'confidence': round(best_score if has_snmp_identity else 0.15 if mac_oui_vendor else 0.0, 2),
            'evidence': hint_evidence or best_evidence,
            'plugin': None,
            'mac_oui_hint': mac_oui_vendor or '',
        }

    # Check if Linux / Windows SNMP host agent if no enterprise vendor matched
    return {
        'vendor': best_vendor,
        'model': best_model or 'Unknown',
        'confidence': min(1.0, round(best_score, 2)),
        'evidence': best_evidence,
        'plugin': best_plugin,
        'mac_oui_hint': mac_oui_vendor or '',
    }
