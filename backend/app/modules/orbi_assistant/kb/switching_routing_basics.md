# Switching & Routing Troubleshooting Basics

## CRC / FCS Errors & Interface Discards
- **CRC / FCS errors** mean damaged electrical/optical frames arriving on the port. Common causes: bad Cat5e/Cat6 patch cord, dirty SFP fiber connector, marginal optical Rx, EMI near power cables, or duplex mismatch.
- **Input/Output discards** usually mean congestion/buffer drops (traffic burst above port speed or QoS policing), not a broken cable.
- Plain-English check: Swap the patch cord, inspect SFP Rx/Tx levels, and verify both ends negotiate identical speed and full-duplex.

## L2 Loops & MAC Flapping
- When the same MAC address keeps bouncing between two ports or ONUs, suspect an accidental patch-cord loop at a subscriber switch, misconfigured unmanaged hub, or missing STP/loop-protect.
- Enable **Loop Guard / BPDU Guard** on access ports and **Storm Control** for broadcast/multicast traffic.

## VLAN Tagging Basics
- **Access (Untagged) Port:** Carries one VLAN for end devices (PCs, simple routers, ONUs).
- **Trunk (Tagged) Port:** Carries multiple VLANs between switches, routers, and OLTs. Both ends must match the allowed VLAN list and native/PVID VLAN.

## BGP / OSPF Peer Flaps & MTU Issues
- Check interface flaps, packet loss on the uplink, mismatched timers/MTU, or high CPU (>85%) delaying keepalive packets.
- **MTU mismatch / blackhole:** Ping works with small packets (`64B`), but web pages hang or large downloads fail. Test with `ping -M do -s 1472 <IP>` (Linux) or `ping <IP> -f -l 1472` (Windows).
