import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import 'search_models.dart';

class SearchRepository {
  const SearchRepository(this._apiClient);

  final ApiClient _apiClient;

  Future<SearchResults> search(String query, {CancelToken? cancelToken}) async {
    final clean = query.trim();
    if (clean.length < 2) return const SearchResults();

    final data = await _apiClient.getJson(
      '/api/mobile/search',
      query: <String, Object?>{'q': clean},
      cancelToken: cancelToken,
    );

    final devices = _parseDevices(data['devices']);
    final onus = _parseOnus(data['onus']);
    final alerts = _parseAlerts(data['alerts']);

    return SearchResults(
      devices: devices,
      onus: onus,
      alerts: alerts,
    );
  }

  List<SearchHit> _parseDevices(Object? raw) {
    if (raw is! List<Object?>) return const <SearchHit>[];
    final out = <SearchHit>[];
    for (final item in raw) {
      if (item is! Map<Object?, Object?>) continue;
      final id = (item['id'] ?? '').toString().trim();
      if (id.isEmpty) continue;
      final cat = (item['device_category'] ?? '').toString().trim();
      final isOlt = cat.toLowerCase().contains('olt');
      final ip = (item['ip_address'] ?? '').toString().trim();
      final site = (item['site'] ?? '').toString().trim();
      final parts = <String>[
        if (ip.isNotEmpty) ip,
        if (cat.isNotEmpty) cat,
        if (site.isNotEmpty) site,
      ];
      out.add(
        SearchHit(
          entityType: isOlt ? 'olt' : 'device',
          id: id,
          title: (item['name'] ?? 'Device $id').toString(),
          subtitle: parts.join(' - '),
          status: item['status']?.toString().toUpperCase(),
        ),
      );
    }
    return out;
  }

  List<SearchHit> _parseOnus(Object? raw) {
    if (raw is! List<Object?>) return const <SearchHit>[];
    final out = <SearchHit>[];
    for (final item in raw) {
      if (item is! Map<Object?, Object?>) continue;
      final id = (item['id'] ?? '').toString().trim();
      if (id.isEmpty) continue;
      final serial = (item['serial_number'] ?? '').toString().trim();
      final rxRaw = item['rx_power_dbm'];
      final rx = rxRaw is num ? rxRaw.toDouble() : double.tryParse(rxRaw?.toString() ?? '');
      final oltRaw = item['olt_id'];
      final oltId = oltRaw is int ? oltRaw : int.tryParse(oltRaw?.toString() ?? '');
      final subtitle = <String>[
        if (serial.isNotEmpty) serial,
        if (rx != null) '${rx.toStringAsFixed(2)} dBm',
      ].join(' - ');
      out.add(
        SearchHit(
          entityType: 'onu',
          id: id,
          title: (item['name'] ?? 'ONU $id').toString(),
          subtitle: subtitle.isNotEmpty ? subtitle : 'Optical subscriber',
          status: item['status']?.toString().toUpperCase(),
          oltId: oltId,
          rxPowerDbm: rx,
        ),
      );
    }
    return out;
  }

  List<SearchHit> _parseAlerts(Object? raw) {
    if (raw is! List<Object?>) return const <SearchHit>[];
    final out = <SearchHit>[];
    for (final item in raw) {
      if (item is! Map<Object?, Object?>) continue;
      final id = (item['id'] ?? '').toString().trim();
      if (id.isEmpty) continue;
      final source = (item['source'] ?? '').toString().trim();
      final msg = (item['message'] ?? '').toString().trim();
      final oltRaw = item['olt_id'];
      final oltId = oltRaw is int ? oltRaw : int.tryParse(oltRaw?.toString() ?? '');
      out.add(
        SearchHit(
          entityType: 'alert',
          id: id,
          title: msg.isNotEmpty ? msg : (source.isNotEmpty ? source : 'Alert #$id'),
          subtitle: source.isNotEmpty ? source : 'Active alarm',
          severity: item['severity']?.toString().toUpperCase(),
          oltId: oltId,
        ),
      );
    }
    return out;
  }
}

final searchRepositoryProvider = Provider<SearchRepository>((ref) {
  return SearchRepository(ref.watch(apiClientProvider));
});
