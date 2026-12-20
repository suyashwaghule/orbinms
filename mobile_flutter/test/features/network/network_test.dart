import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/network/leased_line_detail_page.dart';
import 'package:orbinms_mobile/features/network/network_controller.dart';
import 'package:orbinms_mobile/features/network/network_models.dart';
import 'package:orbinms_mobile/features/network/network_page.dart';
import 'package:orbinms_mobile/features/network/network_repository.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _MockNetworkRepo extends Mock implements NetworkRepository {}

class _StubNetworkController extends NetworkController {
  _StubNetworkController(this._initial);
  final NetworkState _initial;

  @override
  NetworkState build() => _initial;

  @override
  Future<bool> refresh() async => true;

  @override
  Future<void> toggleDensity() async {
    state = state.copyWith(
      density: state.density == FleetDensity.standard
          ? FleetDensity.compact
          : FleetDensity.standard,
    );
  }
}

List<FleetDevice> _generateDevices(int count) {
  return List<FleetDevice>.generate(
    count,
    (i) => FleetDevice(
      id: i + 1,
      name: i % 5 == 0 ? 'OLT-Site-$i' : 'Switch-Edge-$i',
      ipAddress: '10.0.${i ~/ 254}.${(i % 254) + 1}',
      deviceType: i % 5 == 0 ? 'OLT' : 'Switch',
      category: i % 5 == 0 ? 'OLT' : 'Switch',
      vendor: i.isEven ? 'Syrotech' : 'MikroTik',
      model: 'M-$i',
      status: i % 10 == 0 ? 'OFFLINE' : 'ONLINE',
      latencyMs: i % 10 == 0 ? null : 12.4,
      cpuUsage: i % 10 == 0 ? null : 34.0,
      memoryUsage: i % 10 == 0 ? null : 52.0,
      activeAlarmsCount: i % 10 == 0 ? 2 : 0,
      onlineOnus: i % 5 == 0 ? 40 : 0,
      totalOnus: i % 5 == 0 ? 48 : 0,
      site: 'POP-${i % 4}',
    ),
  );
}

void main() {
  setUpAll(() {
    registerFallbackValue(const FleetFilter());
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test('FleetDevice shows honest "--" latency for offline/zero-latency nodes', () {
    final offline = FleetDevice.fromJson(<String, Object?>{
      'id': 1,
      'name': 'Dead-Node',
      'status': 'OFFLINE',
      'latency_ms': 0.0,
      'cpu_usage': 0.0,
    })!;
    expect(offline.honestLatency, '--');
    expect(offline.hasSnmpMetrics, isFalse);

    final onlineZero = FleetDevice.fromJson(<String, Object?>{
      'id': 2,
      'name': 'Unpolled-Node',
      'status': 'ONLINE',
      'latency_ms': 0.0,
    })!;
    expect(onlineZero.honestLatency, '--');
  });

  test('NetworkController deduplicates paginated infinite-scroll results', () async {
    final repo = _MockNetworkRepo();
    final page1 = _generateDevices(40);
    // Page 2 overlaps IDs 38..40 intentionally to verify deduplication.
    final page2 = <FleetDevice>[page1[37], page1[38], page1[39], ..._generateDevices(50).skip(40)];

    when(
      () => repo.fetchDevices(
        filter: any(named: 'filter'),
        page: 1,
        perPage: any(named: 'perPage'),
        cancelToken: any(named: 'cancelToken'),
      ),
    ).thenAnswer(
      (_) async => FleetPageResult(
        items: page1,
        facets: const FleetFacets(),
        total: 50,
        page: 1,
        hasMore: true,
      ),
    );
    when(
      () => repo.fetchDevices(
        filter: any(named: 'filter'),
        page: 2,
        perPage: any(named: 'perPage'),
      ),
    ).thenAnswer(
      (_) async => FleetPageResult(
        items: page2,
        facets: const FleetFacets(),
        total: 50,
        page: 2,
        hasMore: false,
      ),
    );

    final container = ProviderContainer(
      overrides: [networkRepositoryProvider.overrideWithValue(repo)],
    );
    addTearDown(container.dispose);

    container.read(networkProvider);
    await Future<void>.delayed(Duration.zero);
    await Future<void>.delayed(Duration.zero);
    expect(container.read(networkProvider).devices.length, 40);

    await container.read(networkProvider.notifier).loadMore();
    expect(container.read(networkProvider).devices.length, 50);
    expect(container.read(networkProvider).hasMore, isFalse);
  });

  testWidgets('NetworkPage scrolls 500 devices smoothly and toggles Compact NOC density', (tester) async {
    final items = _generateDevices(500);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          networkProvider.overrideWith(
            () => _StubNetworkController(
              NetworkState(
                loading: false,
                devices: items,
                totalDevices: 500,
                hasMore: false,
              ),
            ),
          ),
        ],
        child: MaterialApp(theme: AppTheme.dark(), home: const NetworkPage()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('OLT-Site-0'), findsOneWidget);
    // Toggle Compact NOC density
    await tester.tap(find.byTooltip('Compact NOC density'));
    await tester.pumpAndSettle();

    // Scroll deep into 500-device list
    await tester.drag(find.byType(ListView).last, const Offset(0, -1500));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });

  testWidgets('LeasedLineDetailPage renders SLA, circuit path, and Ping Circuit button', (tester) async {
    final repo = _MockNetworkRepo();
    when(() => repo.fetchCircuitDetail(9)).thenAnswer(
      (_) async => const LeasedLineItem(
        id: 9,
        name: 'Baner-HQ-1G',
        circuitId: 'CIR-9901',
        provider: 'Airtel',
        customerName: 'Orbi HQ',
        bandwidthMbps: 1000,
        endpointA: 'Baner POP',
        endpointB: 'Hinjawadi DC',
        ipAddress: '172.16.0.9',
        portName: 'sfp-sfpplus1',
        status: 'ONLINE',
        latencyMs: 6.4,
        packetLossPct: 0.0,
        slaPct: 99.94,
        supportPhone: '+9118001030',
      ),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [networkRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(
          theme: AppTheme.dark(),
          home: const LeasedLineDetailPage(lineId: 9),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Baner-HQ-1G'), findsWidgets);
    expect(find.text('SLA Compliance'), findsOneWidget);
    expect(find.text('99.94%'), findsWidgets);
    await tester.scrollUntilVisible(find.text('Ping Circuit'), 200);
    expect(find.text('Ping Circuit'), findsOneWidget);
    expect(find.text('Call Carrier'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
