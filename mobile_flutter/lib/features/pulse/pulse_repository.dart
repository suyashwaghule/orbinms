import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/charts/severity_stacked_bar_chart.dart';
import '../../core/config/app_config.dart';
import '../../core/network/api_client.dart';
import '../../core/storage/cache_store.dart';
import '../auth/auth_controller.dart';
import 'pulse_models.dart';

class PulseRepository {
  const PulseRepository({
    required this.apiClient,
    required this.cacheStore,
    required this.serverUrl,
    required this.userId,
  });

  final ApiClient apiClient;
  final CacheStore cacheStore;
  final String serverUrl;
  final String? userId;

  String get _cacheKey => CacheStore.scopedKey(
        serverUrl: serverUrl,
        userId: userId,
        key: 'pulse_snapshot_v1',
      );

  Future<({PulseSnapshot snapshot, bool isStale})?> readCached() async {
    final entry = await cacheStore.get(_cacheKey, allowStale: true);
    if (entry == null) return null;
    try {
      final decoded = entry.decode();
      if (decoded is Map<Object?, Object?>) {
        final snap = PulseSnapshot.fromJson(
          decoded.map((k, v) => MapEntry(k.toString(), v)),
        );
        return (snapshot: snap, isStale: entry.isStale);
      }
    } catch (_) {}
    return null;
  }

  /// Fetches bootstrap + home analytics + unacked grouped alerts concurrently.
  Future<PulseSnapshot> fetchLive() async {
    final results = await Future.wait<Map<String, Object?>>(<Future<Map<String, Object?>>>[
      apiClient.getJson('/api/mobile/bootstrap'),
      apiClient.getJson('/api/mobile/analytics/home'),
      apiClient.getJson(
        '/api/mobile/alerts/grouped',
        query: const <String, Object?>{'unacked_only': 'true'},
      ),
    ]);

    final bootstrap = results[0];
    final analytics = results[1];
    final grouped = results[2];

    final fleet = PulseFleetKpi.fromJson(_asMap(bootstrap['fleet']));
    final optical = PulseOpticalFleet.fromJson(_asMap(analytics['optical_fleet']));
    final spikes = _asMap(analytics['alert_spikes_24h']);
    final buckets = _parseBuckets(spikes);
    final total24h = spikes['total'] is int
        ? spikes['total']! as int
        : buckets.fold<int>(0, (sum, b) => sum + b.total);

    // Prefer analytics.top_offline (has last_offline_at for real duration-down!).
    final topOfflineRaw = analytics['top_offline'];
    final nodes = <PulseAttentionNode>[];
    if (topOfflineRaw is List<Object?> && topOfflineRaw.isNotEmpty) {
      for (final item in topOfflineRaw) {
        if (item is Map<Object?, Object?>) {
          final parsed = PulseAttentionNode.fromJson(
            item.map((k, v) => MapEntry(k.toString(), v)),
          );
          if (parsed != null) nodes.add(parsed);
        }
      }
    } else {
      final attnRaw = bootstrap['attention_devices'];
      if (attnRaw is List<Object?>) {
        for (final item in attnRaw) {
          if (item is Map<Object?, Object?>) {
            final parsed = PulseAttentionNode.fromJson(
              item.map((k, v) => MapEntry(k.toString(), v)),
            );
            if (parsed != null) nodes.add(parsed);
          }
        }
      }
    }

    final groupsRaw = grouped['groups'];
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

    final syncedAt = DateTime.tryParse(
          (analytics['synced_at'] ?? bootstrap['synced_at'] ?? '').toString(),
        ) ??
        DateTime.now();

    final snapshot = PulseSnapshot(
      fleet: fleet,
      opticalFleet: optical,
      alertBuckets24h: buckets,
      totalAlerts24h: total24h,
      attentionNodes: nodes,
      alertGroups: groups,
      syncedAt: syncedAt,
    );

    await cacheStore.put(
      _cacheKey,
      snapshot.toJson(),
      ttl: AppConfig.ttlAlerts,
    );
    return snapshot;
  }

  Future<({int ackedCount, int failedCount})> ackGroup(List<int> alarmIds) async {
    if (alarmIds.isEmpty) return (ackedCount: 0, failedCount: 0);
    final res = await apiClient.postJson(
      '/api/mobile/alerts/bulk-ack',
      body: <String, Object?>{'alarm_ids': alarmIds},
    );
    final acked = res['acked_count'] is int ? res['acked_count']! as int : alarmIds.length;
    final failedRaw = res['failed'];
    final failed = failedRaw is List<Object?> ? failedRaw.length : 0;
    return (ackedCount: acked, failedCount: failed);
  }

  List<SeverityBucket> _parseBuckets(Map<String, Object?> spikes) {
    final labels = _toStringList(spikes['labels']);
    final crit = _toIntList(spikes['critical']);
    final warn = _toIntList(spikes['warning']);
    final info = _toIntList(spikes['info']);
    final counts = _toIntList(spikes['counts']);

    final len = labels.length;
    final out = <SeverityBucket>[];
    for (var i = 0; i < len; i++) {
      final hasSplit = crit.length == len || warn.length == len || info.length == len;
      final cVal = i < crit.length ? crit[i] : 0;
      final wVal = i < warn.length ? warn[i] : 0;
      final iVal = hasSplit
          ? (i < info.length ? info[i] : 0)
          : (i < counts.length ? counts[i] : 0);
      out.add(
        SeverityBucket(
          label: labels[i],
          critical: cVal,
          warning: wVal,
          info: iVal,
        ),
      );
    }
    return out;
  }

  List<String> _toStringList(Object? raw) =>
      raw is List<Object?> ? raw.map((e) => e.toString()).toList() : const <String>[];

  List<int> _toIntList(Object? raw) => raw is List<Object?>
      ? raw.map((e) => e is num ? e.toInt() : (int.tryParse(e?.toString() ?? '') ?? 0)).toList()
      : const <int>[];

  Map<String, Object?> _asMap(Object? raw) {
    if (raw is Map<String, Object?>) return raw;
    if (raw is Map<Object?, Object?>) {
      return raw.map((k, v) => MapEntry(k.toString(), v));
    }
    return <String, Object?>{};
  }
}

final pulseRepositoryProvider = Provider<PulseRepository>((ref) {
  final auth = ref.watch(authProvider);
  return PulseRepository(
    apiClient: ref.watch(apiClientProvider),
    cacheStore: ref.watch(cacheStoreProvider),
    serverUrl: auth.serverUrl,
    userId: auth.user?.id.toString(),
  );
});
