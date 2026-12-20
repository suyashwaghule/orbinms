import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import 'network_models.dart';

class FleetPageResult {
  const FleetPageResult({
    required this.items,
    required this.facets,
    required this.total,
    required this.page,
    required this.hasMore,
  });

  final List<FleetDevice> items;
  final FleetFacets facets;
  final int total;
  final int page;
  final bool hasMore;
}

class NetworkRepository {
  const NetworkRepository(this._apiClient);

  final ApiClient _apiClient;

  Future<FleetPageResult> fetchDevices({
    required FleetFilter filter,
    int page = 1,
    int perPage = 40,
    CancelToken? cancelToken,
  }) async {
    final cat = filter.segment.apiCategory;
    final data = await _apiClient.getJson(
      '/api/mobile/devices',
      query: <String, Object?>{
        'page': page,
        'per_page': perPage,
        if (filter.status.isNotEmpty) 'status': filter.status,
        if (cat != null && cat.isNotEmpty) 'category': cat,
        if (filter.vendor.isNotEmpty) 'vendor': filter.vendor,
        if (filter.site.isNotEmpty) 'site': filter.site,
        if (filter.hasAlerts) 'has_alerts': 'true',
        if (filter.sort.isNotEmpty) 'sort': filter.sort,
        if (filter.query.trim().isNotEmpty) 'q': filter.query.trim(),
      },
      cancelToken: cancelToken,
    );

    final rawList = data['devices'];
    final items = <FleetDevice>[];
    if (rawList is List<Object?>) {
      for (final raw in rawList) {
        if (raw is Map<Object?, Object?>) {
          final parsed = FleetDevice.fromJson(
            raw.map((k, v) => MapEntry(k.toString(), v)),
          );
          if (parsed != null) items.add(parsed);
        }
      }
    }

    // For Infra segment, exclude OLT/Switch/Router client-side when backend has no group slug.
    final filteredItems = filter.segment == FleetSegment.infra
        ? items.where((d) {
            final c = d.displayCategory.toLowerCase();
            return !c.contains('olt') && !c.contains('switch') && !c.contains('router');
          }).toList()
        : items;

    final facets = FleetFacets.fromJson(_asMap(data['facets']));
    final pagination = _asMap(data['pagination']);
    final total = pagination['total'] is int ? pagination['total']! as int : filteredItems.length;
    final hasMore = pagination['has_more'] == true;

    return FleetPageResult(
      items: filteredItems,
      facets: facets,
      total: total,
      page: page,
      hasMore: hasMore,
    );
  }

  Future<List<LeasedLineItem>> fetchCircuits() async {
    final data = await _apiClient.getJson('/api/network/leased-lines');
    final rawList = data['items'];
    final out = <LeasedLineItem>[];
    if (rawList is List<Object?>) {
      for (final raw in rawList) {
        if (raw is Map<Object?, Object?>) {
          final parsed = LeasedLineItem.fromJson(
            raw.map((k, v) => MapEntry(k.toString(), v)),
          );
          if (parsed != null) out.add(parsed);
        }
      }
    }
    return out;
  }

  Future<LeasedLineItem> fetchCircuitDetail(int lineId) async {
    final data = await _apiClient.getJson('/api/network/leased-lines/$lineId');
    final parsed = LeasedLineItem.fromJson(data);
    if (parsed == null) {
      throw StateError('Invalid circuit response for #$lineId');
    }
    return parsed;
  }

  Future<LeasedLineItem?> pollCircuit(int lineId) async {
    final data = await _apiClient.postJson('/api/network/leased-lines/$lineId/poll');
    final itemMap = _asMap(data['item']);
    return LeasedLineItem.fromJson(itemMap.isNotEmpty ? itemMap : data);
  }

  Future<({int online, int offline, int total})> pingAllCircuits() async {
    final data = await _apiClient.postJson('/api/network/leased-lines/ping-all');
    return (
      online: data['online'] is int ? data['online']! as int : 0,
      offline: data['offline'] is int ? data['offline']! as int : 0,
      total: data['total'] is int ? data['total']! as int : 0,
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

final networkRepositoryProvider = Provider<NetworkRepository>(
  (ref) => NetworkRepository(ref.watch(apiClientProvider)),
);
