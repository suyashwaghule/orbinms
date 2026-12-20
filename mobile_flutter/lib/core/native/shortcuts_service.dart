import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:quick_actions/quick_actions.dart';

import '../router/app_router.dart';
import 'push_service.dart';

/// Dynamic launcher app shortcuts (long-press icon on Android/iOS).
class AppShortcutIds {
  const AppShortcutIds._();

  static const String criticalAlerts = 'shortcut_critical_alerts';
  static const String scanQr = 'shortcut_scan_qr';
  static const String oltFleet = 'shortcut_olt_fleet';
  static const String map = 'shortcut_map';

  static DeepLinkTarget? targetFor(String shortcutType) {
    return switch (shortcutType) {
      criticalAlerts => const DeepLinkTarget(
          route: AppRoutes.alerts,
          action: 'filter_critical',
        ),
      scanQr => const DeepLinkTarget(
          route: AppRoutes.pulse,
          action: 'open_qr',
        ),
      oltFleet => const DeepLinkTarget(
          route: AppRoutes.network,
          action: 'tab_olts',
        ),
      map => const DeepLinkTarget(route: AppRoutes.map),
      _ => null,
    };
  }
}

class ShortcutsService {
  ShortcutsService(this._onDeepLink);

  final void Function(DeepLinkTarget target) _onDeepLink;
  static const QuickActions _quickActions = QuickActions();
  bool _initialized = false;

  Future<void> initialize() async {
    if (_initialized || kIsWeb) return;
    _initialized = true;
    try {
      await _quickActions.initialize((String shortcutType) {
        final target = AppShortcutIds.targetFor(shortcutType);
        if (target != null) {
          _onDeepLink(target);
        }
      });

      await _quickActions.setShortcutItems(const <ShortcutItem>[
        ShortcutItem(
          type: AppShortcutIds.criticalAlerts,
          localizedTitle: 'Critical Alerts',
          icon: 'ic_stat_orbinms',
        ),
        ShortcutItem(
          type: AppShortcutIds.scanQr,
          localizedTitle: 'Scan QR',
          icon: 'ic_stat_orbinms',
        ),
        ShortcutItem(
          type: AppShortcutIds.oltFleet,
          localizedTitle: 'OLT Fleet',
          icon: 'ic_stat_orbinms',
        ),
        ShortcutItem(
          type: AppShortcutIds.map,
          localizedTitle: 'Fiber Map',
          icon: 'ic_stat_orbinms',
        ),
      ]);
    } catch (_) {
      // Safe no-op in headless widget tests / desktop.
    }
  }
}

final shortcutsServiceProvider = Provider<ShortcutsService>((ref) {
  return ShortcutsService((target) {
    ref.read(pendingDeepLinkProvider.notifier).enqueue(target);
  });
});
