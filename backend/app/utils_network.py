"""
Joitex IVM - Network Utilities
==============================
Provides safe parsing, extraction, and formatting for IP addresses, hostnames,
and port numbers across network devices, OLTs, switches, routers, and SNMP clients.
Strictly zero emojis.
"""

import re
from typing import Optional, Tuple, Union

URL_SCHEME_PATTERN = re.compile(r'^https?://', re.IGNORECASE)
IPV6_BRACKETED_PATTERN = re.compile(r'^\[([a-fA-F0-9:]+)\](?::(\d+))?$')


def parse_host_and_port(raw_input: Optional[Union[str, int]], default_port: Optional[int] = None) -> Tuple[str, Optional[int]]:
    """
    Safely extract the clean IP/hostname and optional port from an input string.
    Handles:
      - '103.153.167.6:2210' -> ('103.153.167.6', 2210)
      - '103.153.167.6'      -> ('103.153.167.6', default_port)
      - 'http://103.153.167.6:2210/' -> ('103.153.167.6', 2210)
      - '[2001:db8::1]:2210' -> ('2001:db8::1', 2210)
      - '2001:db8::1'        -> ('2001:db8::1', default_port)
      - '  192.168.1.1:161 ' -> ('192.168.1.1', 161)
    """
    if raw_input is None:
        return ('', default_port)

    s = str(raw_input).strip()
    if not s:
        return ('', default_port)

    # Strip any protocol schemes and trailing slashes if user pasted full URL
    s = URL_SCHEME_PATTERN.sub('', s).rstrip('/')

    # Strip CIDR subnet mask if present (e.g. 10.20.1.1/30 or 192.168.1.1/24 -> 10.20.1.1)
    if '/' in s:
        s = s.split('/', 1)[0].strip()

    # 1. Bracketed IPv6 notation, e.g. [2001:db8::1]:8080 or [::1]
    m_v6 = IPV6_BRACKETED_PATTERN.match(s)
    if m_v6:
        host = m_v6.group(1).strip()
        port_str = m_v6.group(2)
        if port_str:
            try:
                p = int(port_str)
                if 1 <= p <= 65535:
                    return (host, p)
            except (ValueError, TypeError):
                pass
        return (host, default_port)

    # 2. IPv4 or hostname with :port (exactly one colon)
    # Exclude raw IPv6 which contains multiple colons (e.g. 2001:db8::1)
    if s.count(':') == 1:
        parts = s.split(':', 1)
        host = parts[0].strip()
        port_str = parts[1].strip()
        try:
            p = int(port_str)
            if 1 <= p <= 65535:
                return (host, p)
        except (ValueError, TypeError):
            pass
        return (host, default_port)

    # 3. Pure host / IP address without port
    return (s, default_port)


def format_host_and_port(host: str, port: Optional[int] = None, default_port: int = 161) -> str:
    """
    Format a host and port string for display or URLs.
    If port is provided and not equal to default_port, appends ':port'.
    """
    h = (host or '').strip()
    if not h:
        return ''
    if port and int(port) != default_port:
        if ':' in h and not h.startswith('['):
            # IPv6
            return f"[{h}]:{port}"
        return f"{h}:{port}"
    return h
