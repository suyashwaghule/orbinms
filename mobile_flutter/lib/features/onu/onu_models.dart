import '../../core/utils/formatters.dart';

class OnuDetailSummary {
  const OnuDetailSummary({
    required this.id,
    required this.oltId,
    required this.oltName,
    required this.customerName,
    required this.serialNumber,
    required this.status,
    this.ponPortId,
    this.ponName = '',
    this.ponAvgRxDbm,
    this.deltaVsPonDb,
    this.onuIndex,
    this.offlineReason = '',
    this.rxPowerDbm,
    this.txPowerDbm,
    this.oltRxPowerDbm,
    this.temperature,
    this.voltage,
    this.biasCurrent,
    this.distanceM,
    this.macAddress = '',
    this.vlanId,
    this.planName = '',
    this.serviceId = '',
    this.address = '',
    this.model = '',
    this.firmwareVersion = '',
    this.ontLanStatus = '',
    this.routerStatus = '',
    this.routerIp = '',
    this.rxRateMbps = 0,
    this.txRateMbps = 0,
    this.uptimeSeconds = 0,
    this.downtimeSeconds = 0,
    this.outagesCount = 0,
    this.availabilityPct,
  });

  final int id;
  final int oltId;
  final String oltName;
  final String customerName;
  final String serialNumber;
  final String status;
  final int? ponPortId;
  final String ponName;
  final double? ponAvgRxDbm;
  final double? deltaVsPonDb;
  final int? onuIndex;
  final String offlineReason;
  final double? rxPowerDbm;
  final double? txPowerDbm;
  final double? oltRxPowerDbm;
  final double? temperature;
  final double? voltage;
  final double? biasCurrent;
  final int? distanceM;
  final String macAddress;
  final int? vlanId;
  final String planName;
  final String serviceId;
  final String address;
  final String model;
  final String firmwareVersion;
  final String ontLanStatus;
  final String routerStatus;
  final String routerIp;
  final double rxRateMbps;
  final double txRateMbps;
  final int uptimeSeconds;
  final int downtimeSeconds;
  final int outagesCount;
  final double? availabilityPct;

  bool get isOnline => status == 'ONLINE' || status == 'UP';

  /// e.g. "-7.2 dB below PON avg" or "+1.4 dB above PON avg"
  String? get deltaVsPonLabel {
    final d = deltaVsPonDb;
    if (d == null || !d.isFinite) return null;
    if (d.abs() < 0.1) return 'At PON avg';
    final dir = d < 0 ? 'below' : 'above';
    return '${d.toStringAsFixed(1)} dB $dir PON avg';
  }

  String formatWhatsappTicket() {
    final rxLine = Formatters.dbm(rxPowerDbm);
    final oltRxLine = Formatters.dbm(oltRxPowerDbm);
    return '[OrbiNMS FTTH Ticket]\n'
        'Customer: $customerName\n'
        'OLT / PON: $oltName ${ponName.isNotEmpty ? '/ $ponName' : ''}\n'
        'Serial: $serialNumber\n'
        'Status: $status${offlineReason.isNotEmpty ? ' ($offlineReason)' : ''}\n'
        'ONU Rx: $rxLine | OLT Rx: $oltRxLine'
        '${deltaVsPonLabel != null ? ' ($deltaVsPonLabel)' : ''}\n'
        '${vlanId != null ? 'VLAN: $vlanId\n' : ''}'
        '${address.isNotEmpty ? 'Address: $address' : ''}';
  }

  static OnuDetailSummary fromJson(Map<String, Object?> map) => OnuDetailSummary(
        id: _toInt(map['id']),
        oltId: _toInt(map['olt_id']),
        oltName: (map['parent_olt_name'] ?? map['olt_name'] ?? 'OLT').toString(),
        customerName: (map['customer_name'] ?? map['name'] ?? 'ONU').toString(),
        serialNumber: (map['serial_number'] ?? '').toString(),
        status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
        ponPortId: _toNullInt(map['pon_port_id']),
        ponName: (map['pon_name'] ?? '').toString(),
        ponAvgRxDbm: _toDouble(map['pon_avg_rx_dbm']),
        deltaVsPonDb: _toDouble(map['delta_vs_pon_db']),
        onuIndex: _toNullInt(map['onu_index']),
        offlineReason: (map['offline_reason'] ?? '').toString(),
        rxPowerDbm: _toDouble(map['rx_power_dbm']),
        txPowerDbm: _toDouble(map['tx_power_dbm']),
        oltRxPowerDbm: _toDouble(map['olt_rx_power_dbm']),
        temperature: _toDouble(map['temperature']),
        voltage: _toDouble(map['voltage']),
        biasCurrent: _toDouble(map['bias_current']),
        distanceM: _toNullInt(map['distance_m']),
        macAddress: (map['mac_address'] ?? '').toString(),
        vlanId: _toNullInt(map['vlan_id']),
        planName: (map['plan_name'] ?? '').toString(),
        serviceId: (map['service_id'] ?? '').toString(),
        address: (map['address'] ?? '').toString(),
        model: (map['model'] ?? '').toString(),
        firmwareVersion: (map['firmware_version'] ?? '').toString(),
        ontLanStatus: (map['ont_lan_status'] ?? '').toString(),
        routerStatus: (map['router_status'] ?? '').toString(),
        routerIp: (map['router_ip'] ?? '').toString(),
        rxRateMbps: _toDouble(map['rx_rate_mbps']) ?? 0,
        txRateMbps: _toDouble(map['tx_rate_mbps']) ?? 0,
        uptimeSeconds: _toInt(map['uptime_seconds']),
        downtimeSeconds: _toInt(map['downtime_seconds']),
        outagesCount: _toInt(map['outages_count']),
        availabilityPct: _toDouble(map['availability_pct']),
      );
}

class OnuDowntimeItem {
  const OnuDowntimeItem({
    required this.cause,
    required this.status,
    required this.durationSeconds,
    this.startedAt,
    this.resolvedAt,
  });

  final String cause;
  final String status;
  final int durationSeconds;
  final DateTime? startedAt;
  final DateTime? resolvedAt;

  bool get isOngoing => status == 'ongoing' || status == 'open' || resolvedAt == null;

  static OnuDowntimeItem fromJson(Map<String, Object?> map) => OnuDowntimeItem(
        cause: (map['cause'] ?? 'Offline').toString(),
        status: (map['status'] ?? 'resolved').toString().toLowerCase(),
        durationSeconds: _toInt(map['duration_seconds']),
        startedAt: DateTime.tryParse((map['started_at'] ?? '').toString()),
        resolvedAt: DateTime.tryParse((map['resolved_at'] ?? '').toString()),
      );
}

int _toInt(Object? raw, {int fallback = 0}) {
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw?.toString() ?? '') ?? fallback;
}

int? _toNullInt(Object? raw) {
  if (raw == null) return null;
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw.toString());
}

double? _toDouble(Object? raw) {
  if (raw == null) return null;
  if (raw is num) return raw.isFinite ? raw.toDouble() : null;
  final p = double.tryParse(raw.toString());
  return (p != null && p.isFinite) ? p : null;
}
