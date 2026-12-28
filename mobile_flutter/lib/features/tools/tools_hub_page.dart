import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/config/app_config.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import '../auth/auth_controller.dart';

class _ToolEntry {
  const _ToolEntry({
    required this.title,
    required this.subtitle,
    required this.icon,
    required this.route,
    this.leading,
    this.badge,
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final Widget? leading;
  final String route;
  final String? badge;
}

class ToolsHubPage extends ConsumerStatefulWidget {
  const ToolsHubPage({super.key});

  @override
  ConsumerState<ToolsHubPage> createState() => _ToolsHubPageState();
}

class _ToolsHubPageState extends ConsumerState<ToolsHubPage> {
  final TextEditingController _searchCtrl = TextEditingController();

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final auth = ref.watch(authProvider);
    final cfg = ref.watch(appConfigProvider);
    final user = auth.user;
    final query = _searchCtrl.text.trim().toLowerCase();

    final tools = <_ToolEntry>[
      const _ToolEntry(
        title: 'Orbi AI Assistant',
        subtitle: 'Diagnostics, CLI templates, and guided triage',
        icon: Icons.auto_awesome_outlined,
        leading: OrbiLogoMark(size: 26),
        route: AppRoutes.assistant,
        badge: 'AI',
      ),
      const _ToolEntry(
        title: 'IPAM & Subnets',
        subtitle: 'Capacity bars, /24 heatmap, Next Free IP',
        icon: Icons.lan_outlined,
        route: AppRoutes.ipam,
      ),
      const _ToolEntry(
        title: 'Auto-Discovery',
        subtitle: 'Discovered nodes, jobs, and neighbor topology',
        icon: Icons.radar_rounded,
        route: AppRoutes.discovery,
      ),
      const _ToolEntry(
        title: 'External Services',
        subtitle: 'HTTP, DNS, and TLS expiration probes',
        icon: Icons.http_rounded,
        route: AppRoutes.services,
      ),
      const _ToolEntry(
        title: 'Notifications & Policy',
        subtitle: 'Alert rules, test dispatch, delivery logs',
        icon: Icons.campaign_outlined,
        route: AppRoutes.notifications,
      ),
      const _ToolEntry(
        title: 'Ops Workbench',
        subtitle: 'Traps, Syslog, Maintenance, MIBs, RW Audit',
        icon: Icons.build_outlined,
        route: AppRoutes.workbench,
      ),
      const _ToolEntry(
        title: 'Settings & Diagnostics',
        subtitle: 'Theme, biometrics, push prefs, debug log',
        icon: Icons.settings_outlined,
        route: AppRoutes.settings,
      ),
    ];

    final filtered = query.isEmpty
        ? tools
        : tools
            .where((t) =>
                t.title.toLowerCase().contains(query) ||
                t.subtitle.toLowerCase().contains(query))
            .toList();

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(title: const Text('Tools')),
      body: ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          // Profile mini-card
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Row(
              children: [
                CircleAvatar(
                  radius: 22,
                  backgroundColor: c.accentSoft,
                  child: Text(
                    (user?.displayName.isNotEmpty ?? false)
                        ? user!.displayName[0].toUpperCase()
                        : 'O',
                    style: text.titleMedium?.copyWith(color: c.accentText),
                  ),
                ),
                const SizedBox(width: AppSpace.x3),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(user?.displayName ?? 'Operator', style: text.bodyLarge),
                      Text(user?.email ?? '', style: text.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis),
                    ],
                  ),
                ),
                StatusPill(
                  label: (user?.role ?? 'viewer').toUpperCase(),
                  tone: OrbiTone.accent,
                  compact: true,
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),

          AppSearchBar(
            controller: _searchCtrl,
            hintText: 'Filter tools...',
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: AppSpace.x4),

          if (filtered.isEmpty)
            const EmptyState(
              icon: Icons.search_off_rounded,
              title: 'No matching tools',
              message: 'Clear search to view all operator tools.',
            )
          else
            for (final tool in filtered) ...[
              StatusCard(
                onTap: () => unawaited(context.push(tool.route)),
                padding: const EdgeInsets.all(AppSpace.x3),
                child: Row(
                  children: [
                    CategoryIconTile(
                      icon: tool.icon,
                      leading: tool.leading,
                      tone: tool.leading != null ? OrbiTone.accent : OrbiTone.neutral,
                    ),
                    const SizedBox(width: AppSpace.x3),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(tool.title, style: text.bodyLarge),
                          Text(tool.subtitle, style: text.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis),
                        ],
                      ),
                    ),
                    if (tool.badge != null) ...[
                      StatusPill(label: tool.badge!, tone: OrbiTone.accent, compact: true),
                      const SizedBox(width: AppSpace.x1),
                    ],
                    Icon(Icons.chevron_right_rounded, color: c.textMuted, size: 18),
                  ],
                ),
              ),
              const SizedBox(height: AppSpace.x2),
            ],

          const SizedBox(height: AppSpace.x4),
          AppButton(
            label: 'Sign Out',
            variant: AppButtonVariant.danger,
            icon: Icons.logout_rounded,
            expand: true,
            onPressed: () async {
              final ok = await AppBottomSheet.confirm(
                context: context,
                title: 'Sign Out?',
                message: 'This revokes this device token, unregisters push alerts, and clears cached data.',
                confirmLabel: 'Sign Out',
                danger: true,
              );
              if (ok) unawaited(ref.read(authProvider.notifier).logout());
            },
          ),
          const SizedBox(height: AppSpace.x4),
          Text(
            'OrbiNMS Mobile v${cfg.fullVersion}',
            style: text.bodySmall,
            textAlign: TextAlign.center,
          ),
        ],
      ),
    );
  }
}
