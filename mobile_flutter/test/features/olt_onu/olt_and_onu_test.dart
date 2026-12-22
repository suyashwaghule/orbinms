import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/network/api_client.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/olt/olt_detail_page.dart';
import 'package:orbinms_mobile/features/olt/olt_models.dart';
import 'package:orbinms_mobile/features/olt/olt_repository.dart';
import 'package:orbinms_mobile/features/onu/onu_detail_page.dart';
import 'package:orbinms_mobile/features/onu/onu_models.dart';
import 'package:orbinms_mobile/features/onu/onu_repository.dart';
import 'package:orbinms_mobile/features/onu/splice_mode_page.dart';

class _MockApiClient extends Mock implements ApiClient {}

class _MockOltRepo extends Mock implements OltRepository {}

class _MockOnuRepo extends Mock implements OnuRepository {}

void main() {
  setUpAll(() {
    registerFallbackValue(CancelToken());
  });

  test('OltRepository sends exact integer pon_id filter (never substring match)', () async {
    final api = _MockApiClient();
    when(
      () => api.getJson(
        '/api/network/olts/7/onus',
        query: <String, Object?>{'page': 1, 'per_page': 50, 'pon_id': 1},
        cancelToken: any(named: 'cancelToken'),
      ),
    ).thenAnswer(
      (_) async => <String, Object?>{
        'total': 1,
        'pages': 1,
        'items': <Object?>[
          <String, Object?>{
            'id': 101,
            'olt_id': 7,
            'pon_port_id': 1,
            'customer_name': 'Alice',
            'serial_number': 'HWTC00000001',
            'status': 'ONLINE',
            'rx_power_dbm': -28.4,
          },
        ],
      },
    );

    final repo = OltRepository(api);
    final res = await repo.fetchOnus(7, ponId: 1);
    expect(res.items.single.isLowRx, isTrue);
    expect(res.items.single.ponPortId, 1);
  });

  test('OltRepository parses backend entries[] payload for MAC table', () async {
    final api = _MockApiClient();
    when(
      () => api.getJson(
        '/api/network/olts/7/mac-table',
        query: <String, Object?>{'per_page': 500},
      ),
    ).thenAnswer(
      (_) async => <String, Object?>{
        'olt_id': 7,
        'total_macs': 1,
        'entries': <Object?>[
          <String, Object?>{
            'mac_address': 'aa:bb:cc:11:22:33',
            'vlan_id': 200,
            'pon_name': 'GPON0/1',
            'onu_id': 44,
            'onu_name': 'GPON0/1:5',
            'customer_name': 'Alice Fiber',
            'serial_number': 'HWTC00000001',
          },
        ],
      },
    );

    final repo = OltRepository(api);
    final rows = await repo.fetchMacTable(7);
    expect(rows.length, 1);
    expect(rows.single.macAddress, 'aa:bb:cc:11:22:33');
    expect(rows.single.displaySubscriber, 'Alice Fiber');
    expect(rows.single.onuId, 44);
    expect(rows.single.ponName, 'GPON0/1');
    expect(rows.single.vlanId, 200);
  });

  test('OltMacEntry normalizes separators during search', () {
    const entry = OltMacEntry(macAddress: 'AA:BB:CC:11:22:33', ponName: 'PON 0/1');
    expect(entry.matchesNormalized('aabb.cc11-2233'), isTrue);
    expect(entry.matchesNormalized('deadbeef'), isFalse);
  });

  test('OnuDetailSummary formats delta vs PON avg and WhatsApp ticket cleanly', () {
    final onu = OnuDetailSummary.fromJson(<String, Object?>{
      'id': 44,
      'olt_id': 7,
      'parent_olt_name': 'OLT-HQ',
      'pon_name': 'PON 0/4',
      'customer_name': 'Bob Fiber',
      'serial_number': 'HWTC1234ABCD',
      'status': 'ONLINE',
      'rx_power_dbm': -27.4,
      'olt_rx_power_dbm': -25.1,
      'pon_avg_rx_dbm': -20.2,
      'delta_vs_pon_db': -7.2,
      'vlan_id': 200,
    });
    expect(onu.deltaVsPonLabel, '-7.2 dB below PON avg');
    final ticket = onu.formatWhatsappTicket();
    expect(ticket, contains('ONU Rx: -27.40 dBm'));
    expect(ticket, contains('OLT Rx: -25.10 dBm'));
    expect(ticket, contains('VLAN: 200'));
  });

  testWidgets('OltDetailPage displays 5 tabs and server-counted optical distribution', (tester) async {
    final repo = _MockOltRepo();
    when(() => repo.fetchOverview(7)).thenAnswer(
      (_) async => const OltOverviewData(
        olt: OltProfile(
          id: 7,
          name: 'OLT-HQ-01',
          ipAddress: '10.0.1.7',
          status: 'ONLINE',
          cpuUsage: 42,
          memoryUsage: 58,
          temperature: 47,
          totalOnus: 100,
          onlineOnus: 94,
          offlineOnus: 6,
          losOnus: 2,
        ),
        pons: <OltPonSummary>[
          OltPonSummary(
            id: 1,
            name: 'PON 0/1',
            operStatus: 'UP',
            registeredOnus: 50,
            onlineOnus: 48,
            losCount: 2,
            avgRxPowerDbm: -20.1,
            lowestRxPowerDbm: -27.5,
            txPowerDbm: 4.0,
          ),
        ],
        alarms: <OltAlarmRow>[],
        opticalSummary: OltOpticalSummary(optimal: 82, marginal: 10, critical: 4, noddm: 4, total: 100),
      ),
    );
    when(
      () => repo.fetchOnus(
        7,
        ponId: any(named: 'ponId'),
        status: any(named: 'status'),
        search: any(named: 'search'),
        page: any(named: 'page'),
        perPage: any(named: 'perPage'),
        cancelToken: any(named: 'cancelToken'),
      ),
    ).thenAnswer(
      (_) async => const OltOnusPageResult(
        items: <OltOnuListItem>[],
        total: 0,
        page: 1,
        hasMore: false,
      ),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [oltRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(theme: AppTheme.dark(), home: const OltDetailPage(oltId: 7)),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Summary'), findsOneWidget);
    expect(find.text('ONUs'), findsOneWidget);
    expect(find.text('PONs'), findsOneWidget);
    expect(find.text('Optics'), findsOneWidget);
    expect(find.text('Alarms'), findsOneWidget);
    expect(find.text('Optical Health'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('OnuDetailPage renders ONU Rx vs OLT Rx, PON delta, and Splice Mode', (tester) async {
    final repo = _MockOnuRepo();
    const sample = OnuDetailSummary(
      id: 44,
      oltId: 7,
      oltName: 'OLT-HQ',
      ponPortId: 1,
      ponName: 'PON 0/1',
      customerName: 'Bob Fiber',
      serialNumber: 'HWTC1234ABCD',
      status: 'ONLINE',
      rxPowerDbm: -24.8,
      oltRxPowerDbm: -23.1,
      txPowerDbm: 2.3,
      ponAvgRxDbm: -20.0,
      deltaVsPonDb: -4.8,
    );

    when(() => repo.fetchSummary(44, cancelToken: any(named: 'cancelToken')))
        .thenAnswer((_) async => sample);
    when(() => repo.fetchOpticalHistory(44, range: any(named: 'range'), cancelToken: any(named: 'cancelToken')))
        .thenAnswer((_) async => const OnuOpticalHistorySeries());
    when(() => repo.fetchTrafficHistory(44, range: any(named: 'range'), cancelToken: any(named: 'cancelToken')))
        .thenAnswer((_) async => const []);
    when(() => repo.fetchDowntime(44)).thenAnswer((_) async => const <OnuDowntimeItem>[]);
    when(() => repo.fetchPonNeighborIds(7, 1)).thenAnswer((_) async => const <int>[43, 44, 45]);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [onuRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(theme: AppTheme.dark(), home: const OnuDetailPage(onuId: 44)),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Bob Fiber'), findsOneWidget);
    expect(find.text('-4.8 dB below PON avg'), findsOneWidget);
    expect(find.text('Live Splice Mode (3s)'), findsOneWidget);

    // Open full-screen Live Splice Mode
    await tester.tap(find.text('Live Splice Mode (3s)'));
    await tester.pumpAndSettle();
    expect(find.byType(SpliceModePage), findsOneWidget);
    expect(find.text('-24.80'), findsOneWidget);
    expect(find.text('Exit Splice Mode'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
