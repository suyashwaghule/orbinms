# GPON & EPON Fiber Field Basics

## Optical Signal Ranges (ONU Receive Power)
- Healthy GPON Rx: `-12.0 dBm` to `-24.5 dBm` (sweet spot `-16` to `-22 dBm`).
- Warning Band: `-25.0 dBm` to `-27.9 dBm` — expect packet loss, random flaps, or rain/temperature drops.
- Critical Low / LOS: Below `-28.0 dBm` (Class B+) or `-30.0 dBm` (Class C+). Clean connectors and inspect splices immediately.
- Too Hot / Saturation Risk: Above `-7.0 dBm` — can damage or saturate the ONU receiver; add an inline optical attenuator (5 dB or 10 dB).

## Standard Splitter Insertion Loss
- `1:2` splitter: `3.5 dB`
- `1:4` splitter: `7.2 dB`
- `1:8` splitter: `10.5 dB`
- `1:16` splitter: `13.8 dB`
- `1:32` splitter: `17.2 dB`
- `1:64` splitter: `20.5 dB`
- Fiber cable loss: `~0.35 dB/km` at 1310nm, `~0.25 dB/km` at 1490nm/1550nm.
- Mechanical/patch connector pair: `~0.5 dB` each. Fusion splice: `~0.1 dB` each.

## LOS vs Dying Gasp vs Power Off vs Laser Aging
- **LOS (Loss of Signal):** Optical light disappeared completely. Single ONU = drop fiber break, tight bend, dirty SC/APC connector, or dead ONU optics. Multiple ONUs on one PON = feeder fiber cut, splitter fault, or OLT PON SFP failure.
- **Dying Gasp:** The ONU sent a final electrical warning frame right before losing AC power. Fiber is normally intact; ask the subscriber to check power adapter, UPS, or MCB.
- **Power Off:** Subscriber intentionally turned off or unplugged the ONT.
- **Laser Aging:** Rising laser bias current (above `45 mA` or steady upward trend) or rising transceiver temp (above `65 C`) before total failure. Replace the ONU or SFP proactively.

## Field Connector & Bending Checklist
- Green **SC/APC** (8-degree angled) and Blue **SC/UPC** (flat) MUST NEVER be mated together — causes severe reflection and `4-8 dB` loss.
- Minimum fiber bend radius is typically `30 mm` (standard SMF) or `10-15 mm` (G.657 bend-insensitive drop cable).
- Always clean ferrules with a one-click dry fiber cleaner before re-seating. Do not look directly into active fiber ends or SFP ports.
