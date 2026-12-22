import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/charts/severity_stacked_bar_chart.dart';
import 'package:orbinms_mobile/core/errors/app_failure.dart';
import 'package:orbinms_mobile/core/network/api_client.dart';
import 'package:orbinms_mobile/core/storage/cache_store.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/pulse/pulse_controller.dart';
import 'package:orbinms_mobile/features/pulse/pulse_models.dart';
import 'package:orbinms_mobile/features/pulse/pulse_page.dart';
import 'package:orbinms_mobile/features/pulse/pulse_repository.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _MockApiClient extends Mock implements ApiClient {}

class _MockPulseRepo extends Mock implements PulseRepository {}

class _StubPulseController extends PulseController {
  _StubPulseController(this._initial);
  final PulseState _initial;

  @override
  PulseState build() => _initial;

  @override
  Future<bool> refresh() async => true;
}

PulseSnapshot _massOutageSnapshot() {
  final now = DateTime.now();
  return PulseSnapshot(
    fleet: const PulseFleetKpi(
      totalDevices: 145,
      onlineDevices: 142,
      offlineDevices: 2,
      degradedDevices: 1,
      activeAlerts: 84,
      criticalAlerts: 84,
      warningAlerts: 0,
    ),
    opticalFleet: const PulseOpticalFleet(
      optimal: 900,
      marginal: 60,
      critical: 30,
      noddm: 10,
      total: 1000,
    ),
    alertBuckets24h: const <SeverityBucket>[
      SeverityBucket(label: '00:00', critical: 0, warning: 1, info: 0),
      SeverityBucket(label: '12:00', critical: 4, warning: 2, info: 1),
    ],
    totalAlerts24h: 8,
    attentionNodes: <PulseAttentionNode>[
      PulseAttentionNode(
        id: 10,
        name: 'OLT-02 Core',
        ipAddress: '10.0.1.2',
        category: 'OLT',
        status: 'OFFLINE',
        site: 'Zone A',
        activeAlarmsCount: 84,
        lastOfflineAt: now.subtract(const Duration(minutes: 14)),
      ),
    ],
    alertGroups: <PulseAlertGroup>[
      PulseAlertGroup(
        groupKey: '10|pon 0/4|LOS',
        oltId: 10,
        oltName: 'OLT-02',
        source: 'PON 0/4',
        alarmType: 'LOS',
        severity: 'critical',
        count: 84,
        unackedCount: 84,
        alarmIds: List<int>.generate(84, (i) => i + 1),
        message: 'Fiber cut detected',
        startedAt: now.subtract(const Duration(minutes: 14)),
        isMassOutage: true,
      ),
    ],
    syncedAt: now,
  );
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test('PulseRepository parses bootstrap + analytics + grouped alerts and caches snapshot', () async {
    final api = _MockApiClient();
    final cache = CacheStore();

    when(() => api.getJson('/api/mobile/bootstrap')).thenAnswer(
      (_) async => <String, Object?>{
        'success': true,
        'fleet': <String, Object?>{
          'total_devices': 10,
          'online_devices': 9,
          'offline_devices': 1,
          'degraded_devices': 0,
          'active_alerts': 3,
          'critical_alerts': 3,
          'warning_alerts': 0,
        },
        'synced_at': '2026-12-20T12:00:00Z',
      },
    );
    when(() => api.getJson('/api/mobile/analytics/home')).thenAnswer(
      (_) async => <String, Object?>{
        'success': true,
        'alert_spikes_24h': <String, Object?>{
          'labels': <String>['10:00', '11:00'],
          'counts': <int>[1, 2],
          'critical': <int>[1, 2],
          'warning': <int>[0, 0],
          'info': <int>[0, 0],
          'total': 3,
        },
        'optical_fleet': <String, Object?>{
          'optimal': 80,
          'marginal': 10,
          'critical': 5,
          'noddm': 5,
          'total': 100,
        },
        'top_offline': <Object?>[
          <String, Object?>{
            'id': 5,
            'name': 'Edge-SW',
            'ip_address': '10.0.0.5',
            'device_category': 'Switch',
            'status': 'OFFLINE',
            'site': 'POP-1',
            'active_alarms_count': 1,
            'last_offline_at': '2026-12-20T11:46:00Z',
          },
        ],
        'synced_at': '2026-12-20T12:00:00Z',
      },
    );
    when(
      () => api.getJson(
        '/api/mobile/alerts/grouped',
        query: any(named: 'query'),
      ),
    ).thenAnswer(
      (_) async => <String, Object?>{
        'success': true,
        'groups': <Object?>[
          <String, Object?>{
            'group_key': '5|pon 0/1|LOS',
            'olt_id': 5,
            'olt_name': 'OLT-1',
            'source': 'PON 0/1',
            'alarm_type': 'LOS',
            'severity': 'critical',
            'count': 3,
            'unacked_count': 3,
            'alarm_ids': <int>[1, 2, 3],
            'message': 'LOS',
            'is_mass_outage': true,
          },
        ],
      },
    );

    final repo = PulseRepository(
      apiClient: api,
      cacheStore: cache,
      serverUrl: 'https://orbi.example.com',
      userId: '1',
    );
    final snap = await repo.fetchLive();
    expect(snap.fleet.totalDevices, 10);
    expect(snap.alertBuckets24h.length, 2);
    expect(snap.primaryMassOutage?.count, 3);
    expect(snap.attentionNodes.single.name, 'Edge-SW');

    final cached = await repo.readCached();
    expect(cached, isNotNull);
    expect(cached!.snapshot.fleet.totalDevices, 10);
  });

  test('PulseController.ackGroup rolls back snapshot cleanly on server error', () async {
    final repo = _MockPulseRepo();
    final snap = _massOutageSnapshot();
    when(() => repo.readCached()).thenAnswer((_) async => (snapshot: snap, isStale: false));
    when(() => repo.fetchLive()).thenAnswer((_) async => snap);
    when(() => repo.ackGroup(any())).thenThrow(const ServerFailure(message: 'DB busy'));

    final container = ProviderContainer(
      overrides: [pulseRepositoryProvider.overrideWithValue(repo)],
    );
    addTearDown(container.dispose);

    container.read(pulseProvider);
    await Future<void>.delayed(Duration.zero);
    await Future<void>.delayed(Duration.zero);

    final group = snap.primaryMassOutage!;
    final res = await container.read(pulseProvider.notifier).ackGroup(group);
    expect(res.ok, isFalse);
    expect(container.read(pulseProvider).snapshot!.alertGroups.length, 1);
    expect(container.read(pulseProvider).snapshot!.fleet.criticalAlerts, 84);
  });

  testWidgets('PulsePage renders Mass Outage hero, 4-stat strip, and attention row cleanly at 360x740', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          pulseProvider.overrideWith(
            () => _StubPulseController(
              PulseState(snapshot: _massOutageSnapshot(), loading: false),
            ),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.dark(),
          home: const PulsePage(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('NETWORK OVERVIEW'), findsOneWidget);
    expect(find.text('Mass Outage Detected'), findsOneWidget);
    expect(find.text('Ack All (84)'), findsOneWidget);
    expect(find.text('Total Devices'), findsOneWidget);
    expect(find.text('Online'), findsOneWidget);
    expect(find.text('Offline'), findsOneWidget);
    expect(find.text('Critical Alerts'), findsOneWidget);
    expect(find.text('97.9%'), findsOneWidget);
    expect(find.text('Quick Access'), findsOneWidget);
    expect(find.text('IPAM'), findsOneWidget);
    expect(find.text('Topology'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Needs Attention'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Needs Attention'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('PulsePage shows calm healthy hero + Quiet 24h badge when zero alerts', (tester) async {
    final healthy = PulseSnapshot(
      fleet: const PulseFleetKpi(
        totalDevices: 145,
        onlineDevices: 145,
      ),
      opticalFleet: const PulseOpticalFleet(optimal: 100, total: 100),
      alertBuckets24h: const <SeverityBucket>[],
      totalAlerts24h: 0,
      attentionNodes: const <PulseAttentionNode>[],
      alertGroups: const <PulseAlertGroup>[],
      syncedAt: DateTime.now(),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          pulseProvider.overrideWith(
            () => _StubPulseController(PulseState(snapshot: healthy, loading: false)),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: const PulsePage(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('All 145 devices healthy'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Quiet 24h'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Quiet 24h'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('PulsePage shows empty-fleet onboarding when totalDevices is 0', (tester) async {
    final empty = PulseSnapshot(
      fleet: const PulseFleetKpi(),
      opticalFleet: const PulseOpticalFleet(),
      alertBuckets24h: const <SeverityBucket>[],
      totalAlerts24h: 0,
      attentionNodes: const <PulseAttentionNode>[],
      alertGroups: const <PulseAlertGroup>[],
      syncedAt: DateTime.now(),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          pulseProvider.overrideWith(
            () => _StubPulseController(PulseState(snapshot: empty, loading: false)),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.dark(),
          home: const PulsePage(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Ready to monitor your network'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
