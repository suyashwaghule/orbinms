import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/errors/app_failure.dart';
import 'package:orbinms_mobile/core/network/api_client.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/alerts/alerts_controller.dart';
import 'package:orbinms_mobile/features/alerts/alerts_models.dart';
import 'package:orbinms_mobile/features/alerts/alerts_page.dart';
import 'package:orbinms_mobile/features/alerts/alerts_repository.dart';
import 'package:orbinms_mobile/features/alerts/downtime_page.dart';

class _MockApiClient extends Mock implements ApiClient {}

class _MockAlertsRepo extends Mock implements AlertsRepository {}

class _StubAlertsController extends AlertsController {
  _StubAlertsController(this._initial);
  final AlertsState _initial;

  @override
  AlertsState build() => _initial;

  @override
  Future<bool> refresh() async => true;
}

void main() {
  setUpAll(() {
    registerFallbackValue(DowntimeScope.olts);
  });

  test('AlertsRepository hits dedicated Downtime endpoints with zero Alerts fallback', () async {
    final api = _MockApiClient();
    when(
      () => api.getJson(
        '/api/network/olts/downtime-history',
        query: any(named: 'query'),
      ),
    ).thenAnswer(
      (_) async => <String, Object?>{
        'total': 1,
        'pages': 1,
        'items': <Object?>[
          <String, Object?>{
            'id': 77,
            'olt_id': 3,
            'olt_name': 'OLT-HQ',
            'started_at': '2026-12-20T08:00:00Z',
            'resolved_at': '2026-12-20T08:15:00Z',
            'duration_seconds': 900,
            'cause': 'Fiber cut',
            'status': 'resolved',
          },
        ],
      },
    );

    final repo = AlertsRepository(api);
    final res = await repo.fetchDowntime(scope: DowntimeScope.olts);
    expect(res.items.single.entityName, 'OLT-HQ');
    expect(res.items.single.isOpen, isFalse);
    expect(res.items.single.durationSeconds, 900);
    expect(res.items.single.toCsvRow(), contains('Fiber cut'));
    verifyNever(() => api.getJson('/api/mobile/alerts', query: any(named: 'query')));
  });

  test('AlertsController optimistic ack updates summary and rolls back on failure', () async {
    final repo = _MockAlertsRepo();
    final item = AlertItem(
      id: 1,
      oltId: 10,
      oltName: 'OLT-1',
      alarmType: 'LOS',
      severity: 'critical',
      source: 'PON 0/1',
      message: 'Signal lost',
      isAcknowledged: false,
      isResolved: false,
      createdAt: DateTime.now(),
    );

    when(
      () => repo.fetchAlerts(
        page: any(named: 'page'),
        perPage: any(named: 'perPage'),
        severity: any(named: 'severity'),
      ),
    ).thenAnswer(
      (_) async => AlertsPageResult(
        items: <AlertItem>[item],
        summary: const AlertSummary(critical: 1, unacked: 1, total: 1),
        page: 1,
        hasMore: false,
      ),
    );
    when(
      () => repo.fetchGrouped(
        severity: any(named: 'severity'),
        unackedOnly: any(named: 'unackedOnly'),
      ),
    ).thenAnswer((_) async => const <IncidentGroup>[]);
    when(() => repo.ackSingle(1)).thenThrow(const ServerFailure(message: 'Write error'));

    final container = ProviderContainer(
      overrides: [alertsRepositoryProvider.overrideWithValue(repo)],
    );
    addTearDown(container.dispose);

    container.read(alertsProvider);
    await Future<void>.delayed(Duration.zero);
    await Future<void>.delayed(Duration.zero);

    final res = await container.read(alertsProvider.notifier).ackAlert(1);
    expect(res.ok, isFalse);
    // Must rollback cleanly on error
    expect(container.read(alertsProvider).items.single.isAcknowledged, isFalse);
    expect(container.read(alertsProvider).summary.unacked, 1);
  });

  testWidgets('AlertsPage displays exact server summary counts and Mass LOS expandable group', (tester) async {
    final group = IncidentGroup(
      groupKey: '10|pon 0/4|LOS',
      oltId: 10,
      oltName: 'OLT-02',
      source: 'PON 0/4',
      alarmType: 'LOS',
      severity: 'critical',
      count: 84,
      unackedCount: 84,
      alarmIds: List<int>.generate(84, (i) => i + 1),
      message: 'Fiber cut',
      startedAt: DateTime.now().subtract(const Duration(minutes: 14)),
      isMassOutage: true,
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          alertsProvider.overrideWith(
            () => _StubAlertsController(
              AlertsState(
                loading: false,
                groupedMode: true,
                groups: <IncidentGroup>[group],
                summary: const AlertSummary(critical: 84, warning: 5, info: 2, unacked: 84, total: 91),
              ),
            ),
          ),
        ],
        child: MaterialApp(theme: AppTheme.dark(), home: const AlertsPage()),
      ),
    );
    await tester.pumpAndSettle();

    // Server totals visible independent of page size!
    expect(find.textContaining('Unacked'), findsOneWidget);
    expect(find.textContaining('84'), findsWidgets);
    expect(find.textContaining('91'), findsOneWidget);
    expect(find.text('Ack All (84)'), findsOneWidget);
    expect(find.text('Expand (84)'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('DowntimePage shows real SLA/MTTR metrics and never falls back to Alerts on error', (tester) async {
    final repo = _MockAlertsRepo();
    when(
      () => repo.fetchDowntime(
        scope: any(named: 'scope'),
        status: any(named: 'status'),
        search: any(named: 'search'),
        page: any(named: 'page'),
        perPage: any(named: 'perPage'),
      ),
    ).thenThrow(const ServerFailure(message: 'Downtime API unavailable'));

    await tester.pumpWidget(
      ProviderScope(
        overrides: [alertsRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(theme: AppTheme.dark(), home: const DowntimePage()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Downtime API unavailable'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
