import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'core/native/biometric_guard.dart';
import 'core/native/push_service.dart';
import 'core/native/security_channel.dart';
import 'core/native/shortcuts_service.dart';
import 'core/network/api_client.dart';
import 'core/router/app_router.dart';
import 'core/theme/app_theme.dart';
import 'core/theme/app_tokens.dart';
import 'features/auth/auth_controller.dart';

class OrbiNmsApp extends ConsumerStatefulWidget {
  const OrbiNmsApp({
    super.key,
    this.enableNativeServices = true,
  });

  /// Disabled in pure UI widget tests that do not attach native platform channels.
  final bool enableNativeServices;

  @override
  ConsumerState<OrbiNmsApp> createState() => _OrbiNmsAppState();
}

class _OrbiNmsAppState extends ConsumerState<OrbiNmsApp> {
  @override
  void initState() {
    super.initState();
    if (widget.enableNativeServices) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        // Hydrate FLAG_SECURE preference, push channels, and dynamic shortcuts.
        ref.read(flagSecureProvider);
        unawaited(ref.read(pushServiceProvider).initialize());
        unawaited(ref.read(shortcutsServiceProvider).initialize());
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final router = ref.watch(appRouterProvider);
    final preset = ref.watch(themePresetProvider);

    // Wire explicit 401 session revocation hook to AuthController without circular DI.
    ref.read(sessionRevokedHookProvider).callback =
        (reason) => ref.read(authProvider.notifier).handleSessionRevoked(reason);

    // Consume queued deep links from cold-start push notifications or launcher shortcuts.
    ref.listen<DeepLinkTarget?>(pendingDeepLinkProvider, (previous, next) {
      if (next == null) return;
      final consumed = ref.read(pendingDeepLinkProvider.notifier).consume();
      if (consumed != null) {
        router.go(consumed.route);
      }
    });

    final (ThemeMode mode, ThemeData lightTheme, ThemeData darkTheme) = switch (preset) {
      AppThemePreset.dark => (ThemeMode.dark, AppTheme.light(), AppTheme.dark()),
      AppThemePreset.light => (ThemeMode.light, AppTheme.light(), AppTheme.dark()),
      AppThemePreset.amoled => (ThemeMode.dark, AppTheme.light(), AppTheme.amoled()),
      AppThemePreset.sunlight => (ThemeMode.light, AppTheme.sunlight(), AppTheme.dark()),
      AppThemePreset.system => (ThemeMode.system, AppTheme.light(), AppTheme.dark()),
    };

    return MaterialApp.router(
      title: 'OrbiNMS',
      debugShowCheckedModeBanner: false,
      themeMode: mode,
      theme: lightTheme,
      darkTheme: darkTheme,
      routerConfig: router,
      builder: (context, child) {
        final content = child ?? const SizedBox.shrink();
        if (!widget.enableNativeServices) return content;
        return BiometricLockHost(child: content);
      },
    );
  }
}
