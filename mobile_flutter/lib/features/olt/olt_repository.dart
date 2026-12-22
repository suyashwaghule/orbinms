import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import 'olt_models.dart';

class OltOnusPageResult {
  const OltOnusPageResult({
    required this.items,
    required this.total,
    required this.page,
    required this.hasMore,
  });

  final List<OltOnuListItem> items;
  final int total;
  final int page;
  final bool hasMore;
}

class OltRepository {
  const OltRepository(this._apiClient);

  final ApiClient _apiClient;

  Future<OltOverviewData> fetchOverview(int oltId) async {
    final data = await _apiClient.getJson('/api/mobile/olts/$oltId/overview');
    final olt = OltProfile.fromJson(_asMap(data['olt']));
    final ponsRaw = data['pons'];
    final pons = <OltPonSummary>[];
    if (ponsRaw is List<Object?>) {
      for (final raw in ponsRaw) {
        if (raw is Map<Object?, Object?>) {
          pons.add(OltPonSummary.fromJson(raw.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    final alarmsRaw = data['alarms'];
    final alarms = <OltAlarmRow>[];
    if (alarmsRaw is List<Object?>) {
      for (final raw in alarmsRaw) {
        if (raw is Map<Object?, Object?>) {
          alarms.add(OltAlarmRow.fromJson(raw.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    final optical = OltOpticalSummary.fromJson(_asMap(data['optical_summary']));
    return OltOverviewData(
      olt: olt,
      pons: pons,
      alarms: alarms,
      opticalSummary: optical,
    );
  }

  /// Paginated ONU list with EXACT integer [ponId] filter (prevents PON 0/1 matching 0/10!).
  Future<OltOnusPageResult> fetchOnus(
    int oltId, {
    int? ponId,
    String? status,
    String? search,
    int page = 1,
    int perPage = 50,
    CancelToken? cancelToken,
  }) async {
    final data = await _apiClient.getJson(
      '/api/network/olts/$oltId/onus',
      query: <String, Object?>{
        'page': page,
        'per_page': perPage,
        'pon_id': ?ponId,
        if (status != null && status.isNotEmpty) 'status': status,
        if (search != null && search.trim().isNotEmpty) 'search': search.trim(),
      },
      cancelToken: cancelToken,
    );

    final rawList = data['items'] ?? data['onus'];
    final items = <OltOnuListItem>[];
    if (rawList is List<Object?>) {
      for (final raw in rawList) {
        if (raw is Map<Object?, Object?>) {
          final parsed = OltOnuListItem.fromJson(raw.map((k, v) => MapEntry(k.toString(), v)));
          if (parsed != null) items.add(parsed);
        }
      }
    }
    final total = data['total'] is int ? data['total']! as int : items.length;
    final pages = data['pages'] is int ? data['pages']! as int : 1;
    final hasMore = data['has_more'] == true || page < pages || (items.length >= perPage && (page * perPage) < total);

    return OltOnusPageResult(
      items: items,
      total: total,
      page: page,
      hasMore: hasMore,
    );
  }

  Future<List<OltMacEntry>> fetchMacTable(
    int oltId, {
    String? search,
    bool refresh = false,
  }) async {
    final data = await _apiClient.getJson(
      '/api/network/olts/$oltId/mac-table',
      query: <String, Object?>{
        'per_page': 500,
        if (refresh) 'refresh': 'true',
        if (search != null && search.trim().isNotEmpty) 'search': search.trim(),
      },
    );
    final raw = data['entries'] ?? data['items'] ?? data['macs'];
    final out = <OltMacEntry>[];
    if (raw is List<Object?>) {
      for (final item in raw) {
        if (item is Map<Object?, Object?>) {
          out.add(OltMacEntry.fromJson(item.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    return out;
  }

  Future<List<OltAutofindOnu>> fetchAutofind(int oltId) async {
    final data = await _apiClient.getJson('/api/network/olts/$oltId/autofind');
    final raw = data['autofind_onus'] ?? data['items'] ?? data['onus'] ?? data['autofind'];
    final out = <OltAutofindOnu>[];
    if (raw is List<Object?>) {
      for (final item in raw) {
        if (item is Map<Object?, Object?>) {
          out.add(OltAutofindOnu.fromJson(item.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    return out;
  }

  Future<void> triggerPoll(int oltId) async {
    await _apiClient.postJson('/api/network/olts/$oltId/poll');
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

final oltRepositoryProvider = Provider<OltRepository>(
  (ref) => OltRepository(ref.watch(apiClientProvider)),
);
