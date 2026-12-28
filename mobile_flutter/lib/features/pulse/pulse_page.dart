import 'dart:async';
import 'dart:math' as math;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/charts/charts.dart';
import '../../core/native/haptics.dart';
import '../../core/native/qr_payload_parser.dart';
import '../../core/native/qr_scanner_sheet.dart';
import '../../core/network/connectivity_state.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import '../auth/auth_controller.dart';
import 'pulse_controller.dart';
import 'pulse_models.dart';

class PulsePage extends ConsumerWidget {
  const PulsePage({super.key});

  Future<void> _scanQr(BuildContext context, WidgetRef ref) async {
    final payload = await showQrScannerSheet(
      context,
      title: 'Scan Node or ONU QR',
      hint: 'Jump straight to an OLT, ONU serial, or MAC address.',
    );
    if (!context.mounted || payload == null) return;
    if (payload is QrEntityLinkPayload) {
      context.go('${AppRoutes.network}?entity=${payload.entityType}&id=${payload.entityId}');
      return;
    }
    if (payload is QrAssetTagPayload && payload.identifier.isNotEmpty) {
      await context.push('${AppRoutes.search}?q=${Uri.encodeComponent(payload.identifier)}');
      return;
    }
    if (payload is QrPairingPayload) {
      AppSnack.showInfo(context, 'This device is already paired.');
    }
  }

  Future<void> _handleAckGroup(
    BuildContext context,
    WidgetRef ref,
    PulseSnapshot prev,
    PulseAlertGroup group,
  ) async {
    unawaited(ref.read(appHapticsProvider).success());
    final res = await ref.read(pulseProvider.notifier).ackGroup(group);
    if (!context.mounted) return;
    if (res.ok) {
      final msg = res.failedCount > 0
          ? 'Acknowledged ${res.ackedCount}, ${res.failedCount} failed.'
          : 'Acknowledged ${Formatters.pluralize(res.ackedCount, 'alert')}.';
      AppSnack.showSuccess(
        context,
        msg,
        undoLabel: 'Undo',
        onUndo: () => ref.read(pulseProvider.notifier).restoreSnapshot(prev),
      );
    } else {
      AppSnack.showError(context, res.error ?? 'Acknowledge failed.');
    }
  }

  String _cleanGreetingName(String? displayName) {
    final trimmed = (displayName ?? '').trim();
    if (trimmed.isEmpty) return '';
    final first = trimmed.split(RegExp(r'\s+')).first;
    final lower = first.toLowerCase();
    if (lower == 'system' || lower == 'admin' || lower == 'root' || lower == 'operator') {
      return '';
    }
    return first;
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final state = ref.watch(pulseProvider);
    final net = ref.watch(connectivityProvider);
    final user = ref.watch(authProvider).user;

    final (String syncLabel, OrbiTone syncTone, IconData syncIcon) =
        _buildSyncBadge(net, state);
    final greetingName = _cleanGreetingName(user?.displayName);

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        titleSpacing: AppSpace.x4,
        title: Row(
          children: [
            Container(
              width: 30,
              height: 30,
              decoration: const BoxDecoration(
                color: Color(0xFF7E03E6),
                shape: BoxShape.circle,
              ),
              clipBehavior: Clip.antiAlias,
              child: Image.asset(
                'assets/branding/orbinms-icon.png',
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => const Icon(
                  Icons.hub_outlined,
                  size: 18,
                  color: Colors.white,
                ),
              ),
            ),
            const SizedBox(width: AppSpace.x2),
            Flexible(
              child: RichText(
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                text: TextSpan(
                  style: text.titleMedium?.copyWith(fontWeight: FontWeight.w800),
                  children: [
                    TextSpan(text: 'Orbi ', style: TextStyle(color: c.textPrimary)),
                    TextSpan(text: 'NMS', style: TextStyle(color: c.accentText)),
                  ],
                ),
              ),
            ),
            const SizedBox(width: AppSpace.x2),
            StatusPill(
              label: syncLabel,
              tone: syncTone,
              icon: syncIcon,
              compact: true,
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Scan QR or barcode',
            constraints: const BoxConstraints(
              minWidth: AppSpace.tapMin,
              minHeight: AppSpace.tapMin,
            ),
            icon: const Icon(Icons.qr_code_scanner_rounded),
            onPressed: () => unawaited(_scanQr(context, ref)),
          ),
          IconButton(
            tooltip: 'Search network',
            constraints: const BoxConstraints(
              minWidth: AppSpace.tapMin,
              minHeight: AppSpace.tapMin,
            ),
            icon: const Icon(Icons.search_rounded),
            onPressed: () => context.push(AppRoutes.search),
          ),
          const SizedBox(width: AppSpace.x1),
        ],
      ),
      body: RefreshIndicator(
        color: c.accentFill,
        backgroundColor: c.bgElevated,
        onRefresh: () async {
          final ok = await ref.read(pulseProvider.notifier).refresh();
          if (!context.mounted) return;
          if (!ok) {
            final err = ref.read(pulseProvider).errorMessage;
            AppSnack.showError(
              context,
              err ?? 'Refresh failed. Showing last synced data.',
            );
          }
        },
        child: _buildBody(context, ref, state, text, c, greetingName),
      ),
    );
  }

  Widget _buildBody(
    BuildContext context,
    WidgetRef ref,
    PulseState state,
    TextTheme text,
    OrbiColors c,
    String greetingName,
  ) {
    if (state.loading && state.snapshot == null) {
      return ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: const [
          SkeletonShimmer(height: 138, borderRadius: BorderRadius.all(Radius.circular(20))),
          SizedBox(height: AppSpace.x3),
          Row(
            children: [
              Expanded(child: SkeletonShimmer(height: 82, borderRadius: BorderRadius.all(Radius.circular(16)))),
              SizedBox(width: AppSpace.x3),
              Expanded(child: SkeletonShimmer(height: 82, borderRadius: BorderRadius.all(Radius.circular(16)))),
            ],
          ),
          SizedBox(height: AppSpace.x3),
          SkeletonShimmer(height: 130, borderRadius: BorderRadius.all(Radius.circular(16))),
          SizedBox(height: AppSpace.x4),
          SkeletonCardList(count: 2),
        ],
      );
    }

    if (state.snapshot == null) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 48),
          ErrorState(
            message: state.errorMessage ?? 'Unable to load Pulse dashboard.',
            technicalDetail: state.technicalDetail,
            onRetry: () => unawaited(ref.read(pulseProvider.notifier).refresh()),
          ),
        ],
      );
    }

    final snap = state.snapshot!;
    final fleet = snap.fleet;
    final massOutage = snap.primaryMassOutage;

    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(
        AppSpace.x4,
        AppSpace.x2,
        AppSpace.x4,
        AppSpace.x8,
      ),
      children: [
        if (greetingName.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpace.x1),
            child: Text(
              'Welcome back, $greetingName',
              style: text.bodySmall?.copyWith(color: c.textSecondary),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
          ),

        // 1. Solid Brand-Color Status Hero with Single Integrated Availability Ring
        if (fleet.isEmpty) ...[
          _EmptyFleetHero(onOpenTools: () => context.go(AppRoutes.tools)),
          const SizedBox(height: AppSpace.x3),
        ] else ...[
          _SolidStatusHero(
            fleet: fleet,
            massOutage: massOutage,
            onOpenAlerts: () => context.go(AppRoutes.alerts),
            onOpenAffected: massOutage?.oltId != null
                ? () => context.go('${AppRoutes.network}?entity=olt&id=${massOutage!.oltId}')
                : () => context.go('${AppRoutes.network}?filter=offline'),
            onAckAll: massOutage != null
                ? () => unawaited(_handleAckGroup(context, ref, snap, massOutage))
                : null,
          ),
          const SizedBox(height: AppSpace.x3),

          // 2. Crisp 2x2 KPI Cards with Solid Semantic Icon Squares
          _KpiGrid2x2(
            fleet: fleet,
            onTapTotal: () => context.go(AppRoutes.network),
            onTapOnline: () => context.go('${AppRoutes.network}?filter=online'),
            onTapOffline: () => context.go('${AppRoutes.network}?filter=offline'),
            onTapCritical: () => context.go('${AppRoutes.alerts}?severity=critical'),
          ),
          const SizedBox(height: AppSpace.x4),
        ],

        // 3. Quick Access Buttons for Important Pages
        Text('Quick Access', style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
        const SizedBox(height: AppSpace.x2),
        _QuickActionsGrid(
          actions: [
            _QuickActionItem(
              label: 'OLTs',
              icon: Icons.router_rounded,
              color: const Color(0xFF6D28D9),
              onTap: () => context.go('${AppRoutes.network}?segment=olts'),
            ),
            _QuickActionItem(
              label: 'IPAM',
              icon: Icons.lan_outlined,
              color: const Color(0xFF0284C7),
              onTap: () => unawaited(context.push(AppRoutes.ipam)),
            ),
            _QuickActionItem(
              label: 'Topology',
              icon: Icons.hub_outlined,
              color: const Color(0xFF7E03E6),
              onTap: () => unawaited(context.push(AppRoutes.discovery)),
            ),
            _QuickActionItem(
              label: 'Orbi AI',
              icon: Icons.auto_awesome_outlined,
              iconWidget: const OrbiLogoMark(size: 26),
              color: const Color(0xFF9333EA),
              onTap: () => unawaited(context.push(AppRoutes.assistant)),
            ),
            _QuickActionItem(
              label: 'Services',
              icon: Icons.http_rounded,
              color: const Color(0xFF059669),
              onTap: () => unawaited(context.push(AppRoutes.services)),
            ),
            _QuickActionItem(
              label: 'Fiber Map',
              icon: Icons.map_outlined,
              color: const Color(0xFF0D9488),
              onTap: () => context.go(AppRoutes.map),
            ),
            _QuickActionItem(
              label: 'Downtime',
              icon: Icons.history_rounded,
              color: const Color(0xFFD97706),
              onTap: () => unawaited(context.push(AppRoutes.downtime)),
            ),
            _QuickActionItem(
              label: 'Alerts',
              icon: Icons.notifications_active_outlined,
              color: const Color(0xFFDC2626),
              onTap: () => context.go(AppRoutes.alerts),
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x4),

        // 4. Meaningful Optical Health Card (Real Donut + Fixed Multi-Segment Bar + Exact Counts)
        if (snap.opticalFleet.total > 0) ...[
          _OpticalHealthCard(
            optical: snap.opticalFleet,
            onTapCritical: () => context.go('${AppRoutes.network}?filter=critical_rx'),
          ),
          const SizedBox(height: AppSpace.x4),
        ],

        // 5. Needs Attention Queue (deduplicated clean titles)
        if (snap.alertGroups.isNotEmpty || snap.attentionNodes.isNotEmpty) ...[
          Row(
            children: [
              Expanded(
                child: Text(
                  'Needs Attention',
                  style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700),
                ),
              ),
              TextButton(
                onPressed: () => context.go(AppRoutes.alerts),
                child: Text(
                  'View All',
                  style: text.labelLarge?.copyWith(color: c.accentText),
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x1),
          for (final g in snap.alertGroups.take(3)) ...[
            _AttentionGroupRow(
              group: g,
              onAck: () => unawaited(_handleAckGroup(context, ref, snap, g)),
              onOpen: () => g.oltId != null
                  ? context.go('${AppRoutes.network}?entity=olt&id=${g.oltId}')
                  : context.go(AppRoutes.alerts),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
          for (final node in snap.attentionNodes.take(3)) ...[
            _AttentionNodeRow(
              node: node,
              onTap: () => context.go('${AppRoutes.network}?entity=device&id=${node.id}'),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
          const SizedBox(height: AppSpace.x3),
        ],

        // 6. Pinned Watchlist / Favorites
        if (state.pins.isNotEmpty) ...[
          Text('Pinned Watchlist', style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
          const SizedBox(height: AppSpace.x2),
          for (final pin in state.pins) ...[
            _PinnedWatchCard(
              pin: pin,
              attentionMatch: snap.attentionNodes
                  .where((n) => n.id == pin.id)
                  .firstOrNull,
              onTap: () => context.go('${AppRoutes.network}?entity=${pin.entityType}&id=${pin.id}'),
              onUnpin: () => unawaited(ref.read(pulseProvider.notifier).removePin(pin.dedupeKey)),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
          const SizedBox(height: AppSpace.x3),
        ],

        // 7. 24h Alert Activity (collapses to 1-line "Quiet 24h" badge when zero!)
        if (snap.totalAlerts24h == 0)
          StatusCard(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpace.x4,
              vertical: AppSpace.x3,
            ),
            child: Row(
              children: [
                Icon(Icons.verified_outlined, size: 18, color: c.okText),
                const SizedBox(width: AppSpace.x2),
                Expanded(child: Text('Quiet 24h', style: text.bodyLarge)),
                Text(
                  '0 alerts',
                  style: AppText.mono(context, size: 12, color: c.textMuted),
                ),
              ],
            ),
          )
        else
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        '24h Alert Activity',
                        style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                      decoration: BoxDecoration(
                        color: c.accentSoft,
                        borderRadius: AppRadius.pill,
                      ),
                      child: Text(
                        Formatters.pluralize(snap.totalAlerts24h, 'event'),
                        style: AppText.mono(context, size: 12, weight: FontWeight.w700, color: c.accentText),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpace.x3),
                SeverityStackedBarChart(
                  buckets: snap.alertBuckets24h,
                  height: 142,
                  onBarTap: (_) => context.go(AppRoutes.alerts),
                ),
              ],
            ),
          ),
      ],
    );
  }

  (String, OrbiTone, IconData) _buildSyncBadge(ConnectivitySnapshot net, PulseState state) {
    if (net.isOffline) return ('Offline', OrbiTone.warn, Icons.cloud_off_rounded);
    if (state.isStale && state.snapshot != null) {
      return ('Stale ${Formatters.relativeTime(state.snapshot!.syncedAt)}', OrbiTone.warn, Icons.schedule_rounded);
    }
    if (state.refreshing) return ('Syncing', OrbiTone.info, Icons.sync_rounded);
    return ('Live', OrbiTone.ok, Icons.circle);
  }
}

class _SolidStatusHero extends StatelessWidget {
  const _SolidStatusHero({
    required this.fleet,
    required this.massOutage,
    required this.onOpenAlerts,
    required this.onOpenAffected,
    this.onAckAll,
  });

  final PulseFleetKpi fleet;
  final PulseAlertGroup? massOutage;
  final VoidCallback onOpenAlerts;
  final VoidCallback onOpenAffected;
  final VoidCallback? onAckAll;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final ratio = fleet.totalDevices > 0
        ? (fleet.onlineDevices / fleet.totalDevices).clamp(0.0, 1.0)
        : 0.0;
    final pctLabel = fleet.totalDevices > 0 ? '${(ratio * 100).toStringAsFixed(ratio == 1 ? 0 : 1)}%' : '--';

    final hasOffline = fleet.offlineDevices > 0;
    final hasCritical = fleet.criticalAlerts > 0;

    final List<Color> gradient;
    final String headline;
    final String subtitle;
    final IconData statusIcon;

    if (massOutage != null) {
      gradient = const [Color(0xFFB91C1C), Color(0xFFDC2626)];
      headline = 'Mass Outage Detected';
      subtitle = massOutage!.displayTitle;
      statusIcon = Icons.warning_rounded;
    } else if (hasOffline) {
      gradient = const [Color(0xFFB91C1C), Color(0xFFDC2626)];
      headline = '${Formatters.pluralize(fleet.offlineDevices, 'device')} offline';
      subtitle = '${fleet.onlineDevices}/${fleet.totalDevices} online  |  ${Formatters.pluralize(fleet.criticalAlerts, 'critical alert')}';
      statusIcon = Icons.error_outline_rounded;
    } else if (hasCritical) {
      gradient = const [Color(0xFF5B21B6), Color(0xFF7C3AED)];
      headline = '${Formatters.pluralize(fleet.criticalAlerts, 'critical alert')} active';
      subtitle = '${fleet.onlineDevices}/${fleet.totalDevices} devices online  |  Review alarms';
      statusIcon = Icons.notifications_active_rounded;
    } else {
      gradient = const [Color(0xFF047857), Color(0xFF059669)];
      headline = 'All ${fleet.totalDevices} devices healthy';
      subtitle = fleet.degradedDevices > 0
          ? '${Formatters.pluralize(fleet.degradedDevices, 'degraded node')} under watch'
          : 'Zero outages or critical alarms';
      statusIcon = Icons.verified_rounded;
    }

    return Container(
      padding: const EdgeInsets.all(AppSpace.x4),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: gradient,
        ),
        borderRadius: const BorderRadius.all(Radius.circular(20)),
        boxShadow: [
          BoxShadow(
            color: gradient.first.withValues(alpha: 0.30),
            blurRadius: 20,
            offset: const Offset(0, 8),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(statusIcon, size: 16, color: Colors.white),
                        const SizedBox(width: 6),
                        Flexible(
                          child: Text(
                            'NETWORK OVERVIEW',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: text.labelMedium?.copyWith(
                              color: Colors.white.withValues(alpha: 0.85),
                              letterSpacing: 0.6,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpace.x2),
                    Text(
                      headline,
                      style: text.headlineSmall?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      subtitle,
                      style: text.bodyMedium?.copyWith(
                        color: Colors.white.withValues(alpha: 0.88),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: AppSpace.x3),
              // Single crisp availability ring (never duplicated elsewhere!)
              SizedBox(
                width: 72,
                height: 72,
                child: CustomPaint(
                  painter: _RingGaugePainter(
                    fraction: ratio,
                    trackColor: Colors.white.withValues(alpha: 0.24),
                    arcColor: Colors.white,
                    stroke: 7.5,
                  ),
                  child: Center(
                    child: Text(
                      pctLabel,
                      style: AppText.mono(
                        context,
                        size: 13,
                        weight: FontWeight.w800,
                        color: Colors.white,
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
          if (massOutage != null || hasOffline || hasCritical) ...[
            const SizedBox(height: AppSpace.x3),
            Wrap(
              spacing: AppSpace.x2,
              runSpacing: AppSpace.x2,
              children: [
                if (massOutage != null && onAckAll != null)
                  _HeroButton(
                    label: 'Ack All (${massOutage!.unackedCount})',
                    icon: Icons.done_all_rounded,
                    filled: true,
                    accent: gradient.first,
                    onTap: onAckAll!,
                  )
                else
                  _HeroButton(
                    label: 'Review Alerts',
                    icon: Icons.notifications_active_outlined,
                    filled: true,
                    accent: gradient.first,
                    onTap: onOpenAlerts,
                  ),
                _HeroButton(
                  label: hasOffline ? 'View Offline' : 'Open Fleet',
                  icon: Icons.dns_outlined,
                  filled: false,
                  accent: Colors.white,
                  onTap: hasOffline ? onOpenAffected : onOpenAlerts,
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

class _HeroButton extends StatelessWidget {
  const _HeroButton({
    required this.label,
    required this.icon,
    required this.filled,
    required this.accent,
    required this.onTap,
  });

  final String label;
  final IconData icon;
  final bool filled;
  final Color accent;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: filled ? Colors.white : Colors.white.withValues(alpha: 0.16),
      shape: RoundedRectangleBorder(
        borderRadius: AppRadius.mdAll,
        side: filled ? BorderSide.none : BorderSide(color: Colors.white.withValues(alpha: 0.45)),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(icon, size: 16, color: filled ? accent : Colors.white),
              const SizedBox(width: 6),
              Text(
                label,
                style: Theme.of(context).textTheme.labelLarge?.copyWith(
                      color: filled ? accent : Colors.white,
                      fontWeight: FontWeight.w700,
                    ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _EmptyFleetHero extends StatelessWidget {
  const _EmptyFleetHero({required this.onOpenTools});
  final VoidCallback onOpenTools;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Container(
      padding: const EdgeInsets.all(AppSpace.x5),
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          colors: [Color(0xFF5B21B6), Color(0xFF7C3AED)],
        ),
        borderRadius: BorderRadius.all(Radius.circular(20)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Ready to monitor your network',
            style: text.titleMedium?.copyWith(color: Colors.white, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: AppSpace.x1),
          Text(
            'Run Auto-Discovery or add your first OLT from Tools to see live telemetry here.',
            style: text.bodyMedium?.copyWith(color: Colors.white.withValues(alpha: 0.9)),
          ),
          const SizedBox(height: AppSpace.x4),
          _HeroButton(
            label: 'Open Tools',
            icon: Icons.radar_rounded,
            filled: true,
            accent: const Color(0xFF5B21B6),
            onTap: onOpenTools,
          ),
        ],
      ),
    );
  }
}

class _KpiGrid2x2 extends StatelessWidget {
  const _KpiGrid2x2({
    required this.fleet,
    required this.onTapTotal,
    required this.onTapOnline,
    required this.onTapOffline,
    required this.onTapCritical,
  });

  final PulseFleetKpi fleet;
  final VoidCallback onTapTotal;
  final VoidCallback onTapOnline;
  final VoidCallback onTapOffline;
  final VoidCallback onTapCritical;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final offlineActive = fleet.offlineDevices > 0;
    final critActive = fleet.criticalAlerts > 0;

    return Column(
      children: [
        Row(
          children: [
            Expanded(
              child: _SolidKpiTile(
                label: 'Total Devices',
                value: fleet.totalDevices.toString(),
                icon: Icons.dns_rounded,
                solidColor: const Color(0xFF6D28D9),
                onTap: onTapTotal,
              ),
            ),
            const SizedBox(width: AppSpace.x3),
            Expanded(
              child: _SolidKpiTile(
                label: 'Online',
                value: fleet.onlineDevices.toString(),
                subLabel: fleet.degradedDevices > 0 ? '${fleet.degradedDevices} degraded' : 'All reachable',
                icon: Icons.check_circle_rounded,
                solidColor: const Color(0xFF059669),
                onTap: onTapOnline,
              ),
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        Row(
          children: [
            Expanded(
              child: _SolidKpiTile(
                label: 'Offline',
                value: fleet.offlineDevices.toString(),
                subLabel: offlineActive ? 'Needs triage' : 'None down',
                icon: Icons.portable_wifi_off_rounded,
                solidColor: offlineActive ? const Color(0xFFDC2626) : c.textMuted,
                onTap: onTapOffline,
              ),
            ),
            const SizedBox(width: AppSpace.x3),
            Expanded(
              child: _SolidKpiTile(
                label: 'Critical Alerts',
                value: fleet.criticalAlerts.toString(),
                subLabel: critActive ? 'Active alarms' : 'Clear',
                icon: Icons.warning_rounded,
                solidColor: critActive ? const Color(0xFFD97706) : c.textMuted,
                onTap: onTapCritical,
              ),
            ),
          ],
        ),
      ],
    );
  }
}

class _SolidKpiTile extends StatelessWidget {
  const _SolidKpiTile({
    required this.label,
    required this.value,
    required this.icon,
    required this.solidColor,
    required this.onTap,
    this.subLabel,
  });

  final String label;
  final String value;
  final String? subLabel;
  final IconData icon;
  final Color solidColor;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    return Material(
      color: c.bgSurface,
      shape: RoundedRectangleBorder(
        borderRadius: AppRadius.lgAll,
        side: BorderSide(color: c.border),
      ),
      elevation: c.isDark ? 0 : 1,
      shadowColor: Colors.black.withValues(alpha: 0.06),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x3),
          child: Row(
            children: [
              // Solid crisp icon tile matching OrbiNMS brand palette
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: solidColor,
                  borderRadius: AppRadius.mdAll,
                ),
                child: Icon(icon, size: 22, color: Colors.white),
              ),
              const SizedBox(width: AppSpace.x3),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      label,
                      style: text.labelMedium?.copyWith(color: c.textSecondary),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    Text(
                      value,
                      style: AppText.tabular(
                        (text.headlineSmall ?? const TextStyle()).copyWith(
                          color: c.textPrimary,
                          fontWeight: FontWeight.w800,
                          height: 1.15,
                        ),
                      ),
                    ),
                    if (subLabel != null)
                      Text(
                        subLabel!,
                        style: text.bodySmall?.copyWith(
                          color: c.textMuted,
                          fontSize: 11,
                        ),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _QuickActionItem {
  const _QuickActionItem({
    required this.label,
    required this.icon,
    this.iconWidget,
    required this.color,
    required this.onTap,
  });

  final String label;
  final IconData icon;
  final Widget? iconWidget;
  final Color color;
  final VoidCallback onTap;
}

class _QuickActionsGrid extends StatelessWidget {
  const _QuickActionsGrid({required this.actions});
  final List<_QuickActionItem> actions;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    return GridView.builder(
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
        crossAxisCount: 4,
        mainAxisSpacing: AppSpace.x2,
        crossAxisSpacing: AppSpace.x2,
        childAspectRatio: 0.92,
      ),
      itemCount: actions.length,
      itemBuilder: (context, idx) {
        final a = actions[idx];
        return Material(
          color: c.bgSurface,
          shape: RoundedRectangleBorder(
            borderRadius: AppRadius.lgAll,
            side: BorderSide(color: c.border),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: a.onTap,
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Container(
                  width: 38,
                  height: 38,
                  decoration: BoxDecoration(
                    color: a.color.withValues(alpha: c.isDark ? 0.22 : 0.12),
                    borderRadius: AppRadius.mdAll,
                  ),
                  child: a.iconWidget != null
                      ? Center(child: a.iconWidget!)
                      : Icon(a.icon, size: 20, color: a.color),
                ),
                const SizedBox(height: 6),
                Text(
                  a.label,
                  style: text.labelMedium?.copyWith(
                    color: c.textPrimary,
                    fontSize: 12,
                  ),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _OpticalHealthCard extends StatelessWidget {
  const _OpticalHealthCard({
    required this.optical,
    required this.onTapCritical,
  });

  final PulseOpticalFleet optical;
  final VoidCallback onTapCritical;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    return StatusCard(
      onTap: optical.critical > 0 ? onTapCritical : null,
      padding: const EdgeInsets.all(AppSpace.x4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  'Optical Health',
                  style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: c.bgSubtle,
                  borderRadius: AppRadius.pill,
                ),
                child: Text(
                  Formatters.pluralize(optical.total, 'ONU'),
                  style: AppText.mono(context, size: 12, weight: FontWeight.w700, color: c.textPrimary),
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          // Fixed thick multi-segment bar (always visible!)
          ProportionalBar(
            height: 12,
            segments: [
              ProportionalSegment(count: optical.optimal, color: const Color(0xFF059669), label: 'Optimal'),
              ProportionalSegment(count: optical.marginal, color: const Color(0xFFD97706), label: 'Marginal'),
              ProportionalSegment(count: optical.critical, color: const Color(0xFFDC2626), label: 'Critical'),
              ProportionalSegment(count: optical.noddm, color: c.borderStrong, label: 'No DDM'),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          Row(
            children: [
              SizedBox(
                width: 82,
                height: 82,
                child: CustomPaint(
                  painter: _OpticalDonutPainter(
                    optimal: optical.optimal,
                    marginal: optical.marginal,
                    critical: optical.critical,
                    noddm: optical.noddm,
                    noddmColor: c.borderStrong,
                  ),
                  child: Center(
                    child: Text(
                      '${optical.pct(optical.optimal).round()}%\nOK',
                      textAlign: TextAlign.center,
                      style: AppText.mono(context, size: 11, weight: FontWeight.w700, color: c.textPrimary),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: AppSpace.x4),
              Expanded(
                child: Column(
                  children: [
                    _OpticalRow(
                      label: 'Optimal',
                      count: optical.optimal,
                      pct: optical.pct(optical.optimal),
                      color: const Color(0xFF059669),
                    ),
                    const SizedBox(height: 6),
                    _OpticalRow(
                      label: 'Marginal',
                      count: optical.marginal,
                      pct: optical.pct(optical.marginal),
                      color: const Color(0xFFD97706),
                    ),
                    const SizedBox(height: 6),
                    _OpticalRow(
                      label: 'Critical',
                      count: optical.critical,
                      pct: optical.pct(optical.critical),
                      color: const Color(0xFFDC2626),
                    ),
                    const SizedBox(height: 6),
                    _OpticalRow(
                      label: 'No DDM',
                      count: optical.noddm,
                      pct: optical.pct(optical.noddm),
                      color: c.textMuted,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _OpticalRow extends StatelessWidget {
  const _OpticalRow({
    required this.label,
    required this.count,
    required this.pct,
    required this.color,
  });

  final String label;
  final int count;
  final double pct;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Row(
      children: [
        Container(
          width: 9,
          height: 9,
          decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(3)),
        ),
        const SizedBox(width: 8),
        Expanded(child: Text(label, style: text.bodySmall?.copyWith(color: context.orbi.textPrimary))),
        Text(
          '$count',
          style: AppText.mono(context, size: 12, weight: FontWeight.w700, color: context.orbi.textPrimary),
        ),
        const SizedBox(width: 8),
        SizedBox(
          width: 34,
          child: Text(
            '${pct.round()}%',
            textAlign: TextAlign.end,
            style: AppText.mono(context, size: 12, color: color),
          ),
        ),
      ],
    );
  }
}

class _OpticalDonutPainter extends CustomPainter {
  const _OpticalDonutPainter({
    required this.optimal,
    required this.marginal,
    required this.critical,
    required this.noddm,
    required this.noddmColor,
  });

  final int optimal;
  final int marginal;
  final int critical;
  final int noddm;
  final Color noddmColor;

  @override
  void paint(Canvas canvas, Size size) {
    final total = optimal + marginal + critical + noddm;
    if (total <= 0) return;

    const stroke = 11.0;
    final center = Offset(size.width / 2, size.height / 2);
    final radius = (math.min(size.width, size.height) - stroke) / 2;
    final rect = Rect.fromCircle(center: center, radius: radius);

    var start = -math.pi / 2;
    final parts = <(int, Color)>[
      (optimal, const Color(0xFF059669)),
      (marginal, const Color(0xFFD97706)),
      (critical, const Color(0xFFDC2626)),
      (noddm, noddmColor),
    ];

    for (final (count, color) in parts) {
      if (count <= 0) continue;
      final sweep = (count / total) * 2 * math.pi;
      final paint = Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = stroke
        ..strokeCap = StrokeCap.butt;
      canvas.drawArc(rect, start, math.max(0.02, sweep - 0.04), false, paint);
      start += sweep;
    }
  }

  @override
  bool shouldRepaint(covariant _OpticalDonutPainter old) =>
      old.optimal != optimal ||
      old.marginal != marginal ||
      old.critical != critical ||
      old.noddm != noddm;
}

class _RingGaugePainter extends CustomPainter {
  const _RingGaugePainter({
    required this.fraction,
    required this.trackColor,
    required this.arcColor,
    this.stroke = 8.0,
  });

  final double fraction;
  final Color trackColor;
  final Color arcColor;
  final double stroke;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height / 2);
    final radius = (math.min(size.width, size.height) - stroke) / 2;
    final rect = Rect.fromCircle(center: center, radius: radius);

    final trackPaint = Paint()
      ..color = trackColor
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round;

    final arcPaint = Paint()
      ..color = arcColor
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round;

    canvas.drawCircle(center, radius, trackPaint);
    if (fraction > 0) {
      canvas.drawArc(rect, -math.pi / 2, 2 * math.pi * fraction.clamp(0.0, 1.0), false, arcPaint);
    }
  }

  @override
  bool shouldRepaint(covariant _RingGaugePainter old) =>
      old.fraction != fraction ||
      old.trackColor != trackColor ||
      old.arcColor != arcColor;
}

/// Cleans repeated IP suffixes like `OLT '103.153.166.3' (103.153.166.3)` -> `OLT 103.153.166.3`.
String _cleanAlertTitle(String raw) {
  final stripped = raw.replaceAll("'", '');
  final dupIp = RegExp(r'(\d{1,3}(?:\.\d{1,3}){3})\s*\(\1\)');
  return stripped.replaceAllMapped(dupIp, (m) => m.group(1)!).trim();
}

class _AttentionGroupRow extends StatelessWidget {
  const _AttentionGroupRow({
    required this.group,
    required this.onAck,
    required this.onOpen,
  });

  final PulseAlertGroup group;
  final VoidCallback onAck;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final tone = StatusPill.toneFromStatus(group.severity);
    final stripeColor = tone == OrbiTone.err
        ? const Color(0xFFDC2626)
        : (tone == OrbiTone.warn ? const Color(0xFFD97706) : const Color(0xFF6D28D9));
    final cleanSource = group.source.toLowerCase() == 'system' ? '' : group.source;
    final metaParts = <String>[
      if (cleanSource.isNotEmpty) cleanSource,
      if (group.startedAt != null) Formatters.relativeTime(group.startedAt),
    ];

    return Dismissible(
      key: ValueKey<String>('pulse_grp_${group.groupKey}'),
      direction: DismissDirection.startToEnd,
      background: Container(
        alignment: Alignment.centerLeft,
        padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4),
        decoration: BoxDecoration(
          color: c.okSoft,
          borderRadius: AppRadius.lgAll,
          border: Border.all(color: c.okBorder),
        ),
        child: Row(
          children: [
            Icon(Icons.done_all_rounded, color: c.okText),
            const SizedBox(width: AppSpace.x2),
            Text('Acknowledge', style: text.labelLarge?.copyWith(color: c.okText)),
          ],
        ),
      ),
      onDismissed: (_) => onAck(),
      child: Material(
        color: c.bgSurface,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.lgAll,
          side: BorderSide(color: c.border),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onOpen,
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 4, color: stripeColor),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x3, AppSpace.x2, AppSpace.x3),
                    child: Row(
                      children: [
                        Container(
                          width: 36,
                          height: 36,
                          decoration: BoxDecoration(
                            color: stripeColor.withValues(alpha: c.isDark ? 0.22 : 0.12),
                            borderRadius: AppRadius.mdAll,
                          ),
                          child: Icon(
                            group.isMassOutage ? Icons.hub_outlined : Icons.warning_amber_rounded,
                            size: 18,
                            color: stripeColor,
                          ),
                        ),
                        const SizedBox(width: AppSpace.x3),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              Text(
                                _cleanAlertTitle(group.displayTitle),
                                style: text.bodyMedium?.copyWith(
                                  color: c.textPrimary,
                                  fontWeight: FontWeight.w600,
                                ),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                              if (metaParts.isNotEmpty)
                                Text(
                                  metaParts.join('  |  '),
                                  style: text.bodySmall,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                ),
                            ],
                          ),
                        ),
                        const SizedBox(width: AppSpace.x1),
                        TextButton(
                          onPressed: onAck,
                          style: TextButton.styleFrom(
                            backgroundColor: c.accentSoft,
                            minimumSize: const Size(52, 36),
                            padding: const EdgeInsets.symmetric(horizontal: 10),
                            shape: RoundedRectangleBorder(borderRadius: AppRadius.mdAll),
                          ),
                          child: Text(
                            group.count > 1 ? 'Ack (${group.unackedCount})' : 'Ack',
                            style: text.labelMedium?.copyWith(color: c.accentText),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _AttentionNodeRow extends StatelessWidget {
  const _AttentionNodeRow({required this.node, required this.onTap});

  final PulseAttentionNode node;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final tone = StatusPill.toneFromStatus(node.status);

    return StatusCard(
      onTap: onTap,
      padding: const EdgeInsets.symmetric(horizontal: AppSpace.x3, vertical: AppSpace.x3),
      child: Row(
        children: [
          CategoryIconTile(icon: _iconForCategory(node.category)),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  node.name,
                  style: text.bodyLarge,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
                Text(
                  [
                    if (node.ipAddress.isNotEmpty) node.ipAddress,
                    if (node.site.isNotEmpty) node.site,
                  ].join(' - '),
                  style: text.bodySmall,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ],
            ),
          ),
          const SizedBox(width: AppSpace.x2),
          StatusPill(
            label: node.formatDurationDown(),
            tone: tone,
            compact: true,
          ),
          const SizedBox(width: 2),
          Icon(Icons.chevron_right_rounded, color: c.textMuted, size: 18),
        ],
      ),
    );
  }

  static IconData _iconForCategory(String cat) {
    final v = cat.toLowerCase();
    if (v.contains('olt')) return Icons.router_rounded;
    if (v.contains('switch')) return Icons.settings_ethernet_rounded;
    if (v.contains('fire')) return Icons.shield_outlined;
    if (v.contains('ups') || v.contains('power')) return Icons.battery_alert_outlined;
    if (v.contains('wire') || v.contains('ap')) return Icons.wifi_rounded;
    if (v.contains('serv')) return Icons.dns_outlined;
    return Icons.device_hub_outlined;
  }
}

class _PinnedWatchCard extends StatelessWidget {
  const _PinnedWatchCard({
    required this.pin,
    required this.attentionMatch,
    required this.onTap,
    required this.onUnpin,
  });

  final PinnedWatchItem pin;
  final PulseAttentionNode? attentionMatch;
  final VoidCallback onTap;
  final VoidCallback onUnpin;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final isIssue = attentionMatch != null;

    return StatusCard(
      onTap: onTap,
      padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x1, AppSpace.x2),
      child: Row(
        children: [
          StatusDot(
            tone: isIssue ? StatusPill.toneFromStatus(attentionMatch!.status) : OrbiTone.ok,
            semanticLabel: isIssue ? attentionMatch!.status : 'Healthy',
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(pin.name, style: text.bodyLarge, maxLines: 1, overflow: TextOverflow.ellipsis),
                Text(
                  isIssue ? attentionMatch!.formatDurationDown() : (pin.subtitle.isNotEmpty ? pin.subtitle : 'Healthy'),
                  style: text.bodySmall?.copyWith(color: isIssue ? c.errText : c.textMuted),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ],
            ),
          ),
          IconButton(
            tooltip: 'Unpin from Pulse',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: Icon(Icons.push_pin_rounded, size: 18, color: c.textMuted),
            onPressed: onUnpin,
          ),
        ],
      ),
    );
  }
}
