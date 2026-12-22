import '../../core/utils/formatters.dart';

class OltProfile {
  const OltProfile({
    required this.id,
    required this.name,
    required this.ipAddress,
    required this.status,
    this.vendor = '',
    this.model = '',
    this.serialNumber = '',
    this.deviceType = 'gpon',
    this.site = '',
    this.latencyMs,
    this.cpuUsage,
    this.memoryUsage,
    this.temperature,
    this.uptimeSeconds = 0,
    this.totalOnus = 0,
    this.onlineOnus = 0,
    this.offlineOnus = 0,
    this.losOnus = 0,
  });

  final int id;
  final String name;
  final String ipAddress;
  final String status;
  final String vendor;
  final String model;
  final String serialNumber;
  final String deviceType;
  final String site;
  final double? latencyMs;
  final double? cpuUsage;
  final double? memoryUsage;
  final double? temperature;
  final int uptimeSeconds;
  final int totalOnus;
  final int onlineOnus;
  final int offlineOnus;
  final int losOnus;

  bool get isOnline => status == 'ONLINE' || status == 'UP';

  static OltProfile fromJson(Map<String, Object?> map) => OltProfile(
        id: _toInt(map['id']),
        name: (map['name'] ?? 'OLT').toString(),
        ipAddress: (map['ip_address'] ?? '').toString(),
        status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
        vendor: (map['vendor'] ?? '').toString(),
        model: (map['model'] ?? '').toString(),
        serialNumber: (map['serial_number'] ?? '').toString(),
        deviceType: (map['device_type'] ?? 'gpon').toString(),
        site: (map['site'] ?? '').toString(),
        latencyMs: _toPosDouble(map['latency_ms']),
        cpuUsage: _toPosDouble(map['cpu_usage']),
        memoryUsage: _toPosDouble(map['memory_usage']),
        temperature: _toDouble(map['temperature']),
        uptimeSeconds: _toInt(map['uptime_seconds']),
        totalOnus: _toInt(map['total_onus']),
        onlineOnus: _toInt(map['online_onus']),
        offlineOnus: _toInt(map['offline_onus']),
        losOnus: _toInt(map['los_onus']),
      );
}

class OltPonSummary {
  const OltPonSummary({
    required this.id,
    required this.name,
    required this.operStatus,
    this.slotId,
    this.portId,
    this.registeredOnus = 0,
    this.onlineOnus = 0,
    this.offlineOnus = 0,
    this.losCount = 0,
    this.txPowerDbm,
    this.rxPowerDbm,
    this.avgRxPowerDbm,
    this.lowestRxPowerDbm,
    this.temperatureC,
    this.voltageV,
    this.biasCurrentMa,
    this.sfpVendor = '',
    this.sfpPartNumber = '',
    this.wavelength = '',
  });

  final int id;
  final String name;
  final String operStatus;
  final int? slotId;
  final int? portId;
  final int registeredOnus;
  final int onlineOnus;
  final int offlineOnus;
  final int losCount;
  final double? txPowerDbm;
  final double? rxPowerDbm;
  final double? avgRxPowerDbm;
  final double? lowestRxPowerDbm;
  final double? temperatureC;
  final double? voltageV;
  final double? biasCurrentMa;
  final String sfpVendor;
  final String sfpPartNumber;
  final String wavelength;

  bool get isUp => operStatus == 'UP' || operStatus == 'ONLINE';

  static OltPonSummary fromJson(Map<String, Object?> map) => OltPonSummary(
        id: _toInt(map['id']),
        name: (map['name'] ?? 'PON ${map['port_id'] ?? ''}').toString(),
        operStatus: (map['oper_status'] ?? 'UNKNOWN').toString().toUpperCase(),
        slotId: _toNullInt(map['slot_id']),
        portId: _toNullInt(map['port_id']),
        registeredOnus: _toInt(map['registered_onus']),
        onlineOnus: _toInt(map['online_onus']),
        offlineOnus: _toInt(map['offline_onus']),
        losCount: _toInt(map['los_count']),
        txPowerDbm: _toDouble(map['tx_power_dbm']),
        rxPowerDbm: _toDouble(map['rx_power_dbm']),
        avgRxPowerDbm: _toDouble(map['avg_rx_power_dbm']),
        lowestRxPowerDbm: _toDouble(map['lowest_rx_power_dbm']),
        temperatureC: _toDouble(map['temperature_c']),
        voltageV: _toDouble(map['voltage_v']),
        biasCurrentMa: _toDouble(map['bias_current_ma']),
        sfpVendor: (map['sfp_vendor'] ?? '').toString(),
        sfpPartNumber: (map['sfp_part_number'] ?? '').toString(),
        wavelength: (map['wavelength'] ?? '').toString(),
      );
}

class OltOpticalSummary {
  const OltOpticalSummary({
    this.optimal = 0,
    this.marginal = 0,
    this.critical = 0,
    this.noddm = 0,
    this.total = 0,
  });

  final int optimal;
  final int marginal;
  final int critical;
  final int noddm;
  final int total;

  static OltOpticalSummary fromJson(Map<String, Object?> map) => OltOpticalSummary(
        optimal: _toInt(map['optimal']),
        marginal: _toInt(map['marginal']),
        critical: _toInt(map['critical']),
        noddm: _toInt(map['noddm']),
        total: _toInt(map['total']),
      );
}

class OltAlarmRow {
  const OltAlarmRow({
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

  static OltAlarmRow fromJson(Map<String, Object?> map) => OltAlarmRow(
        id: _toInt(map['id']),
        severity: (map['severity'] ?? 'info').toString().toLowerCase(),
        source: (map['source'] ?? '').toString(),
        message: (map['message'] ?? '').toString(),
        isAcknowledged: map['is_acknowledged'] == true,
        createdAt: DateTime.tryParse((map['created_at'] ?? '').toString()),
      );
}

class OltOverviewData {
  const OltOverviewData({
    required this.olt,
    required this.pons,
    required this.alarms,
    required this.opticalSummary,
  });

  final OltProfile olt;
  final List<OltPonSummary> pons;
  final List<OltAlarmRow> alarms;
  final OltOpticalSummary opticalSummary;
}

class OltOnuListItem {
  const OltOnuListItem({
    required this.id,
    required this.oltId,
    required this.name,
    required this.serialNumber,
    required this.status,
    this.ponPortId,
    this.ponName = '',
    this.onuIndex,
    this.rxPowerDbm,
    this.vlanId,
    this.offlineReason = '',
    this.distanceM,
  });

  final int id;
  final int oltId;
  final String name;
  final String serialNumber;
  final String status;
  final int? ponPortId;
  final String ponName;
  final int? onuIndex;
  final double? rxPowerDbm;
  final int? vlanId;
  final String offlineReason;
  final int? distanceM;

  bool get isOnline => status == 'ONLINE' || status == 'UP';
  OpticalZone get opticalZone => OpticalMath.classify(rxPowerDbm);
  bool get isOverload => opticalZone == OpticalZone.criticalHigh;
  bool get isLowRx => opticalZone == OpticalZone.criticalLow;

  static OltOnuListItem? fromJson(Map<String, Object?> map) {
    final id = _toNullInt(map['id']);
    if (id == null) return null;
    final customer = (map['customer_name'] ?? '').toString().trim();
    final rawName = (map['name'] ?? '').toString().trim();
    final idx = _toNullInt(map['onu_index']);
    return OltOnuListItem(
      id: id,
      oltId: _toInt(map['olt_id']),
      name: customer.isNotEmpty
          ? customer
          : (rawName.isNotEmpty ? rawName : 'ONU ${idx ?? id}'),
      serialNumber: (map['serial_number'] ?? '').toString(),
      status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
      ponPortId: _toNullInt(map['pon_port_id']),
      ponName: (map['pon_name'] ?? '').toString(),
      onuIndex: idx,
      rxPowerDbm: _toDouble(map['rx_power_dbm']),
      vlanId: _toNullInt(map['vlan_id']),
      offlineReason: (map['offline_reason'] ?? map['last_down_reason'] ?? '').toString(),
      distanceM: _toNullInt(map['distance_m']),
    );
  }
}

class OltMacEntry {
  const OltMacEntry({
    required this.macAddress,
    this.vlanId,
    this.ponName = '',
    this.onuName = '',
    this.customerName = '',
    this.serialNumber = '',
    this.macType = 'Dynamic',
    this.status = 'ACTIVE',
    this.onuId,
    this.rxPowerDbm,
  });

  final String macAddress;
  final int? vlanId;
  final String ponName;
  final String onuName;
  final String customerName;
  final String serialNumber;
  final String macType;
  final String status;
  final int? onuId;
  final double? rxPowerDbm;

  String get displaySubscriber {
    if (customerName.trim().isNotEmpty) return customerName.trim();
    if (onuName.trim().isNotEmpty) return onuName.trim();
    if (serialNumber.trim().isNotEmpty) return serialNumber.trim();
    return 'Learned Device';
  }

  bool matchesNormalized(String query) {
    final q = query.trim();
    if (q.isEmpty) return true;
    final normQ = Formatters.normalizeMac(q);
    final lower = q.toLowerCase();
    return (normQ.isNotEmpty && Formatters.normalizeMac(macAddress).contains(normQ)) ||
        onuName.toLowerCase().contains(lower) ||
        customerName.toLowerCase().contains(lower) ||
        serialNumber.toLowerCase().contains(lower) ||
        ponName.toLowerCase().contains(lower) ||
        (vlanId != null && vlanId.toString().contains(lower));
  }

  static OltMacEntry fromJson(Map<String, Object?> map) => OltMacEntry(
        macAddress: (map['mac_address'] ?? '').toString(),
        vlanId: _toNullInt(map['vlan_id']),
        ponName: (map['pon_name'] ?? (map['pon_id'] != null ? 'PON ${map['pon_id']}' : '')).toString(),
        onuName: (map['onu_name'] ?? '').toString(),
        customerName: (map['customer_name'] ?? '').toString(),
        serialNumber: (map['serial_number'] ?? map['onu_serial'] ?? '').toString(),
        macType: (map['mac_type'] ?? 'Dynamic').toString(),
        status: (map['status'] ?? 'ACTIVE').toString().toUpperCase(),
        onuId: _toNullInt(map['onu_id']),
        rxPowerDbm: _toDouble(map['rx_power_dbm']),
      );
}

class OltAutofindOnu {
  const OltAutofindOnu({
    required this.serialNumber,
    this.ponName = '',
    this.rxPowerDbm,
    this.model = '',
  });

  final String serialNumber;
  final String ponName;
  final double? rxPowerDbm;
  final String model;

  static OltAutofindOnu fromJson(Map<String, Object?> map) => OltAutofindOnu(
        serialNumber: (map['serial_number'] ?? map['sn'] ?? '').toString(),
        ponName: (map['pon_name'] ?? map['port_name'] ?? '').toString(),
        rxPowerDbm: _toDouble(map['rx_power_dbm'] ?? map['rx_power']),
        model: (map['model'] ?? map['equipment_id'] ?? '').toString(),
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

double? _toPosDouble(Object? raw) {
  final v = _toDouble(raw);
  return (v != null && v > 0) ? v : null;
}
