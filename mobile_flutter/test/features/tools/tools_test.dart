import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/errors/app_failure.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/auth/auth_controller.dart';
import 'package:orbinms_mobile/features/auth/auth_models.dart';
import 'package:orbinms_mobile/features/tools/discovery_page.dart';
import 'package:orbinms_mobile/features/tools/ipam_page.dart';
import 'package:orbinms_mobile/features/tools/notifications_page.dart';
import 'package:orbinms_mobile/features/tools/orbi_assistant_page.dart';
import 'package:orbinms_mobile/features/tools/services_page.dart';
import 'package:orbinms_mobile/features/tools/tools_hub_page.dart';
import 'package:orbinms_mobile/features/tools/tools_repository.dart';
import 'package:orbinms_mobile/features/tools/workbench_page.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _MockToolsRepository extends Mock implements ToolsRepository {}

class _StubAuthController extends AuthController {
  _StubAuthController(this._state);
  final AuthState _state;

  @override
  AuthState build() => _state;
}

Widget _wrap(Widget child, {required ToolsRepository repo, AuthState? auth}) {
  return ProviderScope(
    overrides: [
      toolsRepositoryProvider.overrideWithValue(repo),
      if (auth != null) authProvider.overrideWith(() => _StubAuthController(auth)),
    ],
    child: MaterialApp(
      theme: AppTheme.dark(),
      home: child,
    ),
  );
}

void main() {
  late _MockToolsRepository repo;

  const adminAuth = AuthState(
    status: AuthStatus.authenticated,
    user: OrbiUser(id: 1, name: 'Suyash', email: 'ops@orbinms.local', role: 'admin'),
  );

  setUpAll(() {
    registerFallbackValue(CancelToken());
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    repo = _MockToolsRepository();
  });

  testWidgets('ToolsHubPage filters entries by search query', (tester) async {
    await tester.pumpWidget(_wrap(const ToolsHubPage(), repo: repo, auth: adminAuth));
    await tester.pumpAndSettle();

    expect(find.text('Orbi AI Assistant'), findsOneWidget);
    expect(find.text('IPAM & Subnets'), findsOneWidget);

    await tester.enterText(find.byType(TextField), 'ipam');
    await tester.pumpAndSettle();

    expect(find.text('IPAM & Subnets'), findsOneWidget);
    expect(find.text('Orbi AI Assistant'), findsNothing);
  });

  testWidgets('IpamPage renders pools with 3-segment bar', (tester) async {
    when(() => repo.fetchIpPools()).thenAnswer(
      (_) async => const [
        IpamPool(id: 1, name: 'MGMT-VLAN10', cidr: '10.10.0.0/24', used: 120, reserved: 10, free: 124, vlanId: 10),
      ],
    );

    await tester.pumpWidget(_wrap(const IpamPage(), repo: repo));
    await tester.pumpAndSettle();

    expect(find.text('MGMT-VLAN10'), findsOneWidget);
    expect(find.text('10.10.0.0/24'), findsOneWidget);
    expect(find.text('Used 120  |  Reserved 10  |  Free 124'), findsOneWidget);
  });

  testWidgets('IpamPage renders honest error state with Retry', (tester) async {
    when(() => repo.fetchIpPools()).thenThrow(const OfflineFailure(message: 'Offline'));
    await tester.pumpWidget(_wrap(const IpamPage(), repo: repo));
    await tester.pumpAndSettle();
    expect(find.text('Offline'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
  });

  testWidgets('ServicesPage shows Expired TLS pill and filters by probe type', (tester) async {
    when(() => repo.fetchServices()).thenAnswer(
      (_) async => const [
        ServiceProbeItem(
          id: 1,
          name: 'Portal HTTPS',
          target: 'https://orbi.local',
          probeType: 'HTTP',
          status: 'UP',
          httpCode: 200,
          latencyMs: 42,
          tlsDaysRemaining: -3,
        ),
        ServiceProbeItem(
          id: 2,
          name: 'Core DNS',
          target: '10.0.0.53',
          probeType: 'DNS',
          status: 'UP',
          latencyMs: 8,
        ),
      ],
    );

    await tester.pumpWidget(_wrap(const ServicesPage(), repo: repo));
    await tester.pumpAndSettle();

    expect(find.text('Portal HTTPS'), findsOneWidget);
    expect(find.text('Expired'), findsOneWidget);
    expect(find.text('Core DNS'), findsOneWidget);

    await tester.tap(find.text('DNS').first);
    await tester.pumpAndSettle();
    expect(find.text('Core DNS'), findsOneWidget);
    expect(find.text('Portal HTTPS'), findsNothing);
  });

  testWidgets('DiscoveryPage renders devices and topology neighbor ports', (tester) async {
    when(() => repo.fetchDiscoveredDevices()).thenAnswer(
      (_) async => const [
        {'id': 7, 'hostname': 'edge-sw-07', 'ip_address': '10.20.0.7', 'vendor': 'MikroTik', 'status': 'new'},
      ],
    );
    when(() => repo.fetchDiscoveryJobs()).thenAnswer((_) async => const []);
    when(() => repo.fetchTopologyLinks()).thenAnswer(
      (_) async => const [
        {
          'source_name': 'core-rtr-01',
          'target_name': 'edge-sw-07',
          'local_port': 'sfp-sfpplus1',
          'remote_port': 'ether1',
          'protocol': 'lldp',
        },
      ],
    );

    await tester.pumpWidget(_wrap(const DiscoveryPage(), repo: repo, auth: adminAuth));
    await tester.pumpAndSettle();

    expect(find.text('edge-sw-07'), findsOneWidget);
    expect(find.text('Adopt to Monitoring'), findsOneWidget);

    await tester.tap(find.text('Topology (1)'));
    await tester.pumpAndSettle();
    expect(find.text('sfp-sfpplus1 <-> ether1'), findsOneWidget);
  });

  testWidgets('NotificationsPage displays FAILED delivery log reason', (tester) async {
    when(() => repo.fetchNotificationRules()).thenAnswer(
      (_) async => const [
        {'id': 1, 'name': 'NOC Telegram', 'channel': 'telegram', 'severity': 'critical', 'is_enabled': true},
      ],
    );
    when(() => repo.fetchNotificationLogs()).thenAnswer(
      (_) async => const [
        {
          'id': 10,
          'status': 'FAILED',
          'recipient': '@noc_team',
          'created_at': '2026-12-20T12:00:00Z',
          'error_message': 'HTTP 403 bot blocked',
        },
      ],
    );

    await tester.pumpWidget(_wrap(const NotificationsPage(), repo: repo));
    await tester.pumpAndSettle();

    expect(find.text('NOC Telegram'), findsOneWidget);
    await tester.tap(find.text('Logs (1)'));
    await tester.pumpAndSettle();
    expect(find.text('FAILED'), findsOneWidget);
    expect(find.text('HTTP 403 bot blocked'), findsOneWidget);
  });

  testWidgets('WorkbenchPage shows honest daemon-disabled banner on Traps', (tester) async {
    when(() => repo.fetchTraps()).thenAnswer((_) async => (enabled: false, items: const <Map<String, Object?>>[]));

    await tester.pumpWidget(_wrap(const WorkbenchPage(), repo: repo, auth: adminAuth));
    await tester.pumpAndSettle();

    expect(find.textContaining('SNMP Trap listener daemon is disabled'), findsOneWidget);
  });

  testWidgets('OrbiAssistantPage sends prompt and renders fenced CLI block with safety pill', (tester) async {
    when(() => repo.askOrbi(any(), cancelToken: any(named: 'cancelToken'))).thenAnswer(
      (_) async => (
        answer: 'Check OLT interface state:\n```cli\nshow interface gpon-olt 0/1/1\n```',
        interactionId: 'int-42',
        suggestions: const <String>['Check optical power'],
      ),
    );

    await tester.pumpWidget(_wrap(const OrbiAssistantPage(), repo: repo));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), 'Check OLT port');
    await tester.tap(find.byTooltip('Send prompt'));
    await tester.pumpAndSettle();

    expect(find.text('Check OLT port'), findsOneWidget);
    expect(find.text('show interface gpon-olt 0/1/1'), findsOneWidget);
    expect(find.text('Verify before running on live gear'), findsOneWidget);
    expect(find.text('Check optical power'), findsOneWidget);
  });
}
