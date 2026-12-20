import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/errors/app_failure.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/auth/activation_page.dart';
import 'package:orbinms_mobile/features/auth/auth_controller.dart';
import 'package:orbinms_mobile/features/auth/auth_models.dart';
import 'package:orbinms_mobile/features/search/search_models.dart';
import 'package:orbinms_mobile/features/search/search_repository.dart';
import 'package:orbinms_mobile/features/search/universal_search_page.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _IdleAuth extends AuthController {
  @override
  AuthState build() => const AuthState(status: AuthStatus.unauthenticated);
}

class _MockSearchRepo extends Mock implements SearchRepository {}

void main() {
  setUpAll(() {
    registerFallbackValue(CancelToken());
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  testWidgets('ActivationPage expands manual code and Advanced settings cleanly at 360x740', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [authProvider.overrideWith(_IdleAuth.new)],
        child: MaterialApp(
          theme: AppTheme.dark(),
          home: const ActivationPage(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Scan QR Code'), findsOneWidget);
    await tester.tap(find.text('Enter code manually'));
    await tester.pumpAndSettle();
    expect(find.text('Activation code'), findsOneWidget);

    await tester.ensureVisible(find.text('Advanced (Server URL & Device Name)'));
    await tester.tap(find.text('Advanced (Server URL & Device Name)'));
    await tester.pumpAndSettle();
    expect(find.text('Test Connection'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('UniversalSearchPage handles 1-char guard, error+Retry, and zero matches', (tester) async {
    final repo = _MockSearchRepo();
    when(() => repo.search('zz', cancelToken: any(named: 'cancelToken')))
        .thenThrow(const OfflineFailure(message: 'No network.'));
    when(() => repo.search('none', cancelToken: any(named: 'cancelToken')))
        .thenAnswer((_) async => const SearchResults());

    await tester.pumpWidget(
      ProviderScope(
        overrides: [searchRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(
          theme: AppTheme.dark(),
          home: const UniversalSearchPage(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Empty shows Quick Navigation
    expect(find.text('Quick Navigation'), findsOneWidget);

    // 1-char guard
    await tester.enterText(find.byType(TextField), 'a');
    await tester.pump();
    expect(find.text('Type at least 2 characters'), findsOneWidget);

    // Offline error + Retry button
    await tester.enterText(find.byType(TextField), 'zz');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(find.text('No network.'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);

    // Zero matches
    await tester.enterText(find.byType(TextField), 'none');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(find.text('No matches for "none"'), findsOneWidget);
  });
}
