"""Real UDP SNMPv2c integration tests using an in-process PySNMP CommandResponder agent."""

import asyncio
import socket
import threading
import pytest

from pysnmp.carrier.asyncio.dgram import udp
from pysnmp.entity import engine as pysnmp_engine, config as pysnmp_config
from pysnmp.entity.rfc3413 import cmdrsp, context
from pysnmp.smi.builder import MibBuilder

from app.monitoring.v2.snmp_client import SNMPClient


def _find_free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _LocalSNMPAgent:
    """In-process UDP SNMPv2c responder populated with synthetic MIB-2 & IF-MIB OIDs."""

    def __init__(self, port: int, community: str = "public"):
        self.port = port
        self.community = community
        self._ready = threading.Event()
        self._stop_loop = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.err = None

    def start(self):
        self._thread.start()
        if not self._ready.wait(timeout=10):
            raise RuntimeError("SNMP simulator thread failed to bind")
        if self.err:
            raise self.err

    def stop(self):
        if self._stop_loop:
            self._stop_loop.call_soon_threadsafe(self._stop_loop.stop)
        self._thread.join(timeout=5)

    def _run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._stop_loop = loop
        try:
            snmp_eng = pysnmp_engine.SnmpEngine()
            pysnmp_config.addTransport(
                snmp_eng,
                udp.domainName,
                udp.UdpTransport().openServerMode(("127.0.0.1", self.port)),
            )
            pysnmp_config.addV1System(snmp_eng, "sim-area", self.community)
            pysnmp_config.addVacmUser(snmp_eng, 2, "sim-area", "noAuthNoPriv", (1, 3, 6), (1, 3, 6))

            snmp_ctx = context.SnmpContext(snmp_eng)
            mib_instrum = snmp_ctx.getMibInstrum()
            mib_builder: MibBuilder = mib_instrum.getMibBuilder()
            MibScalar, MibScalarInstance = mib_builder.importSymbols(
                "SNMPv2-SMI", "MibScalar", "MibScalarInstance"
            )
            OctetString, Integer32, TimeTicks, Counter64 = mib_builder.importSymbols(
                "SNMPv2-TC", "DisplayString"
            )[0], None, None, None
            from pysnmp.proto import rfc1902

            def export_scalar(sym_name, oid_tuple, val_obj):
                mib_builder.exportSymbols(
                    "__ORBINMS_SIM_MIB",
                    **{
                        sym_name: MibScalar(oid_tuple[:-1], val_obj.clone()),
                        f"{sym_name}Inst": MibScalarInstance(oid_tuple[:-1], (oid_tuple[-1],), val_obj),
                    },
                )

            export_scalar("simSysDescr", (1, 3, 6, 1, 2, 1, 1, 1, 0), rfc1902.OctetString("OrbiNMS Sim Switch OS 1.0"))
            export_scalar("simSysUpTime", (1, 3, 6, 1, 2, 1, 1, 3, 0), rfc1902.TimeTicks(1234500))
            export_scalar("simSysName", (1, 3, 6, 1, 2, 1, 1, 5, 0), rfc1902.OctetString("sim-core-sw-01"))
            export_scalar("simIfDescr1", (1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 1), rfc1902.OctetString("GigabitEthernet0/1"))
            export_scalar("simIfDescr2", (1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 2), rfc1902.OctetString("sfp-sfpplus1"))
            export_scalar("simIfOper1", (1, 3, 6, 1, 2, 1, 2, 2, 1, 8, 1), rfc1902.Integer32(1))
            export_scalar("simIfOper2", (1, 3, 6, 1, 2, 1, 2, 2, 1, 8, 2), rfc1902.Integer32(2))

            cmdrsp.GetCommandResponder(snmp_eng, snmp_ctx)
            cmdrsp.NextCommandResponder(snmp_eng, snmp_ctx)
            cmdrsp.BulkCommandResponder(snmp_eng, snmp_ctx)

            self._ready.set()
            loop.run_forever()
        except Exception as exc:
            self.err = exc
            self._ready.set()
        finally:
            loop.close()


@pytest.fixture(scope="module")
def snmp_simulator():
    port = _find_free_udp_port()
    agent = _LocalSNMPAgent(port=port, community="public")
    agent.start()
    yield ("127.0.0.1", port, "public")
    agent.stop()


def test_snmp_client_real_udp_get_and_walk(snmp_simulator):
    host, port, community = snmp_simulator
    client = SNMPClient(default_community=community, default_port=port, default_timeout=1.5, default_retries=0)
    try:
        ok, oid_str, val, latency = client.get(host, community=community, oids="1.3.6.1.2.1.1.5.0", port=port, timeout=1.5, retries=0)
        assert ok is True
        assert val == "sim-core-sw-01"
        assert latency >= 0.0

        multi = client.get(host, community=community, oids=["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.3.0"], port=port, timeout=1.5, retries=0)
        assert isinstance(multi, dict)
        assert multi.get("1.3.6.1.2.1.1.1.0") == "OrbiNMS Sim Switch OS 1.0"
        assert int(multi.get("1.3.6.1.2.1.1.3.0")) == 1234500

        walked = client.walk(host, community=community, base_oid="1.3.6.1.2.1.2.2.1.2", port=port, timeout=1.5, retries=0)
        assert walked == [
            ("1.3.6.1.2.1.2.2.1.2.1", "GigabitEthernet0/1"),
            ("1.3.6.1.2.1.2.2.1.2.2", "sfp-sfpplus1"),
        ]

        bulked = client.bulk_walk(host, community=community, base_oid="1.3.6.1.2.1.2.2.1.8", port=port, timeout=1.5, retries=0)
        assert [(oid, int(v)) for oid, v in bulked] == [
            ("1.3.6.1.2.1.2.2.1.8.1", 1),
            ("1.3.6.1.2.1.2.2.1.8.2", 2),
        ]

        bad_ok, _, _, _ = client.get(host, community="wrong-community", oids="1.3.6.1.2.1.1.5.0", port=port, timeout=0.6, retries=0)
        assert bad_ok is False
    finally:
        client.close()
