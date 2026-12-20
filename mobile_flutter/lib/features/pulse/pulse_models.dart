import '../../core/charts/severity_stacked_bar_chart.dart';
import '../../core/utils/formatters.dart';

class PulseFleetKpi {
  const PulseFleetKpi({
    this.totalDevices = 0,
    this.onlineDevices = 0,
    this.offlineDevices = 0,
    this.degradedDevices = 0,
    this.activeAlerts = 0,
    this.criticalAlerts = 0,
    this.warningAlerts = 0,
  });

  final int totalDevices;
  final int onlineDevices;
  final int offlineDevices;
  final int degradedDevices;
  final int activeAlerts;
  final int criticalAlerts;
  final int warningAlerts;

  bool get isEmpty => totalDevices == 0;
  bool get isHealthy => totalDevices > 0 && offlineDevices == 0 && criticalAlerts == 0;

  Map<String, Object?> toJson() => <String, Object?>{
        'total_devices': totalDevices,
        'online_devices': onlineDevices,
        'offline_devices': offlineDevices,
        'degraded_devices': degradedDevices,
        'active_alerts': activeAlerts,
        'critical_alerts': criticalAlerts,
        'warning_alerts': warningAlerts,
      };

  static PulseFleetKpi fromJson(Map<String, Object?> map) => PulseFleetKpi(
        totalDevices: _toInt(map['total_devices']),
        onlineDevices: _toInt(map['online_devices']),
        offlineDevices: _toInt(map['offline_devices']),
        degradedDevices: _toInt(map['degraded_devices']),
        activeAlerts: _toInt(map['active_alerts']),
        criticalAlerts: _toInt(map['critical_alerts']),
        warningAlerts: _toInt(map['warning_alerts']),
      );
}

class PulseOpticalFleet {
  const PulseOpticalFleet({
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

  double pct(int count) => total <= 0 ? 0 : (count / total) * 100;

  Map<String, Object?> toJson() => <String, Object?>{
        'optimal': optimal,
        'marginal': marginal,
        'critical': critical,
        'noddm': noddm,
        'total': total,
      };

  static PulseOpticalFleet fromJson(Map<String, Object?> map) {
    final opt = _toInt(map['optimal']);
    final mar = _toInt(map['marginal']);
    final crit = _toInt(map['critical']);
    final na = _toInt(map['noddm']);
    final tot = _toInt(map['total']);
    return PulseOpticalFleet(
      optimal: opt,
      marginal: mar,
      critical: crit,
      noddm: na,
      total: tot > 0 ? tot : (opt + mar + crit + na),
    );
  }
}

class PulseAttentionNode {
  const PulseAttentionNode({
    required this.id,
    required this.name,
    required this.ipAddress,
    required this.category,
    required this.status,
    this.site = '',
    this.activeAlarmsCount = 0,
    this.lastOfflineAt,
  });

  final int id;
  final String name;
  final String ipAddress;
  final String category;
  final String status;
  final String site;
  final int activeAlarmsCount;
  final DateTime? lastOfflineAt;

  String formatDurationDown({DateTime? now}) {
    if (lastOfflineAt == null) return status;
    final diff = (now ?? DateTime.now()).difference(lastOfflineAt!);
    if (diff.inSeconds < 0) return 'Down just now';
    return 'Down ${Formatters.uptime(diff.inSeconds)}';
  }

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'name': name,
        'ip_address': ipAddress,
        'device_category': category,
        'status': status,
        'site': site,
        'active_alarms_count': activeAlarmsCount,
        'last_offline_at': lastOfflineAt?.toIso8601String(),
      };

  static PulseAttentionNode? fromJson(Map<String, Object?> map) {
    final id = _toInt(map['id'], fallback: -1);
    if (id < 0) return null;
    return PulseAttentionNode(
      id: id,
      name: (map['name'] ?? 'Device $id').toString(),
      ipAddress: (map['ip_address'] ?? '').toString(),
      category: (map['device_category'] ?? map['device_type'] ?? 'Device').toString(),
      status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
      site: (map['site'] ?? '').toString(),
      activeAlarmsCount: _toInt(map['active_alarms_count']),
      lastOfflineAt: _parseDate(map['last_offline_at']),
    );
  }
}

class PulseAlertGroup {
  const PulseAlertGroup({
    required this.groupKey,
    required this.oltId,
    required this.oltName,
    required this.source,
    required this.alarmType,
    required this.severity,
    required this.count,
    required this.unackedCount,
    required this.alarmIds,
    required this.message,
    this.startedAt,
    this.isMassOutage = false,
  });

  final String groupKey;
  final int? oltId;
  final String oltName;
  final String source;
  final String alarmType;
  final String severity;
  final int count;
  final int unackedCount;
  final List<int> alarmIds;
  final String message;
  final DateTime? startedAt;
  final bool isMassOutage;

  String get displayTitle {
    final prefix = oltName.isNotEmpty ? '$oltName ' : '';
    if (isMassOutage) {
      return '$prefix$source - ${Formatters.pluralize(count, 'ONU')} $alarmType';
    }
    return message.isNotEmpty ? message : '$prefix$source $alarmType';
  }

  Map<String, Object?> toJson() => <String, Object?>{
        'group_key': groupKey,
        'olt_id': oltId,
        'olt_name': oltName,
        'source': source,
        'alarm_type': alarmType,
        'severity': severity,
        'count': count,
        'unacked_count': unackedCount,
        'alarm_ids': alarmIds,
        'message': message,
        'started_at': startedAt?.toIso8601String(),
        'is_mass_outage': isMassOutage,
      };

  static PulseAlertGroup fromJson(Map<String, Object?> map) {
    final rawIds = map['alarm_ids'];
    final ids = rawIds is List<Object?>
        ? rawIds.map((e) => _toInt(e, fallback: -1)).where((v) => v >= 0).toList()
        : const <int>[];
    return PulseAlertGroup(
      groupKey: (map['group_key'] ?? '').toString(),
      oltId: map['olt_id'] is int ? map['olt_id']! as int : int.tryParse(map['olt_id']?.toString() ?? ''),
      oltName: (map['olt_name'] ?? '').toString(),
      source: (map['source'] ?? 'Device').toString(),
      alarmType: (map['alarm_type'] ?? 'ALERT').toString().toUpperCase(),
      severity: (map['severity'] ?? 'info').toString().toLowerCase(),
      count: _toInt(map['count'], fallback: ids.length),
      unackedCount: _toInt(map['unacked_count'], fallback: ids.length),
      alarmIds: ids,
      message: (map['message'] ?? '').toString(),
      startedAt: _parseDate(map['started_at']),
      isMassOutage: map['is_mass_outage'] == true,
    );
  }
}

class PulseSnapshot {
  const PulseSnapshot({
    required this.fleet,
    required this.opticalFleet,
    required this.alertBuckets24h,
    required this.totalAlerts24h,
    required this.attentionNodes,
    required this.alertGroups,
    required this.syncedAt,
  });

  final PulseFleetKpi fleet;
  final PulseOpticalFleet opticalFleet;
  final List<SeverityBucket> alertBuckets24h;
  final int totalAlerts24h;
  final List<PulseAttentionNode> attentionNodes;
  final List<PulseAlertGroup> alertGroups;
  final DateTime syncedAt;

  PulseAlertGroup? get primaryMassOutage {
    for (final g in alertGroups) {
      if (g.isMassOutage && g.unackedCount > 0) return g;
    }
    return null;
  }

  Map<String, Object?> toJson() => <String, Object?>{
        'fleet': fleet.toJson(),
        'optical_fleet': opticalFleet.toJson(),
        'alert_buckets_24h': alertBuckets24h
            .map(
              (b) => <String, Object?>{
                'label': b.label,
                'critical': b.critical,
                'warning': b.warning,
                'info': b.info,
              },
            )
            .toList(),
        'total_alerts_24h': totalAlerts24h,
        'attention_nodes': attentionNodes.map((n) => n.toJson()).toList(),
        'alert_groups': alertGroups.map((g) => g.toJson()).toList(),
        'synced_at': syncedAt.toIso8601String(),
      };

  static PulseSnapshot fromJson(Map<String, Object?> map) {
    final bucketsRaw = map['alert_buckets_24h'];
    final buckets = <SeverityBucket>[];
    if (bucketsRaw is List<Object?>) {
      for (final item in bucketsRaw) {
        if (item is Map<Object?, Object?>) {
          final m = item.map((k, v) => MapEntry(k.toString(), v));
          buckets.add(
            SeverityBucket(
              label: (m['label'] ?? '').toString(),
              critical: _toInt(m['critical']),
              warning: _toInt(m['warning']),
              info: _toInt(m['info']),
            ),
          );
        }
      }
    }

    final nodesRaw = map['attention_nodes'];
    final nodes = <PulseAttentionNode>[];
    if (nodesRaw is List<Object?>) {
      for (final item in nodesRaw) {
        if (item is Map<Object?, Object?>) {
          final parsed = PulseAttentionNode.fromJson(
            item.map((k, v) => MapEntry(k.toString(), v)),
          );
          if (parsed != null) nodes.add(parsed);
        }
      }
    }

    final groupsRaw = map['alert_groups'];
    final groups = <PulseAlertGroup>[];
    if (groupsRaw is List<Object?>) {
      for (final item in groupsRaw) {
        if (item is Map<Object?, Object?>) {
          groups.add(
            PulseAlertGroup.fromJson(
              item.map((k, v) => MapEntry(k.toString(), v)),
            ),
          );
        }
      }
    }

    return PulseSnapshot(
      fleet: PulseFleetKpi.fromJson(_asMap(map['fleet'])),
      opticalFleet: PulseOpticalFleet.fromJson(_asMap(map['optical_fleet'])),
      alertBuckets24h: buckets,
      totalAlerts24h: _toInt(map['total_alerts_24h']),
      attentionNodes: nodes,
      alertGroups: groups,
      syncedAt: _parseDate(map['synced_at']) ?? DateTime.now(),
    );
  }
}

class PinnedWatchItem {
  const PinnedWatchItem({
    required this.id,
    required this.entityType,
    required this.name,
    this.subtitle = '',
  });

  final int id;

  /// One of: olt, device, circuit
  final String entityType;
  final String name;
  final String subtitle;

  String get dedupeKey => '$entityType:$id';

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'entity_type': entityType,
        'name': name,
        'subtitle': subtitle,
      };

  static PinnedWatchItem? fromJson(Map<String, Object?> map) {
    final id = _toInt(map['id'], fallback: -1);
    if (id < 0) return null;
    final name = (map['name'] ?? '').toString().trim();
    if (name.isEmpty) return null;
    return PinnedWatchItem(
      id: id,
      entityType: (map['entity_type'] ?? 'device').toString(),
      name: name,
      subtitle: (map['subtitle'] ?? '').toString(),
    );
  }
}

int _toInt(Object? raw, {int fallback = 0}) {
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw?.toString() ?? '') ?? fallback;
}

DateTime? _parseDate(Object? raw) {
  if (raw == null) return null;
  final s = raw.toString().trim();
  if (s.isEmpty) return null;
  return DateTime.tryParse(s);
}

Map<String, Object?> _asMap(Object? raw) {
  if (raw is Map<String, Object?>) return raw;
  if (raw is Map<Object?, Object?>) {
    return raw.map((k, v) => MapEntry(k.toString(), v));
  }
  return <String, Object?>{};
}
