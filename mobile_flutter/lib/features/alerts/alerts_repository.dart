import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import 'alerts_models.dart';

class BulkAckResult {
  const BulkAckResult({
    required this.ackedIds,
    required this.ackedCount,
    required this.failedCount,
  });

  final List<int> ackedIds;
  final int ackedCount;
  final int failedCount;
}

class AlertsPageResult {
  const AlertsPageResult({
    required this.items,
    required this.summary,
    required this.page,
    required this.hasMore,
  });

  final List<AlertItem> items;
  final AlertSummary summary;
  final int page;
  final bool hasMore;
}

class DowntimePageResult {
  const DowntimePageResult({
    required this.items,
    required this.total,
    required this.page,
    required this.hasMore,
  });

  final List<DowntimeEntry> items;
  final int total;
  final int page;
  final bool hasMore;
}

class AlertsRepository {
  const AlertsRepository(this._apiClient);

  final ApiClient _apiClient;

  Future<AlertsPageResult> fetchAlerts({
    int page = 1,
    int perPage = 30,
    String? severity,
    bool includeResolved = false,
  }) async {
    final data = await _apiClient.getJson(
      '/api/mobile/alerts',
      query: <String, Object?>{
        'page': page,
        'per_page': perPage,
        if (severity != null && severity.isNotEmpty) 'severity': severity,
        'include_resolved': includeResolved.toString(),
      },
    );

    final rawList = data['alerts'];
    final items = <AlertItem>[];
    if (rawList is List<Object?>) {
      for (final raw in rawList) {
        if (raw is Map<Object?, Object?>) {
          final parsed = AlertItem.fromJson(
            raw.map((k, v) => MapEntry(k.toString(), v)),
          );
          if (parsed != null) items.add(parsed);
        }
      }
    }

    final summary = AlertSummary.fromJson(_asMap(data['summary']));
    final pagination = _asMap(data['pagination']);
    final hasMore = pagination['has_more'] == true;

    return AlertsPageResult(
      items: items,
      summary: summary,
      page: page,
      hasMore: hasMore,
    );
  }

  Future<List<IncidentGroup>> fetchGrouped({
    String? severity,
    bool unackedOnly = false,
  }) async {
    final data = await _apiClient.getJson(
      '/api/mobile/alerts/grouped',
      query: <String, Object?>{
        if (severity != null && severity.isNotEmpty) 'severity': severity,
        'unacked_only': unackedOnly.toString(),
      },
    );

    final rawList = data['groups'];
    final groups = <IncidentGroup>[];
    if (rawList is List<Object?>) {
      for (final raw in rawList) {
        if (raw is Map<Object?, Object?>) {
          groups.add(
            IncidentGroup.fromJson(
              raw.map((k, v) => MapEntry(k.toString(), v)),
            ),
          );
        }
      }
    }
    return groups;
  }

  Future<void> ackSingle(int alarmId) async {
    await _apiClient.postJson('/api/mobile/alerts/$alarmId/ack');
  }

  Future<BulkAckResult> bulkAck(List<int> alarmIds) async {
    if (alarmIds.isEmpty) {
      return const BulkAckResult(ackedIds: <int>[], ackedCount: 0, failedCount: 0);
    }
    final data = await _apiClient.postJson(
      '/api/mobile/alerts/bulk-ack',
      body: <String, Object?>{'alarm_ids': alarmIds},
    );
    final rawIds = data['acked_ids'];
    final ackedIds = rawIds is List<Object?>
        ? rawIds.map((e) => e is num ? e.toInt() : -1).where((v) => v >= 0).toList()
        : alarmIds;
    final rawFailed = data['failed'];
    final failedCount = rawFailed is List<Object?> ? rawFailed.length : 0;
    final ackedCount = data['acked_count'] is int
        ? data['acked_count']! as int
        : ackedIds.length;

    return BulkAckResult(
      ackedIds: ackedIds,
      ackedCount: ackedCount,
      failedCount: failedCount,
    );
  }

  /// Dedicated Downtime Logs endpoint — ZERO silent fallback to Alerts.
  Future<DowntimePageResult> fetchDowntime({
    required DowntimeScope scope,
    String? status,
    String? search,
    int page = 1,
    int perPage = 50,
  }) async {
    final endpoint = scope == DowntimeScope.olts
        ? '/api/network/olts/downtime-history'
        : '/api/network/onus/downtime-history';

    final data = await _apiClient.getJson(
      endpoint,
      query: <String, Object?>{
        'page': page,
        'per_page': perPage,
        if (status != null && status.isNotEmpty) 'status': status,
        if (search != null && search.trim().isNotEmpty) 'search': search.trim(),
      },
    );

    final rawList = data['items'];
    final items = <DowntimeEntry>[];
    if (rawList is List<Object?>) {
      for (final raw in rawList) {
        if (raw is Map<Object?, Object?>) {
          final parsed = DowntimeEntry.fromJson(
            raw.map((k, v) => MapEntry(k.toString(), v)),
            scope,
          );
          if (parsed != null) items.add(parsed);
        }
      }
    }

    final total = data['total'] is int ? data['total']! as int : items.length;
    final pages = data['pages'] is int ? data['pages']! as int : 1;

    return DowntimePageResult(
      items: items,
      total: total,
      page: page,
      hasMore: page < pages,
    );
  }

  Map<String, Object?> _asMap(Object? raw) {
    if (raw is Map<String, Object?>) return raw;
    if (raw is Map<Object?, Object?>) {
      return raw.map((k, v) => MapEntry(k.toString(), v));
    }
    return <String, Object?>{};
  }
}

final alertsRepositoryProvider = Provider<AlertsRepository>(
  (ref) => AlertsRepository(ref.watch(apiClientProvider)),
);
