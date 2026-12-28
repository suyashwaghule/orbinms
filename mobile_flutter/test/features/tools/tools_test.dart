import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/errors/app_failure.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/auth/auth_controller.dart';
import 'package:orbinms_mobile/features/auth/auth_models.dart';
import 'package:orbinms_mobile/features/tools/discovery_models.dart';
import 'package:orbinms_mobile/features/tools/discovery_page.dart';
import 'package:orbinms_mobile/features/tools/ipam_page.dart';
import 'package:orbinms_mobile/features/tools/notifications_page.dart';
import 'package:orbinms_mobile/features/tools/orbi_assistant_page.dart';
import 'package:orbinms_mobile/features/tools/orbi_models.dart';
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

  testWidgets('IpamPage renders pools and sub-pools tabs with 3-segment bar', (tester) async {
    when(() => repo.fetchIpPools()).thenAnswer(
      (_) async => const [
        IpamPool(
          id: 1,
          name: 'MGMT-VLAN10',
          cidr: '10.10.0.0/24',
          used: 120,
          reserved: 10,
          free: 124,
          vlanId: 10,
          subPoolsCount: 1,
        ),
      ],
    );
    when(() => repo.fetchIpSubPools()).thenAnswer(
      (_) async => const [
        IpamSubPool(
          id: 9,
          poolId: 1,
          poolName: 'MGMT-VLAN10',
          name: 'OLT-Loopbacks',
          cidr: '10.10.0.0/28',
          purpose: 'Management',
          totalIps: 16,
          usedIps: 4,
          availableIps: 12,
          vlanId: 10,
        ),
      ],
    );

    await tester.pumpWidget(_wrap(const IpamPage(), repo: repo));
    await tester.pumpAndSettle();

    expect(find.text('MGMT-VLAN10'), findsOneWidget);
    expect(find.text('10.10.0.0/24'), findsOneWidget);
    expect(find.text('1 Sub-Pool'), findsOneWidget);
    expect(find.text('Used 120  |  Reserved 10  |  Free 124'), findsOneWidget);

    await tester.tap(find.text('Sub-Pools (1)'));
    await tester.pumpAndSettle();
    expect(find.text('OLT-Loopbacks'), findsOneWidget);
    expect(find.text('10.10.0.0/28'), findsOneWidget);
    expect(find.text('Management'), findsOneWidget);
  });

  test('IpamPool and IpamSubPool parse real backend /api/network/ipam schemas', () {
    final pool = IpamPool.fromJson(<String, Object?>{
      'id': 3,
      'name': 'Public /24',
      'cidr': '103.10.10.0/24',
      'gateway': '103.10.10.1',
      'pool_type': 'public',
      'total_ips': 256,
      'used_ips': 42,
      'sub_pools_count': 2,
    });
    expect(pool.used, 42);
    expect(pool.free, 214);
    expect(pool.subPoolsCount, 2);

    final sp = IpamSubPool.fromJson(<String, Object?>{
      'id': 11,
      'pool_id': 3,
      'pool_name': 'Public /24',
      'name': 'PPPoE Static',
      'cidr': '103.10.10.0/26',
      'purpose': 'Customer Broadband',
      'vlan_id': 200,
      'usable_ips': 64,
      'used_ips': 12,
      'available_ips': 52,
    });
    expect(sp.poolId, 3);
    expect(sp.usedIps, 12);
    expect(sp.availableIps, 52);
    expect(sp.purpose, 'Customer Broadband');
  });

  testWidgets('IpamPage renders honest error state with Retry', (tester) async {
    when(() => repo.fetchIpPools()).thenThrow(const OfflineFailure(message: 'Offline'));
    when(() => repo.fetchIpSubPools()).thenAnswer((_) async => const <IpamSubPool>[]);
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

  testWidgets('DiscoveryPage renders real interactive topology graph, sequence tiers, and links', (tester) async {
    const graph = TopologyGraph(
      nodes: <TopologyNode>[
        TopologyNode(
          id: 'mon_1',
          label: 'core-rtr-01',
          ipAddress: '10.20.0.1',
          deviceType: 'Router',
          status: 'ONLINE',
          vendor: 'MikroTik',
          subnetCidr: '10.20.0.0/24',
          monitoringDeviceId: 1,
        ),
        TopologyNode(
          id: 'disc_7',
          label: 'edge-sw-07',
          ipAddress: '10.20.0.7',
          deviceType: 'Switch',
          status: 'ONLINE',
          vendor: 'MikroTik',
          subnetCidr: '10.20.0.0/24',
          discoveredId: 7,
        ),
      ],
      edges: <TopologyEdge>[
        TopologyEdge(
          id: 'e1',
          source: 'mon_1',
          target: 'disc_7',
          sourcePort: 'sfp-sfpplus1',
          targetPort: 'ether1',
          protocol: 'LLDP',
          linkType: 'lldp',
          confidence: 0.95,
          isConfirmed: true,
        ),
      ],
      subnets: <String>['10.20.0.0/24'],
      stats: TopologyStats(nodeCount: 2, edgeCount: 1, confirmedEdges: 1, inferredEdges: 0),
    );

    when(() => repo.fetchDiscoveredDevices()).thenAnswer(
      (_) async => const [
        {'id': 7, 'hostname': 'edge-sw-07', 'ip_address': '10.20.0.7', 'vendor': 'MikroTik', 'status': 'new'},
      ],
    );
    when(() => repo.fetchDiscoveryJobs()).thenAnswer((_) async => const []);
    when(() => repo.fetchTopologyGraph(includeMonitored: any(named: 'includeMonitored'))).thenAnswer((_) async => graph);

    await tester.pumpWidget(_wrap(const DiscoveryPage(), repo: repo, auth: adminAuth));
    await tester.pumpAndSettle();

    // Default tab is real interactive Topology canvas with stats strip & legend
    expect(find.text('Nodes'), findsOneWidget);
    expect(find.text('Confirmed'), findsWidgets);
    expect(find.text('Network'), findsOneWidget);
    expect(find.text('Sequence'), findsOneWidget);
    expect(find.text('Links'), findsWidgets);

    // Switch to Sequence tier view
    await tester.tap(find.text('Sequence'));
    await tester.pumpAndSettle();
    expect(find.text('TIER 1 - CORE & EDGE'), findsOneWidget);
    expect(find.text('TIER 2 - AGGREGATION'), findsOneWidget);
    expect(find.text('core-rtr-01'), findsOneWidget);

    // Switch to Links view
    await tester.tap(find.text('Links').last);
    await tester.pumpAndSettle();
    expect(find.text('sfp-sfpplus1 <-> ether1'), findsOneWidget);

    // Switch to Devices tab and verify Adopt button
    await tester.tap(find.text('Devices (1)'));
    await tester.pumpAndSettle();
    expect(find.text('edge-sw-07'), findsOneWidget);
    expect(find.text('Adopt to Monitoring'), findsOneWidget);
  });

  test('TopologyGraph parses Cytoscape nodes/edges payload and filters confirmed links', () {
    final parsed = TopologyGraph.fromJson(<String, Object?>{
      'nodes': <Object?>[
        <String, Object?>{'data': <String, Object?>{'id': 'mon_1', 'label': 'CCR-Core', 'ip_address': '10.0.0.1', 'device_type': 'Router', 'status': 'ONLINE', 'subnet_cidr': '10.0.0.0/24'}},
        <String, Object?>{'data': <String, Object?>{'id': 'mon_2', 'label': 'OLT-01', 'ip_address': '10.0.0.2', 'device_type': 'OLT', 'status': 'ONLINE', 'subnet_cidr': '10.0.0.0/24'}},
      ],
      'edges': <Object?>[
        <String, Object?>{'data': <String, Object?>{'id': 'e1', 'source': 'mon_1', 'target': 'mon_2', 'source_port': 'sfp1', 'target_port': 'ge1', 'protocol': 'LLDP', 'is_confirmed': true}},
        <String, Object?>{'data': <String, Object?>{'id': 'e2', 'source': 'mon_1', 'target': 'mon_2', 'protocol': 'SUBNET', 'is_confirmed': false}},
      ],
      'subnets': <String>['10.0.0.0/24'],
      'stats': <String, Object?>{'node_count': 2, 'edge_count': 2, 'confirmed_edges': 1, 'inferred_edges': 1},
    });
    expect(parsed.nodes.length, 2);
    expect(parsed.nodes.first.kind, 'router');
    expect(parsed.nodes.last.kind, 'olt');
    expect(parsed.edges.first.portLabel, 'sfp1 <-> ge1');
    final confirmedOnly = parsed.filter(confirmedOnly: true);
    expect(confirmedOnly.edges.length, 1);
    expect(confirmedOnly.stats.confirmedEdges, 1);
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
    when(
      () => repo.askOrbi(
        any(),
        context: any(named: 'context'),
        sessionState: any(named: 'sessionState'),
        cancelToken: any(named: 'cancelToken'),
      ),
    ).thenAnswer(
      (_) async => const OrbiResponse(
        answer: 'Check OLT interface state:\n```cli\nshow interface gpon-olt 0/1/1\n```',
        interactionId: 'int-42',
        suggestions: <String>['Check optical power'],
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
