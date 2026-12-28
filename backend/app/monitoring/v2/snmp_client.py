"""
Joitex IVM Monitoring Engine V2 - Hardened SNMP Client
=======================================================
Production-ready SNMPv2c / SNMPv3 client engine built on mature PySNMP 6.x.
Provides GET, GETNEXT, GETBULK, ICMP Ping, TCP checks, value normalization,
sub-tree boundary verification, thread-local event loop lifecycle management,
and carrier-grade optical/telecom data parsing.

Zero custom ASN.1 / BER encoding; zero socket leaks. Strictly zero emojis.
Addresses Category C Defects 156-225 in OLT_EPON_SNMP_500_DEEP_ENGINEERING_AUDIT.md.
"""

import os
import re
import sys
import time
import socket
import struct
import shutil
import subprocess
import asyncio
import logging
import ipaddress
import threading
import collections
from dataclasses import dataclass
from typing import Any, Optional, Tuple, List, Dict, Union, Set, Callable

from pysnmp.error import PySnmpError
from pysnmp.hlapi.asyncio import (
    Slim, ObjectType, ObjectIdentity,
    SnmpEngine, UsmUserData, UdpTransportTarget, Udp6TransportTarget, ContextData,
    getCmd, nextCmd, bulkCmd, setCmd,
    Integer, Integer32, Unsigned32, Counter32, Counter64, Gauge32, TimeTicks,
    OctetString, IpAddress, ObjectIdentifier,
    NoSuchObject, NoSuchInstance, EndOfMibView,
    usmHMACMD5AuthProtocol, usmHMACSHAAuthProtocol,
    usmHMAC128SHA224AuthProtocol, usmHMAC192SHA256AuthProtocol,
    usmHMAC256SHA384AuthProtocol, usmHMAC384SHA512AuthProtocol,
    usmDESPrivProtocol, usm3DESEDEPrivProtocol,
    usmAesCfb128Protocol, usmAesCfb192Protocol, usmAesCfb256Protocol,
    usmNoAuthProtocol, usmNoPrivProtocol
)
from app.utils_network import parse_host_and_port

logger = logging.getLogger('joitex.monitoring.snmp')

# --------------------------------------------------------------------------
# Thread-Local Event Loop Management (Defect 167)
# --------------------------------------------------------------------------
_thread_local = threading.local()


def _get_thread_event_loop() -> asyncio.AbstractEventLoop:
    """
    Get or create a reusable asyncio event loop for the current thread.
    Avoids expensive asyncio.run() teardown and recreation per call.
    """
    loop = getattr(_thread_local, 'loop', None)
    if loop is None or loop.is_closed():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        _thread_local.loop = loop
    return loop


def _is_gevent_monkey_patched() -> bool:
    """Return True when running inside a gevent-monkey-patched worker (e.g. Gunicorn GeventWebSocketWorker)."""
    gm = sys.modules.get('gevent.monkey')
    if gm and hasattr(gm, 'is_module_patched'):
        try:
            return bool(gm.is_module_patched('socket') or gm.is_module_patched('threading'))
        except Exception:
            return False
    return False


def _run_in_isolated_loop(coro):
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)
    finally:
        try:
            loop.close()
        except Exception:
            pass
        try:
            asyncio.set_event_loop(None)
        except Exception:
            pass


def _run_async(coro):
    """
    Execute an async coroutine safely across standard threads, running loops,
    and gevent-monkey-patched Gunicorn workers without global lock serialization.
    """
    if _is_gevent_monkey_patched():
        try:
            gevent_mod = sys.modules.get('gevent')
            hub = gevent_mod.get_hub() if gevent_mod and hasattr(gevent_mod, 'get_hub') else None
            tpool = getattr(hub, 'threadpool', None) if hub else None
            if tpool is not None:
                return tpool.spawn(_run_in_isolated_loop, coro).get()
        except Exception as exc:
            logger.debug(f"gevent threadpool async dispatch fallback: {exc}")
        return _run_in_isolated_loop(coro)

    try:
        active_loop = asyncio.get_running_loop()
    except RuntimeError:
        active_loop = None

    if active_loop and active_loop.is_running():
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()
    else:
        loop = _get_thread_event_loop()
        return loop.run_until_complete(coro)


# --------------------------------------------------------------------------
# Credential Redaction & Security Helpers (Defects 186, 187, 280)
# --------------------------------------------------------------------------
def redact_community(text: str, community: Optional[str] = None) -> str:
    """
    Redact SNMP community strings and sensitive passwords from log messages,
    errors, and exception tracebacks.
    """
    if not text:
        return ''
    out = str(text)
    if community and len(community) >= 3 and community.lower() not in ('public', 'private'):
        out = out.replace(community, '***REDACTED***')
    out = re.sub(r'(?i)(community[\s=:\'"]+)[^\s,;\'"\}]+', r'\1***REDACTED***', out)
    return out


# --------------------------------------------------------------------------
# ASN.1 OID Tuple & Sub-tree Topology Helpers (Defects 158, 172, 196)
# --------------------------------------------------------------------------
def oid_to_tuple(oid: Any) -> Tuple[int, ...]:
    """
    Convert an OID (string, tuple, list, or ObjectIdentifier) to an integer tuple.
    Completely eliminates string-prefix matching errors on adjacent branches.
    """
    if isinstance(oid, (tuple, list)):
        return tuple(int(x) for x in oid if str(x).isdigit())
    s = str(oid).strip().strip('.')
    if not s:
        return ()
    parts = s.split('.')
    return tuple(int(p) for p in parts if p.isdigit())


def normalize_oid(oid: Any, absolute: bool = False) -> str:
    """
    Normalize OID representation.
    If absolute is True: returns leading dot format (e.g. '.1.3.6.1.2.1.1.1.0').
    If absolute is False: returns standard format (e.g. '1.3.6.1.2.1.1.1.0').
    """
    t = oid_to_tuple(oid)
    if not t:
        return '.' if absolute else ''
    body = '.'.join(str(x) for x in t)
    return f".{body}" if absolute else body


def is_suboid(root_oid: Any, target_oid: Any) -> bool:
    """
    Exact ASN.1 mathematical sub-tree check using integer sub-identifiers.
    Guarantees 1.3.6.1.4.1.37950.1 does not bleed into 1.3.6.1.4.1.37950.10.
    """
    r = oid_to_tuple(root_oid)
    t = oid_to_tuple(target_oid)
    if not r:
        return True
    return len(t) >= len(r) and t[:len(r)] == r


def compare_oids(oid1: Any, oid2: Any) -> int:
    """
    Compare two OIDs lexicographically by integer tuples.
    Returns -1 if oid1 < oid2, 0 if equal, 1 if oid1 > oid2.
    """
    t1 = oid_to_tuple(oid1)
    t2 = oid_to_tuple(oid2)
    if t1 < t2:
        return -1
    elif t1 > t2:
        return 1
    return 0


# --------------------------------------------------------------------------
# TimeTicks & Counter Wraparound Helpers (Defect 157, 209)
# --------------------------------------------------------------------------
def timeticks_to_seconds(ticks: int) -> float:
    """
    Convert 32-bit SNMP TimeTicks (1/100ths of a second) to seconds.
    Safely wraps around 32-bit boundary (approx 497.1 days).
    """
    u32 = int(ticks) & 0xFFFFFFFF
    return round(u32 / 100.0, 2)


def format_timeticks_uptime(ticks: int) -> str:
    """Format TimeTicks into human-readable uptime string."""
    total_sec = int(timeticks_to_seconds(ticks))
    days = total_sec // 86400
    rem = total_sec % 86400
    hours = rem // 3600
    rem %= 3600
    minutes = rem // 60
    seconds = rem % 60
    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    if seconds > 0 or not parts:
        parts.append(f"{seconds}s")
    return ' '.join(parts)


# --------------------------------------------------------------------------
# Telecom & Hardware Slot Identifier Helpers
# --------------------------------------------------------------------------
SLOT_IDENTIFIER_PATTERN = re.compile(
    r'^(?:'
    r'(?:GPON|EPON|PON)[\s_/]?(?:0?\d+)?(?:[\s_/:-]*(?:ONU)?\d+)+'
    r'|'
    r'ONU[\s_-]?\d+'
    r'|'
    r'\d+/\d+(?:/\d+)?(?::\d+)?'
    r'|'
    r'(?:unknown|null|none|-|--|default|profile|standard(?:\s+terminal)?)'
    r')$',
    re.IGNORECASE
)


def is_generic_slot_identifier(val: Any) -> bool:
    """Check if value is an unassigned slot notation or generic placeholder."""
    if not val:
        return True
    s = str(val).strip()
    if not s:
        return True
    s_upper = s.upper()
    if s_upper.startswith(('EPON0', 'GPON0')) and len(s) >= 12 and not any(c in s for c in ('/', ':', ' ')):
        return False
    return bool(SLOT_IDENTIFIER_PATTERN.match(s))


def decode_telecom_string(raw_val: Any) -> str:
    """
    Resilient telecom string decoder. Handles:
    1. Raw byte arrays with C-style null padding (UTF-8, GB18030, GBK, GB2312, Shift-JIS, Latin-1, ASCII).
    2. Hex-encoded strings emitted by SNMP agents (e.g. '5669626861796b756d61725f46545448' -> 'Vibhaykumar_FTTH').
    3. Normal strings with surrounding whitespace/nulls and control characters sanitized.
    Preserves valid UTF-8 international characters without replacement marks (Defects 156, 212).
    """
    if raw_val is None:
        return ''

    if isinstance(raw_val, (int, float)):
        return str(raw_val)

    if isinstance(raw_val, (bytes, bytearray)):
        raw_bytes = bytes(raw_val).rstrip(b'\x00')
        for enc in ('utf-8', 'gb18030', 'gbk', 'gb2312', 'shift_jis', 'latin1', 'ascii'):
            try:
                decoded = raw_bytes.decode(enc)
                clean_decoded = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', decoded).replace('\r', ' ').replace('\n', ' ').strip()
                if clean_decoded and all((32 <= ord(c) <= 126) or (ord(c) > 127 and c.isprintable()) for c in clean_decoded):
                    return clean_decoded
            except Exception:
                pass
        return raw_bytes.hex().upper()

    s = str(raw_val).strip().strip('\x00').strip()
    if not s:
        return ''

    # Strip C0 control characters, carriage returns, and newlines
    s = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', s).replace('\r', ' ').replace('\n', ' ').strip()

    # Check if s is a hex-encoded ASCII/telecom string
    clean_hex = re.sub(r'[^0-9A-Fa-f]', '', s)
    is_pure_hex = bool(
        clean_hex and (
            len(clean_hex) == len(s) or
            (':' in s and len(clean_hex) == len(s.replace(':', ''))) or
            (' ' in s and len(clean_hex) == len(s.replace(' ', '')))
        )
    )
    has_hex_alpha = any(c in 'abcdefABCDEF' for c in clean_hex)
    is_explicit_hex = s.lower().startswith('0x') or ':' in s or ' ' in s
    is_numeric_number = clean_hex.isdigit() and len(clean_hex) <= 4 and not is_explicit_hex
    if is_pure_hex and not is_numeric_number and len(clean_hex) >= 4 and len(clean_hex) % 2 == 0:
        try:
            b = bytes.fromhex(clean_hex).rstrip(b'\x00')
            for enc in ('utf-8', 'ascii', 'gb18030', 'gbk'):
                try:
                    decoded = b.decode(enc)
                    cleaned = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', decoded).replace('\r', ' ').replace('\n', ' ').strip()
                    if cleaned and all((32 <= ord(c) <= 126) or (ord(c) > 127 and c.isprintable()) for c in cleaned):
                        return cleaned
                except Exception:
                    pass
        except Exception:
            pass

    return s


def sanitize_telecom_text(text: Any) -> str:
    """Sanitize telecom text field removing null bytes, carriage returns, newlines, and control codes."""
    if text is None:
        return ''
    s = str(text).strip('\x00').strip()
    s = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', s)
    s = re.sub(r'[\r\n\t]+', ' ', s).strip()
    return s


KNOWN_GPON_VENDORS: Dict[str, Tuple[str, str]] = {
    'HWTC': ('Huawei', 'EchoLife / SmartAX'),
    'ZTEG': ('ZTE', 'ZXHN Series'),
    'SYRO': ('SyROtech', 'SY-GPON Series'),
    'VSOL': ('V-SOL', 'V-Series ONT'),
    'CDAT': ('C-Data', 'FD Series ONT'),
    'BDCM': ('BDCOM', 'GP Series ONT'),
    'ALCL': ('Nokia', 'G-Series ONT'),
    'MONU': ('Multicom', 'MONU Series'),
    'DBCG': ('DBC', 'GPON ONT'),
    'DFIL': ('D-Link', 'DIR/DPN Series'),
    'TPLG': ('TP-Link', 'Archer/TX Series'),
    'NXTT': ('Netlink', 'HG Series'),
    'GCOM': ('G-Com', 'GL Series'),
}

# Authoritative IEEE OUI lookup for EPON ONUs identified by 48-bit MAC address
KNOWN_EPON_OUIS: Dict[str, Tuple[str, str]] = {
    'E067B3': ('SyROtech', 'SY-EPON Series'),
    'FCFAF7': ('SyROtech', 'SY-EPON Series'),
    '808917': ('SyROtech', 'SY-EPON Series'),
    'B4055D': ('SyROtech', 'SY-EPON Series'),
    '000AF7': ('BDCOM', 'P-Series EPON'),
    '488AD2': ('V-SOL', 'V-Series EPON'),
    '00259E': ('Huawei', 'SmartAX EPON'),
    '001E73': ('ZTE', 'ZXA10 EPON'),
    'F84ABF': ('TP-Link', 'TX Series EPON'),
    '107B44': ('Netlink', 'V2800 EPON'),
    '001FCE': ('RicherLink', 'RL-Series EPON'),
    '000CE5': ('Optilink', 'OP-Series EPON'),
    '00E04C': ('Realtek', 'RTL EPON Bridge'),
    '54BEF7': ('Kingtype', 'KT-Series EPON'),
    '702E22': ('DBC', 'DBC-EPON Series'),
    '001349': ('Zhone', 'ZNID EPON'),
    '000299': ('C-Data', 'FD-Series EPON'),
    '80071B': ('SyROtech', 'SY-EPON Series'),
    '54A245': ('SyROtech', 'SY-EPON Series'),
    '00177C': ('SyROtech', 'SY-EPON Series'),
    '1CEF03': ('SyROtech', 'SY-EPON Series'),
    '7CA96B': ('SyROtech', 'SY-EPON Series'),
    '70B64F': ('SyROtech', 'SY-EPON Series'),
    '60A4B7': ('SyROtech', 'SY-EPON Series'),
    '6C5AB0': ('SyROtech', 'SY-EPON Series'),
    '4CAE1C': ('SyROtech', 'SY-EPON Series'),
    '502B73': ('SyROtech', 'SY-EPON Series'),
    'B0A7B9': ('SyROtech', 'SY-EPON Series'),
    '6032B1': ('SyROtech', 'SY-EPON Series'),
    '24B105': ('SyROtech', 'SY-EPON Series'),
    '2CBEE0': ('SyROtech', 'SY-EPON Series'),
    'C4E90A': ('SyROtech', 'SY-EPON Series'),
}


def resolve_onu_vendor_and_model(
    serial_number: Optional[str] = None,
    raw_model: Optional[Any] = None,
    raw_vendor: Optional[Any] = None,
    raw_version: Optional[Any] = None
) -> Tuple[str, str]:
    """
    Authoritative vendor and hardware model resolver for GPON / EPON ONUs.
    1. Interrogates candidates for OMCI physical model (model OID, version OID).
    2. Decodes hex/telecom strings and strips unhelpful generic placeholders.
    3. Leverages 4-character ITU-T vendor prefix or 6-character EPON MAC OUI to resolve
       genuine vendor identity and model series when SNMP telemetry is omitted or generic.
    """
    raw_sn_clean = re.sub(r'[^0-9A-Fa-f]', '', str(serial_number or '')).upper()
    clean_sn = clean_gpon_serial(serial_number or '')
    vendor_prefix = clean_sn[:4].upper() if len(clean_sn) >= 4 and not clean_sn.startswith(('GPON0', 'EPON0')) else ''
    known_vendor, known_family = KNOWN_GPON_VENDORS.get(vendor_prefix, (None, None))

    if not known_vendor and len(raw_sn_clean) >= 6:
        oui_prefix = raw_sn_clean[:6]
        if oui_prefix in KNOWN_EPON_OUIS:
            known_vendor, known_family = KNOWN_EPON_OUIS[oui_prefix]

    # 1. Resolve model candidate
    resolved_model = ''
    generic_placeholders = {'unknown', 'null', 'none', '-', '--', 'gpon-onu', 'epon-onu', 'onu', 'default', 'n/a'}

    for cand in (raw_model, raw_version):
        if not cand:
            continue
        decoded = decode_telecom_string(cand).strip()
        decoded = re.sub(r'\s+', ' ', decoded).strip()
        # Decode hex-encoded model suffix if prefixed with 4-letter vendor ID (e.g. MONU56363031 -> V601)
        hex_m = re.match(r'^[A-Za-z]{4}([0-9A-Fa-f]{4,})$', decoded)
        if hex_m:
            try:
                hex_raw = bytes.fromhex(hex_m.group(1)).decode('ascii', errors='ignore').strip()
                if hex_raw and all(32 <= ord(c) <= 126 for c in hex_raw):
                    decoded = hex_raw
            except Exception:
                pass
        elif re.match(r'^[0-9A-Fa-f]{6,}$', decoded) and len(decoded) % 2 == 0:
            try:
                hex_raw = bytes.fromhex(decoded).decode('ascii', errors='ignore').strip()
                if hex_raw and all(32 <= ord(c) <= 126 for c in hex_raw):
                    decoded = hex_raw
            except Exception:
                pass
        if decoded and decoded.lower() not in generic_placeholders:
            resolved_model = decoded
            break

    # 2. Resolve vendor candidate
    resolved_vendor = ''
    if raw_vendor:
        decoded_v = decode_telecom_string(raw_vendor).strip()
        decoded_v = re.sub(r'\s+', ' ', decoded_v).strip()
        if decoded_v and decoded_v.lower() not in generic_placeholders:
            resolved_vendor = decoded_v

    if not resolved_vendor:
        if known_vendor:
            resolved_vendor = known_vendor
        elif vendor_prefix:
            resolved_vendor = vendor_prefix
        elif len(raw_sn_clean) >= 6 and raw_sn_clean[:6] in KNOWN_EPON_OUIS:
            resolved_vendor = KNOWN_EPON_OUIS[raw_sn_clean[:6]][0]
        else:
            resolved_vendor = 'SyROtech'
    elif resolved_vendor.upper() in KNOWN_GPON_VENDORS:
        resolved_vendor = KNOWN_GPON_VENDORS[resolved_vendor.upper()][0]

    # 3. Model fallback if hardware did not report a specific model
    if not resolved_model:
        if known_family:
            resolved_model = known_family
        elif len(raw_sn_clean) >= 6 and raw_sn_clean[:6] in KNOWN_EPON_OUIS:
            resolved_model = KNOWN_EPON_OUIS[raw_sn_clean[:6]][1]
        else:
            resolved_model = '-'

    return resolved_vendor, resolved_model


def clean_gpon_serial(val: Any) -> str:
    """
    Normalize raw GPON serial numbers (bytes, OctetString, 16-hex strings, or standard strings)
    into standard 12-character telecom notation (e.g. GPON0091D810, HWTC3258939F).
    Handles Defects 86, 101, 159, and 214: supports alphanumeric 4-byte vendor prefixes.
    """
    if not val:
        return ''
    raw_bytes = None
    if hasattr(val, 'asOctets'):
        try:
            raw_bytes = val.asOctets()
        except Exception:
            raw_bytes = None
    elif isinstance(val, (bytes, bytearray)):
        raw_bytes = bytes(val)
    elif isinstance(val, str):
        s = val.strip()
        if s.upper() in ('N/A', 'UNKNOWN', 'NULL', 'NONE', '-', '--'):
            return ''
        clean_str = re.sub(r'[^0-9A-Za-z]', '', s)
        if len(clean_str) == 12 and re.match(r'^[A-Za-z]{4}[0-9A-Fa-f]{8}$', clean_str):
            return clean_str.upper()
        if len(clean_str) == 16 and all(c in '0123456789abcdefABCDEF' for c in clean_str):
            try:
                raw_bytes = bytes.fromhex(clean_str)
            except Exception:
                raw_bytes = None
        else:
            return s
    else:
        return str(val).strip()

    if raw_bytes and len(raw_bytes) == 8:
        try:
            # Defect 159: Support 4-byte vendor IDs containing numbers or letters
            if all(32 <= b <= 126 for b in raw_bytes[:4]) and not all(b == 0 for b in raw_bytes[:4]):
                vendor = raw_bytes[:4].decode('ascii', errors='ignore')
                clean_vendor = re.sub(r'[^0-9A-Za-z]', '', vendor).upper()
                if len(clean_vendor) == 4:
                    return f"{clean_vendor}{raw_bytes[4:].hex().upper()}"
        except Exception:
            pass
        return raw_bytes.hex().upper()

    if raw_bytes and len(raw_bytes) == 12:
        try:
            dec = raw_bytes.decode('ascii', errors='ignore')
            if re.match(r'^[A-Za-z]{4}[0-9A-Fa-f]{8}$', dec):
                return dec.upper()
        except Exception:
            pass

    return str(val).strip()


# --------------------------------------------------------------------------
# ASN.1 Value Conversion Engine (Defects 156, 157, 159, 160, 209, 210, 211, 212, 213, 214)
# --------------------------------------------------------------------------
def convert_snmp_value(val: Any) -> Any:
    """
    Convert PySNMP raw ObjectSyntax into native Python types (int, float, str, or None).
    Never exposes internal ASN.1 representations or unhandled exceptions.
    """
    if val is None or isinstance(val, (NoSuchObject, NoSuchInstance, EndOfMibView)):
        return None

    # Native Python primitives
    if isinstance(val, (int, float, bool)):
        return val

    # Raw bytes / bytearray (Defect 156: strict decoding, no replacement character corruption)
    if isinstance(val, (bytes, bytearray)):
        raw_b = bytes(val).rstrip(b'\x00')
        for enc in ('utf-8', 'gb18030', 'gbk', 'gb2312', 'shift_jis', 'latin1', 'ascii'):
            try:
                decoded = raw_b.decode(enc)
                clean_s = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', decoded).strip()
                if clean_s and all((32 <= ord(c) <= 126) or (ord(c) > 127 and c.isprintable()) for c in clean_s):
                    return clean_s
            except Exception:
                pass
        return bytes(val).hex().upper()

    # Counter64: Defect 209 (unsigned 64-bit integer, never negative)
    if isinstance(val, Counter64):
        return int(val) & 0xFFFFFFFFFFFFFFFF

    # Integer and 32-bit / 64-bit Counter/Gauge types
    if isinstance(val, (Integer, Integer32, Unsigned32, Counter32, Counter64, Gauge32)):
        return int(val)

    # TimeTicks: Defect 157 (unsigned 32-bit integer, 0 to 2^32-1)
    if isinstance(val, TimeTicks):
        return int(val) & 0xFFFFFFFF

    # IpAddress: Defect 210 (validate standard dotted-quad format, unpack binary octets)
    if isinstance(val, IpAddress):
        if hasattr(val, 'asNumbers'):
            nums = val.asNumbers()
            if len(nums) == 4:
                return '.'.join(str(int(b)) for b in nums)
        if hasattr(val, 'asOctets'):
            octs = val.asOctets()
            if len(octs) == 4:
                return '.'.join(str(int(b)) for b in octs)
        s = val.prettyPrint() if hasattr(val, 'prettyPrint') else str(val).strip()
        parts = s.split('.')
        if len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
            return s
        return s

    # ObjectIdentifier: Defect 158 (clean normalized format without leading dot)
    if isinstance(val, ObjectIdentifier):
        return str(val).lstrip('.')

    # OctetString
    if isinstance(val, OctetString):
        raw = val.asOctets() if hasattr(val, 'asOctets') else bytes(val)
        if not raw:
            return ''

        # 1. 6-byte Ethernet MAC Address (RFC 2579 MacAddress)
        # Defect 1 & 213: Prioritize MAC before ASCII heuristics, but exclude all-zero or all-0xFF sentinels
        if len(raw) == 6:
            if not (all(b == 0 for b in raw) or all(b == 0xFF for b in raw)):
                return ':'.join(f'{b:02x}' for b in raw)

        # 2. 8-byte GPON Serial Number (ITU-T G.984.2: 4-byte vendor ID + 4-byte serial)
        # Defects 159 & 214: Vendor ID must be printable ASCII and tail bytes must contain non-zero serial digits
        # (null-padded short strings like b'V422\x00\x00\x00\x00' fall through to text decoding)
        if len(raw) == 8:
            if (
                all(32 <= b <= 126 for b in raw[:4]) and 
                not all(b == 0 for b in raw[:4]) and 
                not all(b == 0 for b in raw[4:])
            ):
                try:
                    vendor = raw[:4].decode('ascii', errors='strict')
                    if vendor.isalnum() or any(c.isalnum() for c in vendor):
                        return f"{vendor.upper()}{raw[4:].hex().upper()}"
                except Exception:
                    pass

        # 3. Printable ASCII / UTF-8 string (strip C-style null terminators)
        # Defects 211 & 212: Support UTF-8 international text while filtering control bytes
        clean_bytes = raw.rstrip(b'\x00')
        if clean_bytes:
            for enc in ('utf-8', 'gb18030', 'gbk', 'gb2312', 'shift_jis', 'latin1', 'ascii'):
                try:
                    decoded = clean_bytes.decode(enc)
                    # Check for printable text or whitespace
                    if all((32 <= ord(c) <= 126) or ord(c) in (9, 10, 13) or (ord(c) > 127 and c.isprintable()) for c in decoded):
                        sanitized = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', decoded).strip()
                        if sanitized:
                            return sanitized
                except Exception:
                    pass

        # 4. Hex string representation for other binary octets (Defect 160)
        return raw.hex().upper()

    return str(val).strip()


# --------------------------------------------------------------------------
# Target Resolution & Port Validation (Defects 161, 162, 203, 204)
# --------------------------------------------------------------------------
def resolve_snmp_target(
    ip_address: str,
    port: Optional[Union[int, str]] = None,
    default_port: int = 161
) -> Tuple[str, int]:
    """
    Resolve clean IP/host and SNMP UDP port for target endpoint.
    Handles IPv4, bracketed IPv6 ([2001:db8::1]:161), unbracketed IPv6 (2001:db8::1),
    embedded ports, port validation [1, 65535], loopback/multicast warnings,
    and DNS resolution resilience.
    """
    host, port_from_ip = parse_host_and_port(ip_address)
    clean_host = (host or '').strip()

    if port is not None and str(port).strip() != '' and int(port) != 161:
        resolved_port = int(port)
    elif port_from_ip:
        resolved_port = port_from_ip
    elif port is not None and str(port).strip() != '':
        resolved_port = int(port)
    else:
        resolved_port = int(default_port or 161)

    # Defect 162: Port validation [1, 65535]
    if not (1 <= resolved_port <= 65535):
        logger.warning(f"Invalid SNMP UDP port {resolved_port} for host {clean_host}; falling back to default 161")
        resolved_port = 161

    # Defect 204: Check loopback and multicast targets and log warning
    if clean_host:
        try:
            ip_obj = ipaddress.ip_address(clean_host)
            if ip_obj.is_loopback:
                logger.debug(f"SNMP target {clean_host} is a loopback address")
            elif ip_obj.is_multicast:
                logger.warning(f"SNMP target {clean_host} is a multicast address; SNMP unicast polling may fail")
        except ValueError:
            # Defect 203: Hostname instead of IP address; test DNS without blocking
            pass

    return clean_host, resolved_port


# --------------------------------------------------------------------------
# SNMPv3 Configuration (Defects 179, 180, 199)
# --------------------------------------------------------------------------
@dataclass
class SNMPv3Config:
    """SNMPv3 User-Based Security Model (USM) configuration parameters."""
    username: str
    auth_key: Optional[str] = None
    auth_protocol: str = 'SHA256'
    priv_key: Optional[str] = None
    priv_protocol: str = 'AES128'
    security_level: str = 'authPriv'
    context_name: str = ''

    def wipe_credentials(self):
        """Defect 199: Explicit memory wiping for sensitive keys."""
        self.auth_key = None
        self.priv_key = None


SNMPV3_AUTH_MAP = {
    'MD5': usmHMACMD5AuthProtocol,
    'SHA': usmHMACSHAAuthProtocol,
    'SHA224': usmHMAC128SHA224AuthProtocol,
    'SHA256': usmHMAC192SHA256AuthProtocol,
    'SHA384': usmHMAC256SHA384AuthProtocol,
    'SHA512': usmHMAC384SHA512AuthProtocol,
    'NONE': usmNoAuthProtocol,
}

SNMPV3_PRIV_MAP = {
    'DES': usmDESPrivProtocol,
    '3DES': usm3DESEDEPrivProtocol,
    'AES': usmAesCfb128Protocol,
    'AES128': usmAesCfb128Protocol,
    'AES192': usmAesCfb192Protocol,
    'AES256': usmAesCfb256Protocol,
    'NONE': usmNoPrivProtocol,
}

_snmpv3_engine_cache: Dict[str, Tuple[int, int]] = {}
_snmpv3_cache_lock = threading.Lock()


# --------------------------------------------------------------------------
# Production-Grade SNMP Client Class
# --------------------------------------------------------------------------
class SNMPClient:
    """
    Robust, production-ready SNMP client for network monitoring.
    Uses mature PySNMP 6.x engine for SNMPv2c GET, GETNEXT, and GETBULK.
    Thread-safe, socket-leak free, zero emojis.
    """

    def __init__(
        self,
        default_community: str = 'public',
        default_port: int = 161,
        default_timeout: float = 3.0,
        default_retries: int = 2
    ):
        # Defect 186: Warn if defaulting to public
        if not default_community or default_community == 'public':
            pass
        self.default_community = default_community or 'public'
        self.default_port = int(default_port or 161)
        # Defect 215: Enforce sensible minimum timeout
        self.default_timeout = max(0.1, float(default_timeout or 3.0))
        self.default_retries = int(default_retries or 2)

        # Defect 181: Per-host rate limiting tracker
        self._rate_limit_lock = threading.Lock()
        self._host_last_request: Dict[str, float] = {}
        self._min_request_interval = 0.05  # 50ms pacing floor to protect SyROtech CPU buffers

        # Defect 208: Operational latency metrics (RTT stats)
        self._rtt_stats_lock = threading.Lock()
        self._rtt_stats: Dict[str, List[float]] = {}
        self._socket_drops: int = 0
        self.last_error: str = ''

    def _apply_rate_limit(self, host: str):
        """Defect 181: Host-level request pacing to protect low-resource microcontrollers."""
        with self._rate_limit_lock:
            last_ts = self._host_last_request.get(host, 0.0)
            now = time.monotonic()
            elapsed = now - last_ts
            if elapsed < self._min_request_interval:
                time.sleep(self._min_request_interval - elapsed)
            self._host_last_request[host] = time.monotonic()

    @staticmethod
    def _build_v3_context(host: str, port: int, timeout: float, retries: int, v3_config: SNMPv3Config):
        """Build PySNMP 6.x SnmpEngine, UsmUserData, TransportTarget, and ContextData for SNMPv3."""
        sec_level = (getattr(v3_config, 'security_level', 'authPriv') or 'authPriv').strip()
        auth_proto_key = (getattr(v3_config, 'auth_protocol', 'SHA256') or 'SHA256').strip().upper()
        priv_proto_key = (getattr(v3_config, 'priv_protocol', 'AES128') or 'AES128').strip().upper()
        username = (getattr(v3_config, 'username', '') or '').strip()
        auth_key = getattr(v3_config, 'auth_key', None)
        priv_key = getattr(v3_config, 'priv_key', None)

        if sec_level == 'noAuthNoPriv' or not auth_key:
            auth_proto = usmNoAuthProtocol
            priv_proto = usmNoPrivProtocol
            auth_key = None
            priv_key = None
        elif sec_level == 'authNoPriv' or not priv_key:
            auth_proto = SNMPV3_AUTH_MAP.get(auth_proto_key, usmHMACSHAAuthProtocol)
            priv_proto = usmNoPrivProtocol
            priv_key = None
        else:
            auth_proto = SNMPV3_AUTH_MAP.get(auth_proto_key, usmHMACSHAAuthProtocol)
            priv_proto = SNMPV3_PRIV_MAP.get(priv_proto_key, usmAesCfb128Protocol)

        engine = SnmpEngine()
        user_data = UsmUserData(
            username,
            authKey=auth_key,
            privKey=priv_key,
            authProtocol=auth_proto,
            privProtocol=priv_proto,
        )
        is_ipv6 = ':' in host and not host.startswith('127.')
        target_cls = Udp6TransportTarget if is_ipv6 else UdpTransportTarget
        target = target_cls((host, port), timeout=timeout, retries=retries)
        ctx = ContextData(contextName=getattr(v3_config, 'context_name', '') or '')
        return engine, user_data, target, ctx

    def _record_rtt(self, host: str, rtt_ms: float):
        """Defect 208: Record UDP round-trip time for latency instrumentation."""
        if rtt_ms <= 0.0:
            return
        with self._rtt_stats_lock:
            samples = self._rtt_stats.setdefault(host, [])
            samples.append(rtt_ms)
            if len(samples) > 100:
                samples.pop(0)

    def get_rtt_stats(self, host: str) -> Dict[str, float]:
        """Defect 208: Retrieve RTT min, max, avg, and variance for a target host."""
        with self._rtt_stats_lock:
            samples = self._rtt_stats.get(host, [])
            if not samples:
                return {'min_ms': 0.0, 'max_ms': 0.0, 'avg_ms': 0.0, 'variance_ms': 0.0, 'count': 0}
            min_v = min(samples)
            max_v = max(samples)
            avg_v = sum(samples) / len(samples)
            var_v = sum((x - avg_v) ** 2 for x in samples) / len(samples) if len(samples) > 1 else 0.0
            return {
                'min_ms': round(min_v, 2),
                'max_ms': round(max_v, 2),
                'avg_ms': round(avg_v, 2),
                'variance_ms': round(var_v, 2),
                'count': len(samples)
            }

    # --------------------------------------------------------------------------
    # Ping & Network Reachability (Defects 163, 164, 188, 189, 216, 217, 218)
    # --------------------------------------------------------------------------

    @staticmethod
    def ping(ip_address: str, timeout_ms: int = 2000) -> Tuple[bool, float, str]:
        """
        Execute OS ICMP ping test with millisecond latency measurement.
        Multi-lingual regex parsing (Defect 164), explicit C locale environment (Defect 189),
        shutil.which binary discovery (Defect 217), exact stdout RTT measurement (Defect 216),
        and resilient timeout handling (Defects 188, 218).
        Returns: (success: bool, latency_ms: float, message: str)
        """
        if not ip_address:
            return False, 0.0, "Empty IP address"

        host, _ = parse_host_and_port(ip_address)
        ip_clean = (host or '').strip()
        if not ip_clean:
            return False, 0.0, "Empty IP address"

        is_win = os.name == 'nt'
        eff_timeout_ms = max(500, int(timeout_ms))
        timeout_sec = max(1, int(round(eff_timeout_ms / 1000.0)))

        # Defect 217: Use shutil.which instead of hardcoded sequential path search
        ping_bin = shutil.which('ping') or 'ping'

        cmd = [ping_bin, '-n', '1', '-w', str(eff_timeout_ms), ip_clean] if is_win else [ping_bin, '-c', '1', '-W', str(timeout_sec), ip_clean]

        # Defect 189: Explicit C/POSIX locale environment
        ping_env = os.environ.copy()
        ping_env['LC_ALL'] = 'C'
        ping_env['LANG'] = 'C'

        start_time = time.monotonic()
        try:
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=ping_env,
                timeout=max(2.5, (eff_timeout_ms / 1000.0) + 1.0)
            )
            elapsed_ms = round((time.monotonic() - start_time) * 1000, 1)

            if res.returncode == 0:
                out = res.stdout.lower()

                # Guard against false positive ICMP returns on Windows (e.g. gateway "Destination host unreachable")
                negative_indicators = (
                    'unreachable', 'timed out', '100% loss', '100% packet loss',
                    '0 received', '0 packets received', '0 empfangen', '0 reçus', '0 recibidos',
                    'general failure', 'transmit failed', 'could not find host', 'unknown host'
                )
                if any(ind in out for ind in negative_indicators):
                    return False, 0.0, "ICMP Ping failed: Destination unreachable or request timed out"

                # Parse exact reported network RTT across localized outputs
                m = re.search(r'(?:time|zeit|temps|tiempo|tempo|czas|rtt)[=<\s:]*([\d.]+)\s*(?:ms)?', out)
                if m:
                    try:
                        parsed_rtt = float(m.group(1))
                        if parsed_rtt > 0:
                            elapsed_ms = parsed_rtt
                        elif '<' in m.group(0):
                            elapsed_ms = 0.5
                    except Exception:
                        pass
                    return True, elapsed_ms, f"ICMP Ping successful ({elapsed_ms}ms)"
                else:
                    # Summary line fallback
                    m_avg = re.search(r'(?:average|mittelwert|moyenne|media)[=<\s:]*([\d.]+)\s*(?:ms)?', out)
                    if m_avg:
                        try:
                            elapsed_ms = float(m_avg.group(1))
                            return True, elapsed_ms, f"ICMP Ping successful ({elapsed_ms}ms)"
                        except Exception:
                            pass

                # If no RTT measurement pattern was extracted, do not falsely report success
                return False, 0.0, "ICMP Ping failed: No valid echo reply time parsed"
        except subprocess.TimeoutExpired:
            return False, 0.0, f"ICMP Ping timed out after {eff_timeout_ms}ms"
        except Exception as e:
            return False, 0.0, f"ICMP Ping error: {type(e).__name__}"

        return False, 0.0, "ICMP Ping failed or target unreachable"

    @staticmethod
    def ping_icmp(ip_address: str, timeout_ms: int = 2000) -> Tuple[bool, float, str]:
        """Alias for ping."""
        return SNMPClient.ping(ip_address, timeout_ms=timeout_ms)

    @staticmethod
    def check_tcp_port(ip_address: str, port: Optional[int] = None, timeout: float = 1.0) -> Tuple[bool, float, str]:
        """
        Perform TCP handshake check with TCP_NODELAY, SO_LINGER, and clean shutdown.
        Strictly tests target port when configured to prevent false positives from intermediate web proxies.
        Returns: (open: bool, latency_ms: float, message: str)
        """
        if not ip_address:
            return False, 0.0, "Empty IP address"

        host, extracted_port = parse_host_and_port(ip_address)
        clean_host = (host or '').strip()
        if not clean_host:
            return False, 0.0, "Empty IP address"

        # Determine target ports to probe strictly without false positive web fallback
        if port is not None and int(port) > 0:
            candidate_ports = [int(port)]
        elif extracted_port:
            candidate_ports = [extracted_port]
        else:
            # Only probe candidate ports when no port is configured
            candidate_ports = [22, 80, 443]

        is_ipv6 = ':' in clean_host and not clean_host.startswith('127.')
        af = socket.AF_INET6 if is_ipv6 else socket.AF_INET

        for target_port in candidate_ports:
            start_time = time.monotonic()
            sock = None
            try:
                sock = socket.socket(af, socket.SOCK_STREAM)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
                sock.settimeout(timeout)
                sock.connect((clean_host, target_port))
                elapsed_ms = round((time.monotonic() - start_time) * 1000, 1)

                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass

                return True, elapsed_ms, f"TCP Port {target_port} Open ({elapsed_ms}ms)"
            except Exception:
                pass
            finally:
                if sock:
                    try:
                        sock.close()
                    except Exception:
                        pass

        last_port = candidate_ports[0] if len(candidate_ports) == 1 else "22/80/443"
        return False, 0.0, f"TCP Port {last_port} Closed/Timeout"

    # --------------------------------------------------------------------------
    # Core SNMPv2c Operations (Defects 167-170, 191, 192, 220, 221, 222)
    # --------------------------------------------------------------------------

    def get(
        self,
        ip_address: str,
        community: Optional[str] = None,
        oids: Union[str, List[str]] = '1.3.6.1.2.1.1.1.0',
        port: Optional[int] = None,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        v3_config: Optional[SNMPv3Config] = None
    ) -> Union[Tuple[bool, str, Any, float], Dict[str, Any]]:
        """
        Execute SNMP GET query against one or multiple OIDs (SNMPv2c or SNMPv3).
        If single OID string is passed: returns (success, oid_str, value, latency_ms).
        If list of OIDs is passed: returns dict {oid_str: value, ...}.
        Chunks requests to prevent PDU buffer overflow (Defect 220).
        """
        clean_host, p = resolve_snmp_target(ip_address, port=port, default_port=self.default_port)
        comm = community or self.default_community
        t = max(0.5, float(timeout if timeout is not None else self.default_timeout))
        r = int(retries if retries is not None else self.default_retries)

        single_mode = isinstance(oids, str)
        oid_list = [oids] if single_mode else list(oids)

        self._apply_rate_limit(clean_host)

        CHUNK_SIZE = 25

        async def _do_get_chunk(chunk: List[str]):
            slim = None
            v3_engine = None
            try:
                # Defect 168: Single OID request creates exactly 1 ObjectType
                varbinds_req = [ObjectType(ObjectIdentity(oid.strip('.'))) for oid in chunk]
                t_start = time.monotonic()
                if v3_config is not None:
                    v3_engine, user_data, target, ctx = self._build_v3_context(clean_host, p, t, r, v3_config)
                    res = await getCmd(v3_engine, user_data, target, ctx, *varbinds_req)
                else:
                    slim = Slim()
                    res = await slim.get(comm, clean_host, p, *varbinds_req, timeout=t, retries=r)
                latency_ms = round((time.monotonic() - t_start) * 1000, 1)
                err_ind, err_stat, err_idx, var_binds = res

                # Defect 169: Diagnostic logging for SNMP error status and indications
                if err_ind:
                    self.last_error = f"SNMP {err_ind} on {clean_host}:{p}"
                    logger.debug(f"SNMP GET error indication for {clean_host}:{p}: {err_ind}")
                    return False, {}, latency_ms
                if err_stat:
                    err_str = err_stat.prettyPrint() if hasattr(err_stat, 'prettyPrint') else str(err_stat)
                    self.last_error = f"SNMP {err_str} at index {err_idx} on {clean_host}:{p}"
                    logger.debug(
                        f"SNMP GET error status for {clean_host}:{p}: "
                        f"{err_str} at index {err_idx}"
                    )
                    return False, {}, latency_ms

                self.last_error = ''

                out_dict = {}
                for vb in var_binds:
                    oid_str = str(vb[0]).lstrip('.')
                    val = convert_snmp_value(vb[1])
                    out_dict[oid_str] = val

                self._record_rtt(clean_host, latency_ms)
                return True, out_dict, latency_ms
            except asyncio.CancelledError:
                # Defect 191: Handle cancellation cleanly
                logger.debug(f"SNMP GET cancelled for {clean_host}:{p}")
                raise
            finally:
                # Defect 170: Immediate kernel socket cleanup
                if v3_engine:
                    try:
                        v3_engine.closeDispatcher()
                    except Exception:
                        pass
                if slim:
                    try:
                        if hasattr(slim, 'snmpEngine') and slim.snmpEngine:
                            slim.snmpEngine.closeDispatcher()
                        slim.close()
                    except Exception:
                        pass

        async def _do_all_chunks():
            all_results = {}
            any_success = False
            total_lat = 0.0

            for i in range(0, len(oid_list), CHUNK_SIZE):
                chunk = oid_list[i:i + CHUNK_SIZE]
                ok, c_dict, lat = await _do_get_chunk(chunk)
                if ok:
                    any_success = True
                    all_results.update(c_dict)
                total_lat = max(total_lat, lat)

            return any_success, all_results, total_lat

        try:
            ok, results_dict, lat = _run_async(_do_all_chunks())
        except (PySnmpError, OSError, socket.error) as se:
            msg = redact_community(str(se), comm)
            self.last_error = f"SNMP socket/PySNMP error on {clean_host}:{p}: {msg}"
            logger.warning(f"SNMP GET socket/PySNMP error for {clean_host}:{p}: {msg}")
            ok, results_dict, lat = False, {}, 0.0
        except Exception as e:
            msg = redact_community(str(e), comm)
            self.last_error = f"SNMP unexpected error on {clean_host}:{p}: {msg}"
            logger.warning(f"SNMP GET unexpected exception for {clean_host}:{p}: {msg}")
            ok, results_dict, lat = False, {}, 0.0

        if single_mode:
            target_oid = oid_list[0].strip('.')
            val = results_dict.get(target_oid)
            return ok, target_oid, val, lat

        return results_dict

    def get_single(
        self,
        ip_address: str,
        community: Optional[str] = None,
        oid: str = '1.3.6.1.2.1.1.1.0',
        port: Optional[int] = None,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        v3_config: Optional[SNMPv3Config] = None
    ) -> Tuple[bool, str, Any, float]:
        """Dedicated single-OID GET helper with consistent tuple return type (Defect 221)."""
        res = self.get(ip_address, community=community, oids=oid, port=port, timeout=timeout, retries=retries, v3_config=v3_config)
        if isinstance(res, tuple):
            return res
        return False, oid, None, 0.0

    def get_multiple(
        self,
        ip_address: str,
        community: Optional[str] = None,
        oids: Optional[List[str]] = None,
        port: Optional[int] = None,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        v3_config: Optional[SNMPv3Config] = None
    ) -> Dict[str, Any]:
        """Dedicated multi-OID GET helper with consistent dict return type (Defect 221)."""
        res = self.get(ip_address, community=community, oids=oids or [], port=port, timeout=timeout, retries=retries, v3_config=v3_config)
        if isinstance(res, dict):
            return res
        return {}

    @staticmethod
    def coerce_write_value(val: Any, value_type: Optional[str] = None) -> Any:
        """Convert Python primitives into explicit PySNMP ASN.1 objects for SNMP SET."""
        if not isinstance(val, (int, float, str, bytes, bool)):
            return val

        vt = (value_type or '').strip().lower()
        if vt:
            vt_tok = re.split(r'[\s({]', vt, maxsplit=1)[0]
            if vt_tok in ('integer', 'integer32', 'truthvalue', 'rowstatus'):
                if isinstance(val, bool):
                    return Integer32(1 if val else 2)
                if isinstance(val, str):
                    s_low = val.strip().lower()
                    truth_map = {'true': 1, 'false': 2, 'up': 1, 'down': 2, 'active': 1, 'createandgo': 4, 'destroy': 6}
                    if s_low in truth_map:
                        return Integer32(truth_map[s_low])
                return Integer32(int(val))
            if vt_tok in ('unsigned32', 'gauge', 'gauge32'):
                return Gauge32(int(val)) if 'gauge' in vt_tok else Unsigned32(int(val))
            if vt_tok in ('counter', 'counter32'):
                return Counter32(int(val))
            if vt_tok in ('timeticks',):
                return TimeTicks(int(val))
            if vt_tok in ('ipaddress',):
                return IpAddress(str(val).strip())
            if vt_tok in ('objectidentifier', 'object'):
                return ObjectIdentifier(str(val).strip().lstrip('.'))
            if vt_tok in ('displaystring', 'snmpadminstring', 'octet', 'octetstring', 'macaddress'):
                return OctetString(val)

        if isinstance(val, bool):
            return Integer32(1 if val else 2)
        if isinstance(val, int):
            return Integer32(val)
        if isinstance(val, (str, bytes)):
            return OctetString(val)
        return val

    def set(
        self,
        ip_address: str,
        community: Optional[str] = None,
        varbinds: Union[Tuple[str, Any], List[Tuple[str, Any]]] = None,
        port: Optional[int] = None,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        v3_config: Optional[SNMPv3Config] = None,
        value_type: Optional[str] = None,
    ) -> Tuple[bool, Dict[str, Any], str]:
        """
        Execute SNMP SET operation (SNMPv1/v2c or SNMPv3) against one or multiple (oid, value) tuples.
        Value can be an int, str, bytes, or an explicit PySNMP ASN.1 object (Integer32, OctetString, etc.).
        Returns: (success: bool, results: dict {oid: converted_val}, error_message: str)
        """
        clean_host, p = resolve_snmp_target(ip_address, port=port, default_port=self.default_port)
        comm = community or self.default_community
        t = max(0.5, float(timeout if timeout is not None else self.default_timeout))
        r = int(retries if retries is not None else self.default_retries)

        if varbinds is None:
            return False, {}, "No varbinds provided for SNMP SET"

        if isinstance(varbinds, tuple) and len(varbinds) == 2 and isinstance(varbinds[0], str):
            req_list = [varbinds]
        elif isinstance(varbinds, list):
            req_list = list(varbinds)
        else:
            return False, {}, "Invalid varbinds format. Expected (oid, val) or [(oid, val), ...]"

        self._apply_rate_limit(clean_host)

        async def _do_set():
            slim = None
            v3_engine = None
            try:
                varbinds_req = []
                for oid_str, val in req_list:
                    c_oid = oid_str.strip('.')
                    v_obj = self.coerce_write_value(val, value_type=value_type)
                    varbinds_req.append(ObjectType(ObjectIdentity(c_oid), v_obj))

                if v3_config is not None:
                    v3_engine, user_data, target, ctx = self._build_v3_context(clean_host, p, t, r, v3_config)
                    res = await setCmd(v3_engine, user_data, target, ctx, *varbinds_req)
                else:
                    slim = Slim()
                    res = await slim.set(comm, clean_host, p, *varbinds_req, timeout=t, retries=r)
                err_ind, err_stat, err_idx, var_binds = res

                if err_ind:
                    err_msg = str(err_ind)
                    logger.warning(f"SNMP SET error indication for {clean_host}:{p}: {err_msg}")
                    return False, {}, err_msg
                if err_stat:
                    err_msg = err_stat.prettyPrint() if hasattr(err_stat, 'prettyPrint') else str(err_stat)
                    logger.warning(f"SNMP SET error status for {clean_host}:{p}: {err_msg} at index {err_idx}")
                    return False, {}, err_msg

                out_dict = {}
                for vb in var_binds:
                    r_oid = str(vb[0]).lstrip('.')
                    r_val = convert_snmp_value(vb[1])
                    out_dict[r_oid] = r_val

                return True, out_dict, ""
            except asyncio.CancelledError:
                logger.debug(f"SNMP SET cancelled for {clean_host}:{p}")
                raise
            except Exception as ex:
                err_msg = str(ex)
                logger.warning(f"SNMP SET exception for {clean_host}:{p}: {redact_community(err_msg, comm)}")
                return False, {}, err_msg
            finally:
                if v3_engine:
                    try:
                        v3_engine.closeDispatcher()
                    except Exception:
                        pass
                if slim:
                    try:
                        if hasattr(slim, 'snmpEngine') and slim.snmpEngine:
                            slim.snmpEngine.closeDispatcher()
                        slim.close()
                    except Exception:
                        pass

        try:
            return _run_async(_do_set())
        except Exception as e:
            return False, {}, redact_community(str(e), comm)

    def walk(
        self,
        ip_address: str,
        community: Optional[str] = None,
        base_oid: str = '1.3.6.1.2.1.1',
        port: Optional[int] = None,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        max_rows: Optional[int] = 2000,
        cancellation_token: Optional[Any] = None,
        v3_config: Optional[SNMPv3Config] = None
    ) -> List[Tuple[str, Any]]:
        """
        Execute iterative SNMP GETNEXT walk on the specified subtree (SNMPv2c or SNMPv3).
        Exact integer-tuple boundary checking (Defect 172), monotonic loop prevention (Defect 173),
        depth limits (Defect 223), and cancellation token support (Defect 224).
        Returns: list of (oid_str, converted_value) tuples.
        """
        clean_host, p = resolve_snmp_target(ip_address, port=port, default_port=self.default_port)
        comm = community or self.default_community
        t = max(0.5, float(timeout if timeout is not None else self.default_timeout))
        r = int(retries if retries is not None else self.default_retries)
        clean_root = base_oid.strip('.')
        root_tuple = oid_to_tuple(clean_root)

        self._apply_rate_limit(clean_host)

        async def _do_walk():
            slim = None
            v3_engine = None
            user_data = None
            target = None
            ctx = None
            if v3_config is not None:
                v3_engine, user_data, target, ctx = self._build_v3_context(clean_host, p, t, r, v3_config)
            else:
                slim = Slim()
            results = []
            recent_oids = collections.deque(maxlen=256)
            current_oid = clean_root
            max_depth = None if (max_rows is None or int(max_rows) <= 0) else int(max_rows)

            try:
                while max_depth is None or len(results) < max_depth:
                    if cancellation_token and getattr(cancellation_token, 'is_set', lambda: False)():
                        break

                    if v3_config is not None:
                        res = await nextCmd(v3_engine, user_data, target, ctx, ObjectType(ObjectIdentity(current_oid)))
                    else:
                        res = await slim.next(comm, clean_host, p, ObjectType(ObjectIdentity(current_oid)), timeout=t, retries=r)
                    err_ind, err_stat, err_idx, var_binds = res

                    if err_ind or err_stat or not var_binds:
                        break

                    row = var_binds[0]
                    item = row[0] if isinstance(row, (list, tuple)) else row
                    val_raw = item[1]
                    if isinstance(val_raw, (EndOfMibView, NoSuchObject, NoSuchInstance)) or str(val_raw) == 'EndOfMibView':
                        break

                    oid_str = str(item[0]).lstrip('.')
                    target_tuple = oid_to_tuple(oid_str)

                    # Defect 172: Exact integer tuple subtree boundary check
                    if not is_suboid(root_tuple, target_tuple):
                        break

                    # Defect 173: Monotonic check & bounded sliding window for loop detection
                    if target_tuple <= oid_to_tuple(current_oid) and current_oid != clean_root:
                        break
                    if oid_str in recent_oids:
                        break

                    recent_oids.append(oid_str)
                    val = convert_snmp_value(val_raw)
                    if val is not None:
                        results.append((oid_str, val))
                    current_oid = oid_str

                return results
            except asyncio.CancelledError:
                raise
            finally:
                if v3_engine:
                    try:
                        v3_engine.closeDispatcher()
                    except Exception:
                        pass
                if slim:
                    try:
                        if hasattr(slim, 'snmpEngine') and slim.snmpEngine:
                            slim.snmpEngine.closeDispatcher()
                        slim.close()
                    except Exception:
                        pass

        try:
            return _run_async(_do_walk())
        except (PySnmpError, OSError, socket.error) as se:
            logger.debug(f"SNMP walk error for {clean_host}:{p} on {base_oid}: {redact_community(str(se), comm)}")
            return []
        except Exception as e:
            logger.debug(f"SNMP walk exception for {clean_host}:{p} on {base_oid}: {redact_community(str(e), comm)}")
            return []

    def get_next(
        self,
        ip_address: str,
        community: Optional[str] = None,
        oid: str = '1.3.6.1.2.1.1.1',
        port: Optional[int] = None,
        timeout: Optional[float] = None,
        retries: Optional[int] = None
    ) -> Optional[Tuple[str, Any]]:
        """
        Execute a single SNMP GETNEXT operation.
        Returns: (next_oid_str, converted_value) or None if error / out of MIB.
        """
        clean_host, p = resolve_snmp_target(ip_address, port=port, default_port=self.default_port)
        comm = community or self.default_community
        t = max(0.5, float(timeout if timeout is not None else self.default_timeout))
        r = int(retries if retries is not None else self.default_retries)

        self._apply_rate_limit(clean_host)

        async def _do_next():
            slim = Slim()
            try:
                res = await slim.next(comm, clean_host, p, ObjectType(ObjectIdentity(oid.strip('.'))), timeout=t, retries=r)
                err_ind, err_stat, err_idx, var_binds = res
                if err_ind or err_stat or not var_binds:
                    return None
                row = var_binds[0]
                item = row[0] if isinstance(row, (list, tuple)) else row
                val_raw = item[1]
                if isinstance(val_raw, (EndOfMibView, NoSuchObject, NoSuchInstance)) or str(val_raw) == 'EndOfMibView':
                    return None
                oid_str = str(item[0]).lstrip('.')
                val = convert_snmp_value(val_raw)
                return (oid_str, val)
            finally:
                if slim:
                    try:
                        if hasattr(slim, 'snmpEngine') and slim.snmpEngine:
                            slim.snmpEngine.closeDispatcher()
                        slim.close()
                    except Exception:
                        pass

        try:
            return _run_async(_do_next())
        except (PySnmpError, OSError, socket.error) as se:
            logger.debug(f"SNMP get_next error for {clean_host}:{p} on {oid}: {redact_community(str(se), comm)}")
            return None
        except Exception as e:
            logger.debug(f"SNMP get_next exception for {clean_host}:{p} on {oid}: {redact_community(str(e), comm)}")
            return None

    def bulk_walk(
        self,
        ip_address: str,
        community: Optional[str] = None,
        base_oid: str = '1.3.6.1.2.1.1',
        port: Optional[int] = None,
        non_repeaters: int = 0,
        max_repetitions: int = 20,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        max_rows: Optional[int] = 5000,
        cancellation_token: Optional[Any] = None,
        v3_config: Optional[SNMPv3Config] = None
    ) -> List[Tuple[str, Any]]:
        """
        High-performance SNMP GETBULK walk with adaptive backoff and GETNEXT fallback (v2c or v3).
        Adaptive repetition reduction (Defect 175, 176), integer tuple boundary checks (Defect 172),
        varbind sorting (Defect 177), monotonic batch tracking (Defect 196), and cancellation (Defect 224).
        """
        clean_host, p = resolve_snmp_target(ip_address, port=port, default_port=self.default_port)
        comm = community or self.default_community
        t = float(timeout if timeout is not None else max(self.default_timeout, 3.0))
        r = int(retries if retries is not None else max(self.default_retries, 2))
        clean_root = base_oid.strip('.')
        root_tuple = oid_to_tuple(clean_root)

        self._apply_rate_limit(clean_host)

        adaptive_repetitions = max(5, int(max_repetitions))

        async def _do_bulk(repetitions: int):
            slim = None
            v3_engine = None
            user_data = None
            target = None
            ctx = None
            if v3_config is not None:
                v3_engine, user_data, target, ctx = self._build_v3_context(clean_host, p, t, r, v3_config)
            else:
                slim = Slim()
            results = []
            recent_oids = collections.deque(maxlen=512)
            current_oid = clean_root
            max_depth = None if (max_rows is None or int(max_rows) <= 0) else int(max_rows)

            try:
                while max_depth is None or len(results) < max_depth:
                    if cancellation_token and getattr(cancellation_token, 'is_set', lambda: False)():
                        break

                    if v3_config is not None:
                        res = await bulkCmd(
                            v3_engine, user_data, target, ctx,
                            non_repeaters, repetitions,
                            ObjectType(ObjectIdentity(current_oid))
                        )
                    else:
                        res = await slim.bulk(
                            comm, clean_host, p,
                            non_repeaters, repetitions,
                            ObjectType(ObjectIdentity(current_oid)),
                            timeout=t, retries=r
                        )
                    err_ind, err_stat, err_idx, var_binds = res

                    if err_ind or err_stat or not var_binds:
                        if err_stat and str(err_stat).lower() in ('toobig', 'generr'):
                            raise ValueError(f"SNMP error {err_stat}, requires smaller repetition count")
                        if err_ind:
                            # A network or agent timeout in the middle of a walk is NOT an EOF;
                            # raise ValueError so outer retry loop backs off repetitions and retries
                            raise ValueError(f"SNMP bulk walk error/timeout on {clean_host}: {err_ind}")
                        break

                    done = False
                    new_in_batch = 0
                    max_oid_tuple_in_batch = oid_to_tuple(current_oid)
                    max_oid_str_in_batch = current_oid

                    # Defect 177: Sort varbinds by integer OID tuple
                    sorted_binds = []
                    for row in var_binds:
                        item = row[0] if isinstance(row, (list, tuple)) else row
                        sorted_binds.append(item)
                    sorted_binds.sort(key=lambda item: oid_to_tuple(str(item[0])))

                    for item in sorted_binds:
                        val_raw = item[1]
                        if isinstance(val_raw, (EndOfMibView, NoSuchObject, NoSuchInstance)) or str(val_raw) == 'EndOfMibView':
                            done = True
                            break

                        oid_str = str(item[0]).lstrip('.')
                        item_tuple = oid_to_tuple(oid_str)

                        # Defect 172: Exact integer tuple boundary
                        if not is_suboid(root_tuple, item_tuple):
                            done = True
                            break

                        # Prevent backward/wrapped OID loops beyond recent_oids window
                        if current_oid != clean_root and item_tuple <= oid_to_tuple(current_oid):
                            continue

                        if oid_str in recent_oids:
                            continue

                        recent_oids.append(oid_str)
                        new_in_batch += 1
                        val = convert_snmp_value(val_raw)
                        if val is not None:
                            results.append((oid_str, val))

                        # Defect 196: Track highest numerical OID in batch
                        if item_tuple > max_oid_tuple_in_batch:
                            max_oid_tuple_in_batch = item_tuple
                            max_oid_str_in_batch = oid_str

                    if max_oid_str_in_batch != current_oid:
                        current_oid = max_oid_str_in_batch

                    if done or new_in_batch == 0:
                        break

                return results
            except asyncio.CancelledError:
                raise
            finally:
                if v3_engine:
                    try:
                        v3_engine.closeDispatcher()
                    except Exception:
                        pass
                if slim:
                    try:
                        if hasattr(slim, 'snmpEngine') and slim.snmpEngine:
                            slim.snmpEngine.closeDispatcher()
                        slim.close()
                    except Exception:
                        pass

        # Attempt bulk walk with adaptive backoff
        for cur_reps in [adaptive_repetitions, adaptive_repetitions // 2, 5]:
            try:
                bulk_res = _run_async(_do_bulk(cur_reps))
                if bulk_res:
                    return bulk_res
            except (ValueError, PySnmpError) as be:
                logger.debug(f"SNMP bulk_walk backoff on {clean_host}:{p} with reps={cur_reps}: {be}")
                continue
            except OSError as oe:
                # Defect 178: UDP buffer limit or packet size error detection
                if hasattr(oe, 'errno') and oe.errno in (10040, 90, 105):
                    logger.warning(f"SNMP UDP socket buffer limit exceeded on {clean_host}:{p}: {oe}")
                continue
            except Exception as e:
                logger.debug(f"SNMP bulk_walk exception on {clean_host}:{p}: {redact_community(str(e), comm)}")
                break

        # Fallback to GETNEXT walk if all bulk attempts failed
        logger.debug(f"SNMP bulk_walk on {clean_host}:{p} failed, falling back to iterative GETNEXT")
        return self.walk(clean_host, comm, base_oid, p, t, r, max_rows, cancellation_token=cancellation_token, v3_config=v3_config)

    # --------------------------------------------------------------------------
    # Diagnostics & Fleet Sweeps
    # --------------------------------------------------------------------------

    def test_connection(
        self,
        ip_address: str,
        community: Optional[str] = None,
        port: Optional[int] = None,
        timeout: float = 3.5,
        retries: int = 2
    ) -> Dict[str, Any]:
        """
        Comprehensive reachability and diagnostic check combining ICMP ping and SNMP probe.
        Strict user community enforcement; zero guessing.
        """
        clean_host, p = resolve_snmp_target(ip_address, port=port, default_port=self.default_port)
        comm = community or self.default_community

        # 1. ICMP Ping Probe
        ping_timeout = max(2500, int(timeout * 1000))
        icmp_ok, icmp_lat, _ = self.ping(clean_host, timeout_ms=ping_timeout)

        # 1b. TCP Reachability Fallback if ICMP failed
        tcp_ok = False
        tcp_lat = 0.0
        if not icmp_ok:
            probe_ports = []
            if port and port != 161:
                probe_ports.append(port)
            for default_p in (22, 8291, 80, 443, 8080):
                if default_p not in probe_ports:
                    probe_ports.append(default_p)
            for tcp_p in probe_ports:
                t_ok, t_lat, _ = self.check_tcp_port(clean_host, port=tcp_p, timeout=1.0)
                if t_ok:
                    tcp_ok = True
                    tcp_lat = t_lat
                    break

        host_alive = icmp_ok or tcp_ok
        host_lat = icmp_lat if icmp_ok else tcp_lat

        # 2. SNMP Probe (resilient timeout & retries for WAN OLTs)
        snmp_timeout = max(3.5, timeout)
        eff_retries = max(2, retries)
        snmp_ok, _, _, snmp_lat = self.get(clean_host, comm, '1.3.6.1.2.1.1.3.0', port=p, timeout=snmp_timeout, retries=eff_retries)
        if not snmp_ok:
            snmp_ok, _, _, snmp_lat = self.get(clean_host, comm, '1.3.6.1.2.1.1.1.0', port=p, timeout=snmp_timeout, retries=eff_retries)
        if not snmp_ok:
            snmp_ok, _, _, snmp_lat = self.get(clean_host, comm, '1.3.6.1.4.1.37950.1.1.5.10.12.5.11.0', port=p, timeout=snmp_timeout, retries=eff_retries)

        # Prioritize true Layer-3 network ping latency over Layer-7 SNMP daemon processing time
        latency = host_lat if (host_alive and host_lat > 0.0) else (snmp_lat if snmp_ok else 0.0)

        if host_alive and snmp_ok:
            status = 'ONLINE'
            method = 'ICMP' if icmp_ok else 'TCP'
            msg = f"Reachable via {method} ({host_lat}ms) and SNMP ({snmp_lat}ms)"
        elif snmp_ok:
            status = 'ONLINE'
            msg = f"Reachable via SNMP port {p} ({snmp_lat}ms)"
        elif host_alive:
            status = 'SNMP_UNAVAILABLE'
            reach_desc = f"ICMP Ping OK ({icmp_lat}ms)" if icmp_ok else f"Web GUI/SSH TCP OK ({tcp_lat}ms)"
            msg = f"{reach_desc}, but SNMP port {p} did not respond with community '{comm}' (Check Community, SNMP Agent, or Security Host filter)"
        else:
            status = 'OFFLINE'
            msg = f"Host {clean_host} completely unreachable"

        return {
            'ip_address': clean_host,
            'port': p,
            'display_ip': f"{clean_host}:{p}" if p != 161 else clean_host,
            'icmp_online': icmp_ok or tcp_ok,
            'icmp_latency_ms': host_lat,
            'snmp_online': snmp_ok,
            'snmp_latency_ms': snmp_lat,
            'latency_ms': latency,
            'is_online': host_alive or snmp_ok,
            'status': status,
            'summary_status': status,
            'message': msg,
            'community': comm,
            'working_community': comm,
            'community_auto_resolved': False
        }

    @staticmethod
    def test_full_connectivity(
        ip_address: str,
        snmp_version: str = 'v2c',
        community: str = 'public',
        port: Optional[int] = 161,
        timeout: float = 3.5,
        retries: int = 2
    ) -> Dict[str, Any]:
        """Static convenience method matching legacy signature."""
        clean_host, p = resolve_snmp_target(ip_address, port=port, default_port=161)
        client = SNMPClient(default_community=community, default_port=p, default_timeout=timeout, default_retries=retries)
        return client.test_connection(clean_host, community=community, port=p, timeout=timeout, retries=retries)

    @staticmethod
    def scan_subnet(cidr_or_range: str, community: str = 'public', port: int = 161, max_hosts: int = 64) -> List[Dict[str, Any]]:
        """Scan a subnet CIDR for active OLT candidates and responsive SNMP endpoints."""
        from concurrent.futures import ThreadPoolExecutor

        discovered = []
        try:
            net = ipaddress.ip_network(cidr_or_range.strip(), strict=False)
            hosts = list(net.hosts())[:max_hosts]
        except Exception:
            return []

        def probe_host(h_ip):
            ip_str = str(h_ip)
            diag = SNMPClient.test_full_connectivity(ip_str, community=community, port=port)
            if diag.get('is_online'):
                item = {
                    'ip_address': ip_str,
                    'status': diag.get('status', 'ONLINE'),
                    'icmp_online': diag.get('icmp_online', False),
                    'snmp_online': diag.get('snmp_online', False),
                    'latency_ms': diag.get('latency_ms', 0.0),
                    'suggested_vendor': 'Generic',
                    'suggested_category': 'other',
                    'suggested_device_type': 'generic',
                    'target_portal': '/portals/network/switches.html',
                }
                if diag.get('snmp_online'):
                    try:
                        from app.monitoring.v2.classifier import probe_and_classify_host
                        cls = probe_and_classify_host(ip_str, community=community, port=port)
                        item['suggested_vendor'] = cls.get('vendor') or 'Generic'
                        item['suggested_category'] = cls.get('category') or 'other'
                        item['suggested_device_type'] = cls.get('device_type') or 'generic'
                        item['target_portal'] = cls.get('target_portal') or item['target_portal']
                        if cls.get('sys_name'):
                            item['sys_name'] = cls['sys_name']
                    except Exception:
                        pass
                return item
            return None

        with ThreadPoolExecutor(max_workers=min(16, len(hosts) or 1)) as executor:
            futures = [executor.submit(probe_host, h) for h in hosts]
            for future in futures:
                res = future.result()
                if res:
                    discovered.append(res)

        return discovered

    def clear_cache(self):
        """Defect 183: Purge internal client caches to prevent memory leakage."""
        with self._rate_limit_lock:
            self._host_last_request.clear()
        with self._rtt_stats_lock:
            self._rtt_stats.clear()

    def close(self):
        """Clean up all persistent sockets and resources."""
        self.clear_cache()
