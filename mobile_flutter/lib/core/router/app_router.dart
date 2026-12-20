import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../features/alerts/alerts_page.dart';
import '../../features/alerts/downtime_page.dart';
import '../../features/auth/activation_page.dart';
import '../../features/auth/auth_controller.dart';
import '../../features/auth/auth_models.dart';
import '../../features/device_detail/device_detail_page.dart';
import '../../features/map/gis_map_page.dart';
import '../../features/network/leased_line_detail_page.dart';
import '../../features/network/network_page.dart';
import '../../features/olt/olt_detail_page.dart';
import '../../features/onu/onu_detail_page.dart';
import '../../features/pulse/pulse_page.dart';
import '../../features/search/universal_search_page.dart';
import '../../features/settings/settings_page.dart';
import '../../features/tools/discovery_page.dart';
import '../../features/tools/ipam_page.dart';
import '../../features/tools/notifications_page.dart';
import '../../features/tools/orbi_assistant_page.dart';
import '../../features/tools/services_page.dart';
import '../../features/tools/tools_hub_page.dart';
import '../../features/tools/workbench_page.dart';
import '../theme/app_tokens.dart';
import '../widgets/component_gallery_page.dart';
import '../widgets/widgets.dart';

/// Canonical route paths for auth, search, and all 5 independent tab stacks.
class AppRoutes {
  const AppRoutes._();

  static const String splash = '/splash';
  static const String activation = '/activation';
  static const String search = '/search';
  static const String pulse = '/pulse';
  static const String network = '/network';
  static const String alerts = '/alerts';
  static const String downtime = '/alerts/downtime';
  static const String map = '/map';
  static const String tools = '/tools';
  static const String ipam = '/tools/ipam';
  static const String discovery = '/tools/discovery';
  static const String services = '/tools/services';
  static const String notifications = '/tools/notifications';
  static const String workbench = '/tools/workbench';
  static const String settings = '/tools/settings';
  static const String assistant = '/assistant';
  static const String gallery = '/gallery';
}

/// Clean calm branded hydration splash while restoring Keystore session.
class AuthSplashPage extends StatelessWidget {
  const AuthSplashPage({super.key});

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Scaffold(
      backgroundColor: c.bgCanvas,
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 64,
              height: 64,
              decoration: BoxDecoration(
                color: c.bgSurface,
                borderRadius: AppRadius.lgAll,
                border: Border.all(color: c.borderStrong),
              ),
              clipBehavior: Clip.antiAlias,
              child: Image.asset(
                'assets/branding/orbinms-icon.png',
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => Icon(
                  Icons.hub_outlined,
                  size: 32,
                  color: c.accentText,
                ),
              ),
            ),
            const SizedBox(height: AppSpace.x4),
            SizedBox(
              width: 24,
              height: 24,
              child: CircularProgressIndicator(
                strokeWidth: 2.2,
                color: c.accentFill,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Temporary screen placeholder until Phases 8-14 implement each tab.
/// Exposes live Search trigger and clean Sign Out inside Tools for end-to-end verification.
class ShellPlaceholderPage extends ConsumerWidget {
  const ShellPlaceholderPage({
    super.key,
    required this.title,
    required this.subtitle,
    this.showSignOut = false,
  });

  final String title;
  final String subtitle;
  final bool showSignOut;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = context.orbi;
    final auth = ref.watch(authProvider);

    return Scaffold(
      appBar: AppBar(
        title: Text(title),
        actions: [
          IconButton(
            tooltip: 'Search network',
            constraints: const BoxConstraints(
              minWidth: AppSpace.tapMin,
              minHeight: AppSpace.tapMin,
            ),
            icon: const Icon(Icons.search_rounded),
            onPressed: () => context.push(AppRoutes.search),
          ),
        ],
      ),
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x6),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.layers_outlined, size: 40, color: c.accentText),
              const SizedBox(height: AppSpace.x3),
              Text(title, style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: AppSpace.x2),
              Text(
                subtitle,
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                      color: c.textSecondary,
                    ),
              ),
              if (auth.isOfflineSession) ...[
                const SizedBox(height: AppSpace.x3),
                const StatusPill(
                  label: 'Offline cached session',
                  tone: OrbiTone.warn,
                  icon: Icons.cloud_off_rounded,
                ),
              ],
              if (showSignOut) ...[
                const SizedBox(height: AppSpace.x6),
                AppButton(
                  label: 'Sign Out (${auth.user?.displayName ?? 'Operator'})',
                  variant: AppButtonVariant.danger,
                  icon: Icons.logout_rounded,
                  loading: auth.isBusy,
                  onPressed: () async {
                    final confirm = await AppBottomSheet.confirm(
                      context: context,
                      title: 'Sign Out?',
                      message:
                          'This revokes the device session, unregisters push alerts, and clears cached data.',
                      confirmLabel: 'Sign Out',
                      danger: true,
                    );
                    if (confirm) {
                      unawaited(ref.read(authProvider.notifier).logout());
                    }
                  },
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// 5-tab persistent shell preserving independent navigation stack & scroll state per tab.
class MainNavShell extends StatelessWidget {
  const MainNavShell({super.key, required this.navigationShell});

  final StatefulNavigationShell navigationShell;

  void _onTap(int index) {
    navigationShell.goBranch(
      index,
      initialLocation: index == navigationShell.currentIndex,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: navigationShell,
      bottomNavigationBar: NavigationBar(
        selectedIndex: navigationShell.currentIndex,
        onDestinationSelected: _onTap,
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.home_outlined),
            selectedIcon: Icon(Icons.home_rounded),
            label: 'Pulse',
          ),
          NavigationDestination(
            icon: Icon(Icons.dns_outlined),
            selectedIcon: Icon(Icons.dns_rounded),
            label: 'Network',
          ),
          NavigationDestination(
            icon: Icon(Icons.notifications_outlined),
            selectedIcon: Icon(Icons.notifications_rounded),
            label: 'Alerts',
          ),
          NavigationDestination(
            icon: Icon(Icons.map_outlined),
            selectedIcon: Icon(Icons.map_rounded),
            label: 'Map',
          ),
          NavigationDestination(
            icon: Icon(Icons.grid_view_outlined),
            selectedIcon: Icon(Icons.grid_view_rounded),
            label: 'Tools',
          ),
        ],
      ),
    );
  }
}

/// Bridges Riverpod auth state changes into GoRouter's refreshListenable.
class _AuthRouterRefresh extends ChangeNotifier {
  void ping() => notifyListeners();
}

final appRouterProvider = Provider<GoRouter>((ref) {
  final refresh = _AuthRouterRefresh();
  ref.listen<AuthState>(authProvider, (_, _) => refresh.ping());
  ref.onDispose(refresh.dispose);

  return GoRouter(
    initialLocation: AppRoutes.pulse,
    refreshListenable: refresh,
    redirect: (BuildContext context, GoRouterState state) {
      final loc = state.matchedLocation;
      if (kDebugMode && loc == AppRoutes.gallery) return null;

      final auth = ref.read(authProvider);
      if (auth.status == AuthStatus.hydrating) {
        return loc == AppRoutes.splash ? null : AppRoutes.splash;
      }
      if (auth.status == AuthStatus.unauthenticated) {
        return loc == AppRoutes.activation ? null : AppRoutes.activation;
      }
      // Authenticated
      if (loc == AppRoutes.splash || loc == AppRoutes.activation) {
        return AppRoutes.pulse;
      }
      return null;
    },
    routes: [
      GoRoute(
        path: AppRoutes.splash,
        builder: (context, state) => const AuthSplashPage(),
      ),
      GoRoute(
        path: AppRoutes.activation,
        builder: (context, state) => const ActivationPage(),
      ),
      GoRoute(
        path: AppRoutes.search,
        builder: (context, state) => UniversalSearchPage(
          initialQuery: state.uri.queryParameters['q'],
        ),
      ),
      GoRoute(
        path: AppRoutes.assistant,
        builder: (context, state) => const OrbiAssistantPage(),
      ),
      if (kDebugMode)
        GoRoute(
          path: AppRoutes.gallery,
          builder: (context, state) => const ComponentGalleryPage(),
        ),
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) =>
            MainNavShell(navigationShell: navigationShell),
        branches: [
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.pulse,
                builder: (context, state) => const PulsePage(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.network,
                builder: (context, state) => const NetworkPage(),
                routes: [
                  GoRoute(
                    path: 'circuits/:id',
                    builder: (context, state) => LeasedLineDetailPage(
                      lineId: int.tryParse(state.pathParameters['id'] ?? '') ?? 0,
                    ),
                  ),
                  GoRoute(
                    path: 'olt/:id',
                    builder: (context, state) => OltDetailPage(
                      oltId: int.tryParse(state.pathParameters['id'] ?? '') ?? 0,
                    ),
                  ),
                  GoRoute(
                    path: 'onus/:id',
                    builder: (context, state) => OnuDetailPage(
                      onuId: int.tryParse(state.pathParameters['id'] ?? '') ?? 0,
                    ),
                  ),
                  GoRoute(
                    path: 'device/:id',
                    builder: (context, state) => DeviceDetailPage(
                      deviceId: int.tryParse(state.pathParameters['id'] ?? '') ?? 0,
                    ),
                  ),
                ],
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.alerts,
                builder: (context, state) => const AlertsPage(),
                routes: [
                  GoRoute(
                    path: 'downtime',
                    builder: (context, state) => const DowntimePage(),
                  ),
                ],
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.map,
                builder: (context, state) => const GisMapPage(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.tools,
                builder: (context, state) => const ToolsHubPage(),
                routes: [
                  GoRoute(
                    path: 'ipam',
                    builder: (context, state) => const IpamPage(),
                  ),
                  GoRoute(
                    path: 'discovery',
                    builder: (context, state) => const DiscoveryPage(),
                  ),
                  GoRoute(
                    path: 'services',
                    builder: (context, state) => const ServicesPage(),
                  ),
                  GoRoute(
                    path: 'notifications',
                    builder: (context, state) => const NotificationsPage(),
                  ),
                  GoRoute(
                    path: 'workbench',
                    builder: (context, state) => const WorkbenchPage(),
                  ),
                  GoRoute(
                    path: 'settings',
                    builder: (context, state) => const SettingsPage(),
                  ),
                ],
              ),
            ],
          ),
        ],
      ),
    ],
  );
});
