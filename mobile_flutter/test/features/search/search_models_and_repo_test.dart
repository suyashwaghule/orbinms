import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/network/api_client.dart';
import 'package:orbinms_mobile/core/router/app_router.dart';
import 'package:orbinms_mobile/features/search/recent_entities_store.dart';
import 'package:orbinms_mobile/features/search/search_models.dart';
import 'package:orbinms_mobile/features/search/search_repository.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _MockApiClient extends Mock implements ApiClient {}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test('SearchHit.resolveRoute prevents undefined IDs and routes each type safely', () {
    expect(
      const SearchHit(entityType: 'olt', id: '12', title: 'OLT-1', subtitle: '').resolveRoute(),
      '${AppRoutes.network}?entity=olt&id=12',
    );
    expect(
      const SearchHit(entityType: 'onu', id: '44', title: 'ONU', subtitle: '', oltId: 12)
          .resolveRoute(),
      '${AppRoutes.network}?entity=onu&id=44&olt=12',
    );
    expect(
      const SearchHit(entityType: 'alert', id: '9', title: 'LOS', subtitle: '').resolveRoute(),
      '${AppRoutes.alerts}?highlight=9',
    );
    // Must NEVER emit /olts/undefined
    expect(
      const SearchHit(entityType: 'olt', id: 'undefined', title: 'Bad', subtitle: '').resolveRoute(),
      AppRoutes.network,
    );
  });

  test('SearchRepository skips <2 char queries and parses devices, OLTs, ONUs, and alerts', () async {
    final api = _MockApiClient();
    final repo = SearchRepository(api);

    final tooShort = await repo.search('a');
    expect(tooShort.forScope(SearchScope.all), isEmpty);
    verifyNever(() => api.getJson(any(), query: any(named: 'query')));

    final cancelToken = CancelToken();
    when(
      () => api.getJson(
        '/api/mobile/search',
        query: <String, Object?>{'q': 'core'},
        cancelToken: cancelToken,
      ),
    ).thenAnswer(
      (_) async => <String, Object?>{
        'success': true,
        'devices': <Object?>[
          <String, Object?>{
            'id': 1,
            'name': 'Core OLT 1',
            'ip_address': '10.0.0.10',
            'device_category': 'OLT',
            'status': 'ONLINE',
            'site': 'HQ',
          },
        ],
        'onus': <Object?>[
          <String, Object?>{
            'id': 55,
            'olt_id': 1,
            'name': 'Customer A',
            'serial_number': 'HWTC1234ABCD',
            'status': 'ONLINE',
            'rx_power_dbm': -22.4,
          },
        ],
        'alerts': <Object?>[
          <String, Object?>{
            'id': 90,
            'olt_id': 1,
            'severity': 'critical',
            'source': 'PON 0/1',
            'message': 'LOS detected',
          },
        ],
      },
    );

    final res = await repo.search('core', cancelToken: cancelToken);
    expect(res.devices.single.entityType, 'olt');
    expect(res.onus.single.rxPowerDbm, -22.4);
    expect(res.alerts.single.severity, 'CRITICAL');
    expect(res.countForScope(SearchScope.all), 3);
  });

  test('RecentEntitiesStore deduplicates viewed entities and enforces cap', () async {
    final store = RecentEntitiesStore(maxItems: 2);
    await store.recordHit(
      const SearchHit(entityType: 'olt', id: '1', title: 'OLT-1', subtitle: '10.0.0.1'),
    );
    await store.recordHit(
      const SearchHit(entityType: 'onu', id: '2', title: 'ONU-2', subtitle: 'SN2'),
    );
    await store.recordHit(
      const SearchHit(entityType: 'olt', id: '1', title: 'OLT-1 Updated', subtitle: '10.0.0.1'),
    );
    final items = await store.load();
    expect(items.length, 2);
    expect(items.first.title, 'OLT-1 Updated');
  });

  test('QuickNavAction matches offline keywords', () {
    final mapMatches = QuickNavAction.match('map');
    expect(mapMatches.any((m) => m.route == AppRoutes.map), isTrue);
    final ipamMatches = QuickNavAction.match('ipam');
    expect(ipamMatches.any((m) => m.label.contains('IPAM')), isTrue);
  });
}
