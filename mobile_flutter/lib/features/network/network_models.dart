import '../../core/utils/formatters.dart';

enum FleetSegment {
  all('All', null),
  olts('OLTs', 'olt'),
  switches('Switches', 'switch'),
  routers('Routers', 'router'),
  infra('Infra', ''),
  circuits('Circuits', null);

  const FleetSegment(this.label, this.apiCategory);
  final String label;
  final String? apiCategory;
}

enum FleetDensity { standard, compact }

class FleetFilter {
  const FleetFilter({
    this.segment = FleetSegment.all,
    this.status = '',
    this.vendor = '',
    this.site = '',
    this.hasAlerts = false,
    this.sort = 'status',
    this.query = '',
  });

  final FleetSegment segment;
  final String status; // '', ONLINE, OFFLINE, DEGRADED
  final String vendor;
  final String site;
  final bool hasAlerts;
  final String sort; // status, name, latency, cpu, alerts
  final String query;

  int get activeFacetCount {
    var count = 0;
    if (status.isNotEmpty) count++;
    if (vendor.isNotEmpty) count++;
    if (site.isNotEmpty) count++;
    if (hasAlerts) count++;
    if (sort != 'status') count++;
    return count;
  }

  FleetFilter copyWith({
    FleetSegment? segment,
    String? status,
    String? vendor,
    String? site,
    bool? hasAlerts,
    String? sort,
    String? query,
  }) {
    return FleetFilter(
      segment: segment ?? this.segment,
      status: status ?? this.status,
      vendor: vendor ?? this.vendor,
      site: site ?? this.site,
      hasAlerts: hasAlerts ?? this.hasAlerts,
      sort: sort ?? this.sort,
      query: query ?? this.query,
    );
  }

  FleetFilter clearFacets() => FleetFilter(
        segment: segment,
        query: query,
      );
}

class FleetFacets {
  const FleetFacets({
    this.vendors = const <String>[],
    this.sites = const <String>[],
  });

  final List<String> vendors;
  final List<String> sites;

  static FleetFacets fromJson(Map<String, Object?> map) {
    final vRaw = map['vendors'];
    final sRaw = map['sites'];
    return FleetFacets(
      vendors: vRaw is List<Object?> ? vRaw.map((e) => e.toString()).toList() : const <String>[],
      sites: sRaw is List<Object?> ? sRaw.map((e) => e.toString()).toList() : const <String>[],
    );
  }
}

class FleetDevice {
  const FleetDevice({
    required this.id,
    required this.name,
    required this.ipAddress,
    required this.deviceType,
    required this.category,
    required this.vendor,
    required this.model,
    required this.status,
    required this.latencyMs,
    required this.cpuUsage,
    required this.memoryUsage,
    required this.activeAlarmsCount,
    required this.onlineOnus,
    required this.totalOnus,
    required this.site,
  });

  final int id;
  final String name;
  final String ipAddress;
  final String deviceType;
  final String category;
  final String vendor;
  final String model;
  final String status;
  final double? latencyMs;
  final double? cpuUsage;
  final double? memoryUsage;
  final int activeAlarmsCount;
  final int onlineOnus;
  final int totalOnus;
  final String site;

  bool get isOnline => status == 'ONLINE' || status == 'UP';
  bool get isOlt =>
      category.toLowerCase().contains('olt') || deviceType.toLowerCase().contains('olt');
  int get offlineOnus => (totalOnus - onlineOnus).clamp(0, totalOnus);

  /// Honest latency readout: NEVER shows fake "0 ms" for offline/unpolled nodes!
  String get honestLatency => Formatters.latencyMs(
        (latencyMs != null && latencyMs! > 0) ? latencyMs : null,
        isOnline: isOnline,
      );

  bool get hasSnmpMetrics => isOnline && ((cpuUsage ?? 0) > 0 || (memoryUsage ?? 0) > 0);

  String get displayCategory => category.isNotEmpty
      ? category
      : (deviceType.isNotEmpty ? deviceType : 'Device');

  static FleetDevice? fromJson(Map<String, Object?> map) {
    final id = _toInt(map['id'], fallback: -1);
    if (id < 0) return null;
    final lat = _toDouble(map['latency_ms']);
    final cpu = _toDouble(map['cpu_usage']);
    final mem = _toDouble(map['memory_usage']);
    return FleetDevice(
      id: id,
      name: (map['name'] ?? 'Device $id').toString(),
      ipAddress: (map['ip_address'] ?? '').toString(),
      deviceType: (map['device_type'] ?? '').toString(),
      category: (map['device_category'] ?? '').toString(),
      vendor: (map['vendor'] ?? '').toString(),
      model: (map['model'] ?? '').toString(),
      status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
      latencyMs: (lat != null && lat > 0) ? lat : null,
      cpuUsage: (cpu != null && cpu > 0) ? cpu : null,
      memoryUsage: (mem != null && mem > 0) ? mem : null,
      activeAlarmsCount: _toInt(map['active_alarms_count']),
      onlineOnus: _toInt(map['online_onus']),
      totalOnus: _toInt(map['total_onus']),
      site: (map['site'] ?? '').toString(),
    );
  }
}

class LeasedLineItem {
  const LeasedLineItem({
    required this.id,
    required this.name,
    required this.circuitId,
    required this.provider,
    required this.customerName,
    required this.bandwidthMbps,
    required this.endpointA,
    required this.endpointB,
    required this.ipAddress,
    required this.portName,
    required this.status,
    this.latencyMs,
    this.packetLossPct,
    this.slaPct,
    this.rxMbps,
    this.txMbps,
    this.supportPhone,
    this.notes = '',
    this.lastPolledAt,
  });

  final int id;
  final String name;
  final String circuitId;
  final String provider;
  final String customerName;
  final int bandwidthMbps;
  final String endpointA;
  final String endpointB;
  final String ipAddress;
  final String portName;
  final String status;
  final double? latencyMs;
  final double? packetLossPct;
  final double? slaPct;
  final double? rxMbps;
  final double? txMbps;
  final String? supportPhone;
  final String notes;
  final DateTime? lastPolledAt;

  bool get isOnline => status == 'ONLINE' || status == 'UP';

  String get honestLatency => Formatters.latencyMs(
        (latencyMs != null && latencyMs! > 0) ? latencyMs : null,
        isOnline: isOnline,
      );

  static LeasedLineItem? fromJson(Map<String, Object?> map) {
    final id = _toInt(map['id'], fallback: -1);
    if (id < 0) return null;
    return LeasedLineItem(
      id: id,
      name: (map['name'] ?? map['circuit_id'] ?? 'Circuit $id').toString(),
      circuitId: (map['circuit_id'] ?? '').toString(),
      provider: (map['provider'] ?? 'Carrier').toString(),
      customerName: (map['customer_name'] ?? '').toString(),
      bandwidthMbps: _toInt(map['bandwidth_mbps']),
      endpointA: (map['endpoint_a'] ?? '').toString(),
      endpointB: (map['endpoint_b'] ?? '').toString(),
      ipAddress: (map['ip_address'] ?? '').toString(),
      portName: (map['port_name'] ?? '').toString(),
      status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
      latencyMs: _toDouble(map['latency_ms']),
      packetLossPct: _toDouble(map['packet_loss_pct'] ?? map['packet_loss']),
      slaPct: _toDouble(map['sla_pct'] ?? map['uptime_pct']),
      rxMbps: _toDouble(map['rx_mbps']),
      txMbps: _toDouble(map['tx_mbps']),
      supportPhone: map['support_phone']?.toString(),
      notes: (map['notes'] ?? '').toString(),
      lastPolledAt: DateTime.tryParse((map['last_polled_at'] ?? '').toString()),
    );
  }
}

int _toInt(Object? raw, {int fallback = 0}) {
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw?.toString() ?? '') ?? fallback;
}

double? _toDouble(Object? raw) {
  if (raw == null) return null;
  if (raw is num) return raw.isFinite ? raw.toDouble() : null;
  final parsed = double.tryParse(raw.toString());
  return (parsed != null && parsed.isFinite) ? parsed : null;
}
