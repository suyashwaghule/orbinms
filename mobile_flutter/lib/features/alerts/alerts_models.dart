import '../../core/utils/formatters.dart';

enum AlertFilter {
  unacked('Unacked'),
  critical('Crit'),
  warning('Warn'),
  info('Info'),
  all('All');

  const AlertFilter(this.label);
  final String label;

  String? get apiSeverity => switch (this) {
        AlertFilter.critical => 'critical',
        AlertFilter.warning => 'warning',
        AlertFilter.info => 'info',
        _ => null,
      };
}

class AlertSummary {
  const AlertSummary({
    this.critical = 0,
    this.warning = 0,
    this.info = 0,
    this.unacked = 0,
    this.total = 0,
  });

  final int critical;
  final int warning;
  final int info;
  final int unacked;
  final int total;

  int countFor(AlertFilter filter) => switch (filter) {
        AlertFilter.unacked => unacked,
        AlertFilter.critical => critical,
        AlertFilter.warning => warning,
        AlertFilter.info => info,
        AlertFilter.all => total,
      };

  static AlertSummary fromJson(Map<String, Object?> map) => AlertSummary(
        critical: _toInt(map['critical']),
        warning: _toInt(map['warning']),
        info: _toInt(map['info']),
        unacked: _toInt(map['unacked']),
        total: _toInt(map['total']),
      );
}

class AlertItem {
  const AlertItem({
    required this.id,
    required this.oltId,
    required this.oltName,
    required this.alarmType,
    required this.severity,
    required this.source,
    required this.message,
    required this.isAcknowledged,
    required this.isResolved,
    this.acknowledgedBy,
    this.acknowledgedAt,
    this.createdAt,
  });

  final int id;
  final int? oltId;
  final String oltName;
  final String alarmType;
  final String severity;
  final String source;
  final String message;
  final bool isAcknowledged;
  final bool isResolved;
  final String? acknowledgedBy;
  final DateTime? acknowledgedAt;
  final DateTime? createdAt;

  AlertItem copyWith({
    bool? isAcknowledged,
    String? acknowledgedBy,
    DateTime? acknowledgedAt,
  }) =>
      AlertItem(
        id: id,
        oltId: oltId,
        oltName: oltName,
        alarmType: alarmType,
        severity: severity,
        source: source,
        message: message,
        isAcknowledged: isAcknowledged ?? this.isAcknowledged,
        isResolved: isResolved,
        acknowledgedBy: acknowledgedBy ?? this.acknowledgedBy,
        acknowledgedAt: acknowledgedAt ?? this.acknowledgedAt,
        createdAt: createdAt,
      );

  String exactClock() {
    final dt = createdAt?.toLocal();
    if (dt == null) return Formatters.missing;
    final hh = dt.hour.toString().padLeft(2, '0');
    final mm = dt.minute.toString().padLeft(2, '0');
    final ss = dt.second.toString().padLeft(2, '0');
    return '$hh:$mm:$ss';
  }

  String dateSectionLabel({DateTime? now}) {
    final dt = createdAt?.toLocal();
    if (dt == null) return 'Unknown Date';
    final ref = (now ?? DateTime.now()).toLocal();
    final today = DateTime(ref.year, ref.month, ref.day);
    final day = DateTime(dt.year, dt.month, dt.day);
    final diffDays = today.difference(day).inDays;
    if (diffDays <= 0) return 'Today';
    if (diffDays == 1) return 'Yesterday';
    const months = <String>[
      'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
    ];
    return '${months[dt.month - 1]} ${dt.day}';
  }

  String formatEscalationText() {
    final node = oltName.isNotEmpty ? oltName : (oltId != null ? 'OLT #$oltId' : 'Network Node');
    final status = isAcknowledged ? 'ACKNOWLEDGED' : 'UNACKNOWLEDGED';
    return '[OrbiNMS ${severity.toUpperCase()}] $node - $source\n'
        'Type: $alarmType ($status)\n'
        'Time: ${exactClock()} (${dateSectionLabel()})\n'
        'Detail: $message';
  }

  static AlertItem? fromJson(Map<String, Object?> map) {
    final id = _toInt(map['id'], fallback: -1);
    if (id < 0) return null;
    return AlertItem(
      id: id,
      oltId: _toNullableInt(map['olt_id']),
      oltName: (map['olt_name'] ?? '').toString(),
      alarmType: (map['alarm_type'] ?? 'ALERT').toString().toUpperCase(),
      severity: (map['severity'] ?? 'info').toString().toLowerCase(),
      source: (map['source'] ?? 'Device').toString(),
      message: (map['message'] ?? '').toString(),
      isAcknowledged: map['is_acknowledged'] == true,
      isResolved: map['is_resolved'] == true,
      acknowledgedBy: map['acknowledged_by']?.toString(),
      acknowledgedAt: _parseDate(map['acknowledged_at']),
      createdAt: _parseDate(map['created_at']),
    );
  }
}

class IncidentGroup {
  const IncidentGroup({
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

  String get headline {
    final node = oltName.isNotEmpty ? '$oltName ' : '';
    if (isMassOutage || count >= 2) {
      return '$node$source - ${Formatters.pluralize(count, 'alarm')} $alarmType';
    }
    return message.isNotEmpty ? message : '$node$source $alarmType';
  }

  static IncidentGroup fromJson(Map<String, Object?> map) {
    final rawIds = map['alarm_ids'];
    final ids = rawIds is List<Object?>
        ? rawIds.map((e) => _toInt(e, fallback: -1)).where((v) => v >= 0).toList()
        : const <int>[];
    return IncidentGroup(
      groupKey: (map['group_key'] ?? '').toString(),
      oltId: _toNullableInt(map['olt_id']),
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

enum DowntimeScope {
  olts('OLTs'),
  onus('ONUs');

  const DowntimeScope(this.label);
  final String label;
}

enum DowntimeRange {
  today('Today', 1),
  days7('7D', 7),
  days30('30D', 30);

  const DowntimeRange(this.label, this.days);
  final String label;
  final int days;
}

class DowntimeEntry {
  const DowntimeEntry({
    required this.id,
    required this.scope,
    required this.oltId,
    this.onuId,
    required this.entityName,
    this.serialNumber,
    required this.startedAt,
    this.resolvedAt,
    required this.durationSeconds,
    required this.cause,
    this.failureCode,
    required this.status,
  });

  final int id;
  final DowntimeScope scope;
  final int? oltId;
  final int? onuId;
  final String entityName;
  final String? serialNumber;
  final DateTime? startedAt;
  final DateTime? resolvedAt;
  final int durationSeconds;
  final String cause;
  final String? failureCode;

  /// Normalized: 'ongoing' or 'resolved'
  final String status;

  bool get isOpen =>
      status == 'ongoing' || status == 'open' || status == 'down' || resolvedAt == null;

  int effectiveDurationSeconds({DateTime? now}) {
    if (durationSeconds > 0 && !isOpen) return durationSeconds;
    if (startedAt != null && isOpen) {
      final secs = (now ?? DateTime.now()).difference(startedAt!).inSeconds;
      return secs > 0 ? secs : 0;
    }
    return durationSeconds;
  }

  String toCsvRow() {
    String esc(String v) => '"${v.replaceAll('"', '""')}"';
    return <String>[
      esc(scope.label),
      esc(entityName),
      esc(isOpen ? 'OPEN' : 'RESOLVED'),
      esc(startedAt?.toIso8601String() ?? ''),
      esc(resolvedAt?.toIso8601String() ?? ''),
      effectiveDurationSeconds().toString(),
      esc(cause),
    ].join(',');
  }

  static DowntimeEntry? fromJson(Map<String, Object?> map, DowntimeScope scope) {
    final id = _toInt(map['id'], fallback: -1);
    if (id < 0) return null;
    final rawStatus = (map['status'] ?? '').toString().trim().toLowerCase();
    final resolvedAt = _parseDate(map['resolved_at'] ?? map['ended_at']);
    final isOpen = rawStatus == 'ongoing' ||
        rawStatus == 'open' ||
        rawStatus == 'down' ||
        resolvedAt == null;
    final name = (map['olt_name'] ??
            map['onu_name'] ??
            map['device_name'] ??
            map['serial_number'] ??
            '${scope == DowntimeScope.olts ? 'OLT' : 'ONU'} #${map['olt_id'] ?? map['onu_id'] ?? id}')
        .toString();

    return DowntimeEntry(
      id: id,
      scope: scope,
      oltId: _toNullableInt(map['olt_id']),
      onuId: _toNullableInt(map['onu_id']),
      entityName: name,
      serialNumber: map['serial_number']?.toString(),
      startedAt: _parseDate(map['started_at']),
      resolvedAt: resolvedAt,
      durationSeconds: _toInt(map['duration_seconds']),
      cause: (map['cause'] ?? 'Unreachable').toString(),
      failureCode: map['failure_code']?.toString(),
      status: isOpen ? 'ongoing' : 'resolved',
    );
  }
}

int _toInt(Object? raw, {int fallback = 0}) {
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw?.toString() ?? '') ?? fallback;
}

int? _toNullableInt(Object? raw) {
  if (raw == null) return null;
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw.toString());
}

DateTime? _parseDate(Object? raw) {
  if (raw == null) return null;
  final s = raw.toString().trim();
  if (s.isEmpty) return null;
  return DateTime.tryParse(s);
}
