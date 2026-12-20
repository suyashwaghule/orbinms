import '../../core/utils/formatters.dart';

enum DeviceCategoryKind {
  olt('OLT'),
  switchDevice('Switch'),
  mikrotik('MikroTik CCR'),
  router('Router'),
  firewall('Firewall'),
  wireless('Wireless'),
  ups('UPS / Power'),
  server('Server'),
  generic('Device');

  const DeviceCategoryKind(this.label);
  final String label;

  static DeviceCategoryKind fromRaw({
    required String category,
    required String deviceType,
    required String vendor,
  }) {
    final c = '$category $deviceType $vendor'.toLowerCase();
    if (c.contains('olt')) return DeviceCategoryKind.olt;
    if (c.contains('switch')) return DeviceCategoryKind.switchDevice;
    if (c.contains('mikrotik') || c.contains('ccr') || c.contains('routeros')) {
      return DeviceCategoryKind.mikrotik;
    }
    if (c.contains('router')) return DeviceCategoryKind.router;
    if (c.contains('firewall') || c.contains('forti') || c.contains('pfsense') || c.contains('sophos')) {
      return DeviceCategoryKind.firewall;
    }
    if (c.contains('wireless') || c.contains('ubnt') || c.contains('ptp') || c.contains('ap')) {
      return DeviceCategoryKind.wireless;
    }
    if (c.contains('ups') || c.contains('power') || c.contains('pdu') || c.contains('battery')) {
      return DeviceCategoryKind.ups;
    }
    if (c.contains('server') || c.contains('linux') || c.contains('vmware') || c.contains('esxi')) {
      return DeviceCategoryKind.server;
    }
    return DeviceCategoryKind.generic;
  }
}

class DeviceProfile {
  const DeviceProfile({
    required this.id,
    required this.name,
    required this.ipAddress,
    required this.categoryKind,
    required this.vendor,
    required this.model,
    required this.serialNumber,
    required this.site,
    required this.status,
    this.latencyMs,
    this.packetLoss = 0,
    this.cpuUsage,
    this.memoryUsage,
    this.temperature,
    this.uptimeSeconds = 0,
    this.totalPorts = 0,
    this.activeAlarmsCount = 0,
    this.cpuSpecs = '',
    this.ramSpecs = '',
    this.diskSpecs = '',
    this.writePrivilegeEnabled = false,
    this.maintenanceMode = false,
  });

  final int id;
  final String name;
  final String ipAddress;
  final DeviceCategoryKind categoryKind;
  final String vendor;
  final String model;
  final String serialNumber;
  final String site;
  final String status;
  final double? latencyMs;
  final double packetLoss;
  final double? cpuUsage;
  final double? memoryUsage;
  final double? temperature;
  final int uptimeSeconds;
  final int totalPorts;
  final int activeAlarmsCount;
  final String cpuSpecs;
  final String ramSpecs;
  final String diskSpecs;
  final bool writePrivilegeEnabled;
  final bool maintenanceMode;

  bool get isOnline => status == 'ONLINE' || status == 'UP';
  String get honestLatency => Formatters.latencyMs(
        (latencyMs != null && latencyMs! > 0) ? latencyMs : null,
        isOnline: isOnline,
      );

  static DeviceProfile fromJson(Map<String, Object?> map) {
    final cat = (map['device_category'] ?? '').toString();
    final dtype = (map['device_type'] ?? '').toString();
    final vendor = (map['vendor'] ?? '').toString();
    return DeviceProfile(
      id: _toInt(map['id']),
      name: (map['name'] ?? 'Device').toString(),
      ipAddress: (map['ip_address'] ?? '').toString(),
      categoryKind: DeviceCategoryKind.fromRaw(
        category: cat,
        deviceType: dtype,
        vendor: vendor,
      ),
      vendor: vendor,
      model: (map['model'] ?? '').toString(),
      serialNumber: (map['serial_number'] ?? '').toString(),
      site: (map['site'] ?? '').toString(),
      status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
      latencyMs: _toPosDouble(map['latency_ms']),
      packetLoss: _toDouble(map['packet_loss']) ?? 0,
      cpuUsage: _toPosDouble(map['cpu_usage']),
      memoryUsage: _toPosDouble(map['memory_usage']),
      temperature: _toDouble(map['temperature']),
      uptimeSeconds: _toInt(map['uptime_seconds']),
      totalPorts: _toInt(map['total_ports']),
      activeAlarmsCount: _toInt(map['active_alarms_count']),
      cpuSpecs: (map['cpu_specs'] ?? '').toString(),
      ramSpecs: (map['ram_specs'] ?? '').toString(),
      diskSpecs: (map['disk_specs'] ?? '').toString(),
      writePrivilegeEnabled: map['write_privilege_enabled'] == true,
      maintenanceMode: map['maintenance_mode'] == true,
    );
  }
}

class DeviceInterface {
  const DeviceInterface({
    required this.id,
    required this.ifIndex,
    required this.name,
    required this.speedMbps,
    required this.adminStatus,
    required this.operStatus,
    required this.rxBytesSec,
    required this.txBytesSec,
    required this.rxErrors,
    required this.txErrors,
    this.ifType = '',
  });

  final int id;
  final int ifIndex;
  final String name;
  final int speedMbps;
  final String adminStatus;
  final String operStatus;
  final double rxBytesSec;
  final double txBytesSec;
  final int rxErrors;
  final int txErrors;
  final String ifType;

  bool get isOperUp => operStatus == 'UP' || operStatus == '1';
  bool get isAdminDown => adminStatus == 'DOWN' || adminStatus == '2';
  int get totalErrors => rxErrors + txErrors;
  double get rxMbps => (rxBytesSec * 8) / 1e6;
  double get txMbps => (txBytesSec * 8) / 1e6;
  double get totalMbps => rxMbps + txMbps;

  static DeviceInterface fromJson(Map<String, Object?> map) => DeviceInterface(
        id: _toInt(map['id']),
        ifIndex: _toInt(map['if_index']),
        name: (map['name'] ?? 'if${map['if_index'] ?? ''}').toString(),
        speedMbps: _toInt(map['speed_mbps']),
        adminStatus: (map['admin_status'] ?? '').toString().toUpperCase(),
        operStatus: (map['oper_status'] ?? '').toString().toUpperCase(),
        rxBytesSec: _toDouble(map['rx_bytes_sec']) ?? 0,
        txBytesSec: _toDouble(map['tx_bytes_sec']) ?? 0,
        rxErrors: _toInt(map['rx_errors']),
        txErrors: _toInt(map['tx_errors']),
        ifType: (map['if_type'] ?? '').toString(),
      );
}

class DeviceAlarmItem {
  const DeviceAlarmItem({
    required this.id,
    required this.severity,
    required this.source,
    required this.message,
    required this.isAcknowledged,
    this.createdAt,
  });

  final int id;
  final String severity;
  final String source;
  final String message;
  final bool isAcknowledged;
  final DateTime? createdAt;

  static DeviceAlarmItem fromJson(Map<String, Object?> map) => DeviceAlarmItem(
        id: _toInt(map['id']),
        severity: (map['severity'] ?? 'info').toString().toLowerCase(),
        source: (map['source'] ?? '').toString(),
        message: (map['message'] ?? '').toString(),
        isAcknowledged: map['is_acknowledged'] == true,
        createdAt: DateTime.tryParse((map['created_at'] ?? '').toString()),
      );
}

class DeviceDowntimeItem {
  const DeviceDowntimeItem({
    required this.id,
    required this.status,
    required this.cause,
    required this.durationSeconds,
    this.startedAt,
    this.resolvedAt,
  });

  final int id;
  final String status;
  final String cause;
  final int durationSeconds;
  final DateTime? startedAt;
  final DateTime? resolvedAt;

  bool get isOpen {
    final s = status.toLowerCase();
    return s == 'ongoing' || s == 'open' || s == 'down' || resolvedAt == null;
  }

  static DeviceDowntimeItem fromJson(Map<String, Object?> map) => DeviceDowntimeItem(
        id: _toInt(map['id']),
        status: (map['status'] ?? '').toString(),
        cause: (map['cause'] ?? 'Unreachable').toString(),
        durationSeconds: _toInt(map['duration_seconds']),
        startedAt: DateTime.tryParse((map['started_at'] ?? '').toString()),
        resolvedAt: DateTime.tryParse((map['resolved_at'] ?? '').toString()),
      );
}

class RwAuditEntry {
  const RwAuditEntry({
    required this.id,
    required this.operation,
    required this.actor,
    required this.status,
    this.reason = '',
    this.oldValue = '',
    this.newValue = '',
    this.createdAt,
  });

  final int id;
  final String operation;
  final String actor;
  final String status;
  final String reason;
  final String oldValue;
  final String newValue;
  final DateTime? createdAt;

  static RwAuditEntry fromJson(Map<String, Object?> map) => RwAuditEntry(
        id: _toInt(map['id']),
        operation: (map['operation'] ?? 'SNMP_SET').toString(),
        actor: (map['user_name'] ?? map['actor'] ?? 'Operator').toString(),
        status: (map['status'] ?? 'OK').toString().toUpperCase(),
        reason: (map['reason'] ?? '').toString(),
        oldValue: (map['old_value'] ?? '').toString(),
        newValue: (map['new_value'] ?? '').toString(),
        createdAt: DateTime.tryParse((map['created_at'] ?? '').toString()),
      );
}

class DeviceDetailPayload {
  const DeviceDetailPayload({
    required this.device,
    required this.interfaces,
    required this.alarms,
    required this.downtime,
  });

  final DeviceProfile device;
  final List<DeviceInterface> interfaces;
  final List<DeviceAlarmItem> alarms;
  final List<DeviceDowntimeItem> downtime;
}

class ServerVolume {
  const ServerVolume({
    required this.mount,
    required this.usedBytes,
    required this.totalBytes,
  });

  final String mount;
  final double usedBytes;
  final double totalBytes;

  double get usedPct => totalBytes > 0 ? (usedBytes / totalBytes) * 100 : 0;
}

/// Computes exact byte-weighted storage utilization (never unweighted mean of mount %!).
double byteWeightedDiskPct(List<ServerVolume> volumes) {
  final total = volumes.fold<double>(0, (s, v) => s + v.totalBytes);
  if (total <= 0) return 0;
  final used = volumes.fold<double>(0, (s, v) => s + v.usedBytes);
  return (used / total) * 100;
}

int _toInt(Object? raw, {int fallback = 0}) {
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw?.toString() ?? '') ?? fallback;
}

double? _toDouble(Object? raw) {
  if (raw == null) return null;
  if (raw is num) return raw.isFinite ? raw.toDouble() : null;
  final p = double.tryParse(raw.toString());
  return (p != null && p.isFinite) ? p : null;
}

double? _toPosDouble(Object? raw) {
  final v = _toDouble(raw);
  return (v != null && v > 0) ? v : null;
}
