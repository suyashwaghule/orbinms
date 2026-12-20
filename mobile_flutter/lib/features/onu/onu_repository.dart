import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/charts/chart_math.dart';
import '../../core/network/api_client.dart';
import 'onu_models.dart';

class OnuOpticalHistorySeries {
  const OnuOpticalHistorySeries({
    this.rx = const <ChartPoint>[],
    this.oltRx = const <ChartPoint>[],
    this.tx = const <ChartPoint>[],
  });

  final List<ChartPoint> rx;
  final List<ChartPoint> oltRx;
  final List<ChartPoint> tx;
}

class OnuRepository {
  const OnuRepository(this._apiClient);

  final ApiClient _apiClient;

  Future<OnuDetailSummary> fetchSummary(int onuId, {CancelToken? cancelToken}) async {
    final data = await _apiClient.getJson(
      '/api/mobile/onus/$onuId/summary',
      cancelToken: cancelToken,
    );
    return OnuDetailSummary.fromJson(_asMap(data['onu']));
  }

  Future<OnuOpticalHistorySeries> fetchOpticalHistory(
    int onuId, {
    String range = '24h',
    CancelToken? cancelToken,
  }) async {
    final data = await _apiClient.getJson(
      '/api/network/onus/$onuId/optical-history',
      query: <String, Object?>{'range': range},
      cancelToken: cancelToken,
    );
    final raw = data['history'] ?? data['items'] ?? data['samples'] ?? data['points'];
    final rx = <ChartPoint>[];
    final oltRx = <ChartPoint>[];
    final tx = <ChartPoint>[];

    if (raw is List<Object?>) {
      for (final item in raw) {
        if (item is! Map<Object?, Object?>) continue;
        final m = item.map((k, v) => MapEntry(k.toString(), v));
        final ts = DateTime.tryParse((m['recorded_at'] ?? m['timestamp'] ?? '').toString()) ??
            DateTime.now();
        rx.add(ChartPoint(timestamp: ts, value: _toDouble(m['rx_power_dbm'] ?? m['rx_power'])));
        oltRx.add(ChartPoint(timestamp: ts, value: _toDouble(m['olt_rx_power_dbm'] ?? m['olt_rx'])));
        tx.add(ChartPoint(timestamp: ts, value: _toDouble(m['tx_power_dbm'] ?? m['tx_power'])));
      }
    }
    return OnuOpticalHistorySeries(rx: rx, oltRx: oltRx, tx: tx);
  }

  Future<List<ChartPoint>> fetchTrafficHistory(
    int onuId, {
    String range = '24h',
    CancelToken? cancelToken,
  }) async {
    final data = await _apiClient.getJson(
      '/api/network/onus/$onuId/traffic-history',
      query: <String, Object?>{'range': range},
      cancelToken: cancelToken,
    );
    final raw = data['history'] ?? data['items'] ?? data['samples'] ?? data['points'];
    final out = <ChartPoint>[];
    if (raw is List<Object?>) {
      for (final item in raw) {
        if (item is! Map<Object?, Object?>) continue;
        final m = item.map((k, v) => MapEntry(k.toString(), v));
        final ts = DateTime.tryParse((m['recorded_at'] ?? m['timestamp'] ?? '').toString()) ??
            DateTime.now();
        out.add(ChartPoint(timestamp: ts, value: _toDouble(m['rx_rate_mbps'] ?? m['rx_mbps'])));
      }
    }
    return out;
  }

  Future<List<OnuDowntimeItem>> fetchDowntime(int onuId) async {
    final data = await _apiClient.getJson(
      '/api/network/onus/$onuId/downtime-history',
      query: const <String, Object?>{'per_page': 20},
    );
    final raw = data['items'];
    final out = <OnuDowntimeItem>[];
    if (raw is List<Object?>) {
      for (final item in raw) {
        if (item is Map<Object?, Object?>) {
          out.add(OnuDowntimeItem.fromJson(item.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    return out;
  }

  /// Fetches ordered neighbor ONU IDs on the exact same PON port for Prev/Next stepper.
  Future<List<int>> fetchPonNeighborIds(int oltId, int ponPortId) async {
    final data = await _apiClient.getJson(
      '/api/network/olts/$oltId/onus',
      query: <String, Object?>{'pon_id': ponPortId, 'per_page': 200},
    );
    final raw = data['items'] ?? data['onus'];
    final ids = <int>[];
    if (raw is List<Object?>) {
      for (final item in raw) {
        if (item is Map<Object?, Object?>) {
          final id = item['id'];
          if (id is int) ids.add(id);
        }
      }
    }
    return ids;
  }

  double? _toDouble(Object? raw) {
    if (raw == null) return null;
    if (raw is num) return raw.isFinite ? raw.toDouble() : null;
    final p = double.tryParse(raw.toString());
    return (p != null && p.isFinite) ? p : null;
  }

  Map<String, Object?> _asMap(Object? raw) {
    if (raw is Map<String, Object?>) return raw;
    if (raw is Map<Object?, Object?>) {
      return raw.map((k, v) => MapEntry(k.toString(), v));
    }
    return <String, Object?>{};
  }
}

final onuRepositoryProvider = Provider<OnuRepository>(
  (ref) => OnuRepository(ref.watch(apiClientProvider)),
);
