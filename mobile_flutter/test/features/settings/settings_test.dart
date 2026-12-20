import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/config/app_config.dart';
import 'package:orbinms_mobile/core/native/biometric_guard.dart';
import 'package:orbinms_mobile/core/native/push_service.dart';
import 'package:orbinms_mobile/core/native/security_channel.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/auth/auth_controller.dart';
import 'package:orbinms_mobile/features/auth/auth_models.dart';
import 'package:orbinms_mobile/features/network/network_controller.dart';
import 'package:orbinms_mobile/features/settings/settings_page.dart';
import 'package:orbinms_mobile/features/settings/settings_preferences.dart';
import 'package:orbinms_mobile/features/settings/settings_repository.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _MockSettingsRepo extends Mock implements SettingsRepository {}

class _MockPushService extends Mock implements PushService {
  @override
  bool get isFirebaseReady => false;
}

class _StubAuthController extends AuthController {
  @override
  AuthState build() => const AuthState(
        status: AuthStatus.authenticated,
        user: OrbiUser(id: 1, name: 'Suyash', email: 'ops@orbinms.local', role: 'admin'),
        deviceName: 'Pixel 9 Pro',
      );
}

class _StubBiometricController extends BiometricGuardController {
  @override
  BiometricGuardState build() => const BiometricGuardState(isEnabled: false, hydrated: true);
}

class _StubFlagSecureController extends FlagSecureController {
  @override
  bool build() => false;
}

class _StubNetworkController extends NetworkController {
  @override
  NetworkState build() => const NetworkState(loading: false);
}

void main() {
  late _MockSettingsRepo repo;
  late _MockPushService push;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    repo = _MockSettingsRepo();
    push = _MockPushService();
    when(() => repo.fetchPairedDevices()).thenAnswer(
      (_) async => const [
        PairedDeviceItem(
          id: 1,
          deviceName: 'Pixel 9 Pro',
          platform: 'android',
          appVersion: '4.0.0',
          ipAddress: '10.0.0.5',
          lastActiveAt: '2026-12-20T12:00:00Z',
        ),
        PairedDeviceItem(
          id: 2,
          deviceName: 'Galaxy S23 Field',
          platform: 'android',
          appVersion: '3.9.2',
          ipAddress: '10.0.0.8',
          lastActiveAt: '2026-12-19T08:00:00Z',
        ),
      ],
    );
    when(() => repo.checkNotificationPermission()).thenAnswer((_) async => true);
    when(() => repo.fetchAppInfo()).thenAnswer(
      (_) async => const MobileAppInfo(
        latestVersion: '4.1.0',
        downloadUrl: 'https://orbi.shyamsundarwaghule.online/api/mobile/download',
        releaseNotes: 'Added offline tile pre-caching.',
        sha256: 'abc123def456',
        apkSizeMb: 28.4,
        apkConfigured: true,
      ),
    );
    when(() => push.updatePreferences(
          minSeverity: any(named: 'minSeverity'),
          quietHoursEnabled: any(named: 'quietHoursEnabled'),
          quietHoursStart: any(named: 'quietHoursStart'),
          quietHoursEnd: any(named: 'quietHoursEnd'),
        )).thenAnswer((_) async => true);
  });

  test('compareSemver compares major/minor/patch cleanly ignoring build suffix', () {
    expect(compareSemver('4.0.0+1', '4.1.0'), lessThan(0));
    expect(compareSemver('v4.0.0', '4.0.0+9'), equals(0));
    expect(compareSemver('5.0.0', '4.9.9'), greaterThan(0));
  });

  testWidgets('SettingsPage renders push, biometrics, paired devices, and update checker', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          settingsRepositoryProvider.overrideWithValue(repo),
          pushServiceProvider.overrideWithValue(push),
          authProvider.overrideWith(_StubAuthController.new),
          biometricGuardProvider.overrideWith(_StubBiometricController.new),
          flagSecureProvider.overrideWith(_StubFlagSecureController.new),
          networkProvider.overrideWith(_StubNetworkController.new),
          appConfigProvider.overrideWithValue(const AppConfig(appVersion: '4.0.0', buildNumber: '1')),
        ],
        child: MaterialApp(
          theme: AppTheme.dark(),
          home: const SettingsPage(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Settings & Diagnostics'), findsOneWidget);
    expect(find.text('Quiet Hours'), findsOneWidget);
    expect(find.text('Biometric Lock'), findsOneWidget);
    expect(find.text('Screen Privacy (FLAG_SECURE)'), findsOneWidget);

    final listScroll = find.byType(Scrollable).first;
    await tester.scrollUntilVisible(
      find.text('Galaxy S23 Field'),
      300,
      scrollable: listScroll,
    );
    expect(find.text('Galaxy S23 Field'), findsOneWidget);
    expect(find.text('Revoke All Others'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.text('Check for Updates'),
      300,
      scrollable: listScroll,
    );
    await tester.tap(find.text('Check for Updates'));
    await tester.pumpAndSettle();

    expect(find.text('UPDATE AVAILABLE'), findsOneWidget);
    expect(find.text('Latest: v4.1.0'), findsOneWidget);
    expect(find.text('Download APK (28.4 MB)'), findsOneWidget);
  });
}
