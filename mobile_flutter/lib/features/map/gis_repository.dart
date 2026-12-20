import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/config/app_config.dart';
import '../../core/network/api_client.dart';
import '../../core/storage/cache_store.dart';
import '../auth/auth_controller.dart';
import 'gis_models.dart';

class GisRepository {
  const GisRepository({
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
        key: 'gis_map_data_v1',
      );

  Future<GisMapData?> readCached() async {
    final entry = await cacheStore.get(_cacheKey, allowStale: true);
    if (entry == null) return null;
    try {
      final decoded = entry.decode();
      if (decoded is Map<Object?, Object?>) {
        return GisMapData.fromJson(decoded.map((k, v) => MapEntry(k.toString(), v)));
      }
    } catch (_) {}
    return null;
  }

  Future<GisMapData> fetchAll() async {
    final results = await Future.wait<Map<String, Object?>>(<Future<Map<String, Object?>>>[
      apiClient.getJson('/api/network/gis/devices', query: const <String, Object?>{'mapped_only': 'true'}),
      apiClient.getJson('/api/network/gis/fiber-routes'),
      apiClient.getJson('/api/network/gis/fiber-junctions'),
    ]);

    final pinsRaw = results[0]['devices'];
    final routesRaw = results[1]['items'];
    final junRaw = results[2]['items'];

    final data = GisMapData(
      pins: <GisPin>[
        if (pinsRaw is List<Object?>)
          for (final item in pinsRaw)
            if (item is Map<Object?, Object?>)
              ?GisPin.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
      ],
      routes: <FiberRouteLine>[
        if (routesRaw is List<Object?>)
          for (final item in routesRaw)
            if (item is Map<Object?, Object?>)
              ?FiberRouteLine.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
      ],
      junctions: <FiberJunctionPin>[
        if (junRaw is List<Object?>)
          for (final item in junRaw)
            if (item is Map<Object?, Object?>)
              ?FiberJunctionPin.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
      ],
    );

    await cacheStore.put(_cacheKey, data.toJson(), ttl: AppConfig.ttlFleet);
    return data;
  }
}

final gisRepositoryProvider = Provider<GisRepository>((ref) {
  final auth = ref.watch(authProvider);
  return GisRepository(
    apiClient: ref.watch(apiClientProvider),
    cacheStore: ref.watch(cacheStoreProvider),
    serverUrl: auth.serverUrl,
    userId: auth.user?.id.toString(),
  );
});
