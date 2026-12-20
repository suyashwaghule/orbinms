import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import 'device_detail_models.dart';

class DeviceDetailRepository {
  const DeviceDetailRepository(this._apiClient);
  final ApiClient _apiClient;

  Future<DeviceDetailPayload> fetchDetail(int deviceId) async {
    final data = await _apiClient.getJson('/api/mobile/devices/$deviceId');
    final device = DeviceProfile.fromJson(_asMap(data['device']));
    final ifRaw = data['interfaces'];
    final ifaces = <DeviceInterface>[
      if (ifRaw is List<Object?>)
        for (final r in ifRaw)
          if (r is Map<Object?, Object?>)
            DeviceInterface.fromJson(r.map((k, v) => MapEntry(k.toString(), v))),
    ];
    final alRaw = data['alarms'];
    final alarms = <DeviceAlarmItem>[
      if (alRaw is List<Object?>)
        for (final r in alRaw)
          if (r is Map<Object?, Object?>)
            DeviceAlarmItem.fromJson(r.map((k, v) => MapEntry(k.toString(), v))),
    ];
    final dtRaw = data['downtime'];
    final downtime = <DeviceDowntimeItem>[
      if (dtRaw is List<Object?>)
        for (final r in dtRaw)
          if (r is Map<Object?, Object?>)
            DeviceDowntimeItem.fromJson(r.map((k, v) => MapEntry(k.toString(), v))),
    ];
    return DeviceDetailPayload(
      device: device,
      interfaces: ifaces,
      alarms: alarms,
      downtime: downtime,
    );
  }

  Future<List<RwAuditEntry>> fetchAuditLogs(int deviceId) async {
    final data = await _apiClient.getJson(
      '/api/network/write-audit-logs',
      query: <String, Object?>{'device_id': deviceId, 'per_page': 50},
    );
    final raw = data['items'] ?? data['logs'];
    if (raw is! List<Object?>) return const <RwAuditEntry>[];
    return <RwAuditEntry>[
      for (final r in raw)
        if (r is Map<Object?, Object?>)
          RwAuditEntry.fromJson(r.map((k, v) => MapEntry(k.toString(), v))),
    ];
  }

  Future<void> setPortAdmin({
    required DeviceCategoryKind category,
    required int deviceId,
    required int ifIndex,
    required bool adminUp,
    String? reason,
  }) async {
    final segment = category == DeviceCategoryKind.server
        ? '/api/network/servers/$deviceId/interfaces/$ifIndex/admin'
        : '/api/network/switches/$deviceId/ports/$ifIndex/admin';
    await _apiClient.postJson(
      segment,
      body: <String, Object?>{
        'admin_status': adminUp ? 'up' : 'down',
        if (reason != null && reason.trim().isNotEmpty) 'reason': reason.trim(),
      },
    );
  }

  Future<void> ackAlarm(int alarmId) async {
    await _apiClient.postJson('/api/mobile/alerts/$alarmId/ack');
  }

  Map<String, Object?> _asMap(Object? raw) {
    if (raw is Map<String, Object?>) return raw;
    if (raw is Map<Object?, Object?>) {
      return raw.map((k, v) => MapEntry(k.toString(), v));
    }
    return <String, Object?>{};
  }
}

final deviceDetailRepositoryProvider = Provider<DeviceDetailRepository>(
  (ref) => DeviceDetailRepository(ref.watch(apiClientProvider)),
);
