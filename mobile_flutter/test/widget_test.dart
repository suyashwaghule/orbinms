import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:orbinms_mobile/app.dart';
import 'package:orbinms_mobile/core/charts/severity_stacked_bar_chart.dart';
import 'package:orbinms_mobile/features/alerts/alerts_controller.dart';
import 'package:orbinms_mobile/features/auth/auth_controller.dart';
import 'package:orbinms_mobile/features/auth/auth_models.dart';
import 'package:orbinms_mobile/features/pulse/pulse_controller.dart';
import 'package:orbinms_mobile/features/pulse/pulse_models.dart';

class _StubAuthController extends AuthController {
  _StubAuthController(this._initial);
  final AuthState _initial;

  @override
  AuthState build() => _initial;
}

class _StubPulseController extends PulseController {
  @override
  PulseState build() => PulseState(
        loading: false,
        snapshot: PulseSnapshot(
          fleet: const PulseFleetKpi(totalDevices: 12, onlineDevices: 12),
          opticalFleet: const PulseOpticalFleet(optimal: 10, total: 10),
          alertBuckets24h: const <SeverityBucket>[],
          totalAlerts24h: 0,
          attentionNodes: const <PulseAttentionNode>[],
          alertGroups: const <PulseAlertGroup>[],
          syncedAt: DateTime.now(),
        ),
      );

  @override
  Future<bool> refresh() async => true;
}

class _StubAlertsController extends AlertsController {
  @override
  AlertsState build() => const AlertsState(loading: false);

  @override
  Future<bool> refresh() async => true;
}

void main() {
  testWidgets('OrbiNmsApp redirects unauthenticated users to Activation screen', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authProvider.overrideWith(
            () => _StubAuthController(const AuthState(status: AuthStatus.unauthenticated)),
          ),
        ],
        child: const OrbiNmsApp(enableNativeServices: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Pair this device'), findsOneWidget);
    expect(find.text('Scan QR Code'), findsOneWidget);
    expect(find.text('Enter code manually'), findsOneWidget);
  });

  testWidgets('OrbiNmsApp renders 5-tab independent shell when authenticated', (tester) async {
    const user = OrbiUser(
      id: 1,
      name: 'Suyash',
      email: 'ops@orbinms.local',
      role: 'admin',
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authProvider.overrideWith(
            () => _StubAuthController(
              const AuthState(status: AuthStatus.authenticated, user: user),
            ),
          ),
          pulseProvider.overrideWith(_StubPulseController.new),
          alertsProvider.overrideWith(_StubAlertsController.new),
        ],
        child: const OrbiNmsApp(enableNativeServices: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Pulse'), findsWidgets);
    expect(find.text('All 12 devices healthy'), findsOneWidget);
    expect(find.text('Network'), findsWidgets);
    expect(find.text('Alerts'), findsWidgets);
    expect(find.text('Map'), findsOneWidget);
    expect(find.text('Tools'), findsOneWidget);

    await tester.tap(find.text('Alerts').last);
    await tester.pumpAndSettle();
    expect(find.text('All clear'), findsOneWidget);
    expect(find.text('Downtime'), findsOneWidget);

    await tester.tap(find.text('Tools'));
    await tester.pumpAndSettle();
    expect(find.text('Orbi AI Assistant'), findsOneWidget);
    expect(find.text('IPAM & Subnets'), findsOneWidget);
    await tester.drag(find.byType(ListView).last, const Offset(0, -400));
    await tester.pumpAndSettle();
    expect(find.text('Sign Out'), findsOneWidget);
  });
}
