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

  String _firstName(String? displayName) {
    final trimmed = (displayName ?? '').trim();
    if (trimmed.isEmpty) return '';
    return trimmed.split(RegExp(r'\s+')).first;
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

    final firstName = _firstName(user?.displayName);

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        titleSpacing: AppSpace.x4,
        title: Row(
          children: [
            Container(
              width: 30,
              height: 30,
              decoration: BoxDecoration(
                color: c.accentSoft,
                borderRadius: AppRadius.smAll,
                border: Border.all(color: c.accentBorder),
              ),
              clipBehavior: Clip.antiAlias,
              child: Image.asset(
                'assets/branding/orbinms-icon.png',
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => Icon(
                  Icons.hub_outlined,
                  size: 18,
                  color: c.accentText,
                ),
              ),
            ),
            const SizedBox(width: AppSpace.x2),
            Flexible(
              child: RichText(
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                text: TextSpan(
                  style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700),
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
        child: _buildBody(context, ref, state, text, c, firstName),
      ),
    );
  }

  Widget _buildBody(
    BuildContext context,
    WidgetRef ref,
    PulseState state,
    TextTheme text,
    OrbiColors c,
    String firstName,
  ) {
    // First cold boot without cache -> shaped skeleton layout
    if (state.loading && state.snapshot == null) {
      return ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: const [
          SkeletonShimmer(height: 96, borderRadius: BorderRadius.all(Radius.circular(16))),
          SizedBox(height: AppSpace.x3),
          Row(
            children: [
              Expanded(child: SkeletonShimmer(height: 88, borderRadius: BorderRadius.all(Radius.circular(16)))),
              SizedBox(width: AppSpace.x3),
              Expanded(child: SkeletonShimmer(height: 88, borderRadius: BorderRadius.all(Radius.circular(16)))),
            ],
          ),
          SizedBox(height: AppSpace.x3),
          SkeletonShimmer(height: 112, borderRadius: BorderRadius.all(Radius.circular(16))),
          SizedBox(height: AppSpace.x4),
          SkeletonCardList(count: 2),
        ],
      );
    }

    // Hard error with zero cache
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
        // Overview header (zero emojis)
        Padding(
          padding: const EdgeInsets.only(bottom: AppSpace.x3),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (firstName.isNotEmpty)
                Text(
                  'Welcome back, $firstName',
                  style: text.bodySmall?.copyWith(color: c.textSecondary),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              Text('Network Overview', style: text.headlineSmall),
            ],
          ),
        ),

        // 1. Empty-fleet onboarding card
        if (fleet.isEmpty) ...[
          StatusCard(
            tone: OrbiTone.accent,
            padding: const EdgeInsets.all(AppSpace.x5),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Ready to monitor your network', style: text.titleMedium),
                const SizedBox(height: AppSpace.x1),
                Text(
                  'Run Auto-Discovery or add your first OLT from Tools to see live telemetry here.',
                  style: text.bodyMedium?.copyWith(color: c.textSecondary),
                ),
                const SizedBox(height: AppSpace.x4),
                AppButton(
                  label: 'Open Tools',
                  icon: Icons.radar_rounded,
                  onPressed: () => context.go(AppRoutes.tools),
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),
        ] else ...[
          // 1. Incident-First Status Hero (above the fold on 360x740)
          _StatusHeroCard(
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

          // 2. Crisp 2x2 Soft-Tinted KPI Card Grid
          _KpiGrid2x2(
            fleet: fleet,
            onTapTotal: () => context.go(AppRoutes.network),
            onTapOnline: () => context.go('${AppRoutes.network}?filter=online'),
            onTapOffline: () => context.go('${AppRoutes.network}?filter=offline'),
            onTapCritical: () => context.go('${AppRoutes.alerts}?severity=critical'),
          ),
          const SizedBox(height: AppSpace.x3),

          // 3. Honest Network Availability Card with Circular Ring Gauge
          _AvailabilityRingCard(
            fleet: fleet,
            onTapDegraded: () => context.go('${AppRoutes.network}?filter=degraded'),
          ),
          const SizedBox(height: AppSpace.x4),
        ],

        // 4. Needs Attention / Recent Alerts Queue
        if (snap.alertGroups.isNotEmpty || snap.attentionNodes.isNotEmpty) ...[
          Row(
            children: [
              Expanded(child: Text('Needs Attention', style: text.titleMedium)),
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

        // 5. Pinned Watchlist / Favorites
        if (state.pins.isNotEmpty) ...[
          Text('Pinned Watchlist', style: text.titleMedium),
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

        // 6. Single Optical Fleet Card
        if (snap.opticalFleet.total > 0) ...[
          _OpticalFleetCard(
            optical: snap.opticalFleet,
            onTapCritical: () => context.go('${AppRoutes.network}?filter=critical_rx'),
          ),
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
                Expanded(
                  child: Text(
                    'Quiet 24h',
                    style: text.bodyLarge,
                  ),
                ),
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
                      child: Text('24h Alert Activity', style: text.titleMedium),
                    ),
                    Text(
                      Formatters.pluralize(snap.totalAlerts24h, 'event'),
                      style: AppText.mono(context, size: 12, color: c.textMuted),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpace.x3),
                SeverityStackedBarChart(
                  buckets: snap.alertBuckets24h,
                  height: 160,
                  onBarTap: (_) => context.go(AppRoutes.alerts),
                ),
              ],
            ),
          ),
      ],
    );
  }

  (String, OrbiTone, IconData) _buildSyncBadge(ConnectivitySnapshot net, PulseState state) {
    if (net.isOffline) {
      return ('Offline', OrbiTone.warn, Icons.cloud_off_rounded);
    }
    if (state.isStale && state.snapshot != null) {
      final rel = Formatters.relativeTime(state.snapshot!.syncedAt);
      return ('Stale $rel', OrbiTone.warn, Icons.schedule_rounded);
    }
    if (state.refreshing) {
      return ('Syncing', OrbiTone.info, Icons.sync_rounded);
    }
    return ('Live', OrbiTone.ok, Icons.circle);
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
    final total = fleet.totalDevices;
    final onlinePct = total > 0 ? '${((fleet.onlineDevices / total) * 100).toStringAsFixed(1)}%' : null;
    final offlinePct = total > 0 && fleet.offlineDevices > 0
        ? '${((fleet.offlineDevices / total) * 100).toStringAsFixed(1)}%'
        : null;

    return Column(
      children: [
        Row(
          children: [
            Expanded(
              child: _SoftKpiTile(
                label: 'Total Devices',
                value: fleet.totalDevices.toString(),
                icon: Icons.dns_rounded,
                bg: c.accentSoft,
                border: c.accentBorder,
                iconBg: c.bgSurface,
                accent: c.accentText,
                onTap: onTapTotal,
              ),
            ),
            const SizedBox(width: AppSpace.x3),
            Expanded(
              child: _SoftKpiTile(
                label: 'Online',
                value: fleet.onlineDevices.toString(),
                badge: onlinePct,
                icon: Icons.check_circle_outline_rounded,
                bg: c.okSoft,
                border: c.okBorder,
                iconBg: c.bgSurface,
                accent: c.okText,
                onTap: onTapOnline,
              ),
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        Row(
          children: [
            Expanded(
              child: _SoftKpiTile(
                label: 'Offline',
                value: fleet.offlineDevices.toString(),
                badge: offlinePct,
                icon: Icons.cancel_outlined,
                bg: fleet.offlineDevices > 0 ? c.errSoft : c.bgSurface,
                border: fleet.offlineDevices > 0 ? c.errBorder : c.border,
                iconBg: fleet.offlineDevices > 0 ? c.bgSurface : c.bgSubtle,
                accent: fleet.offlineDevices > 0 ? c.errText : c.textMuted,
                onTap: onTapOffline,
              ),
            ),
            const SizedBox(width: AppSpace.x3),
            Expanded(
              child: _SoftKpiTile(
                label: 'Critical',
                value: fleet.criticalAlerts.toString(),
                badge: fleet.degradedDevices > 0 ? '${fleet.degradedDevices} deg' : null,
                icon: Icons.warning_amber_rounded,
                bg: fleet.criticalAlerts > 0 ? c.warnSoft : c.bgSurface,
                border: fleet.criticalAlerts > 0 ? c.warnBorder : c.border,
                iconBg: fleet.criticalAlerts > 0 ? c.bgSurface : c.bgSubtle,
                accent: fleet.criticalAlerts > 0 ? c.warnText : c.textMuted,
                onTap: onTapCritical,
              ),
            ),
          ],
        ),
      ],
    );
  }
}

class _SoftKpiTile extends StatelessWidget {
  const _SoftKpiTile({
    required this.label,
    required this.value,
    required this.icon,
    required this.bg,
    required this.border,
    required this.iconBg,
    required this.accent,
    required this.onTap,
    this.badge,
  });

  final String label;
  final String value;
  final String? badge;
  final IconData icon;
  final Color bg;
  final Color border;
  final Color iconBg;
  final Color accent;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    return Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: AppRadius.lgAll,
        side: BorderSide(color: border),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x3),
          child: Row(
            children: [
              Container(
                width: 38,
                height: 38,
                decoration: BoxDecoration(
                  color: iconBg,
                  borderRadius: AppRadius.mdAll,
                ),
                child: Icon(icon, size: 20, color: accent),
              ),
              const SizedBox(width: AppSpace.x2),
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
                    const SizedBox(height: 2),
                    Wrap(
                      spacing: AppSpace.x1,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          value,
                          style: AppText.tabular(
                            (text.headlineSmall ?? const TextStyle()).copyWith(
                              color: c.textPrimary,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        if (badge != null)
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                            decoration: BoxDecoration(
                              color: iconBg,
                              borderRadius: AppRadius.pill,
                            ),
                            child: Text(
                              badge!,
                              style: AppText.mono(
                                context,
                                size: 12,
                                weight: FontWeight.w700,
                                color: accent,
                              ),
                            ),
                          ),
                      ],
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

class _AvailabilityRingCard extends StatelessWidget {
  const _AvailabilityRingCard({
    required this.fleet,
    required this.onTapDegraded,
  });

  final PulseFleetKpi fleet;
  final VoidCallback onTapDegraded;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final ratio = fleet.totalDevices > 0
        ? (fleet.onlineDevices / fleet.totalDevices).clamp(0.0, 1.0)
        : 0.0;
    final pctLabel = fleet.totalDevices > 0
        ? '${(ratio * 100).toStringAsFixed(1)}%'
        : '--';
    final ringColor = ratio >= 0.98
        ? c.accentFill
        : (ratio >= 0.90 ? c.warn : c.err);
    final pctTextColor = ratio >= 0.98
        ? c.accentText
        : (ratio >= 0.90 ? c.warnText : c.errText);

    return StatusCard(
      onTap: fleet.degradedDevices > 0 ? onTapDegraded : null,
      padding: const EdgeInsets.all(AppSpace.x4),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Network Availability', style: text.titleMedium),
                const SizedBox(height: AppSpace.x1),
                Text(
                  pctLabel,
                  style: AppText.tabular(
                    (text.displaySmall ?? const TextStyle()).copyWith(
                      color: pctTextColor,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(height: AppSpace.x1),
                Wrap(
                  spacing: AppSpace.x3,
                  runSpacing: AppSpace.x1,
                  children: [
                    Text(
                      '${fleet.onlineDevices}/${fleet.totalDevices} online',
                      style: text.bodySmall?.copyWith(color: c.textSecondary),
                    ),
                    if (fleet.degradedDevices > 0)
                      Text(
                        'Degraded: ${fleet.degradedDevices}',
                        style: text.bodySmall?.copyWith(color: c.warnText),
                      )
                    else
                      Text(
                        'Degraded: 0',
                        style: text.bodySmall?.copyWith(color: c.textMuted),
                      ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(width: AppSpace.x3),
          SizedBox(
            width: 82,
            height: 82,
            child: CustomPaint(
              painter: _RingGaugePainter(
                fraction: ratio,
                trackColor: c.bgSubtle,
                arcColor: ringColor,
              ),
              child: Center(
                child: Text(
                  pctLabel,
                  style: AppText.mono(
                    context,
                    size: 13,
                    weight: FontWeight.w700,
                    color: c.textPrimary,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _RingGaugePainter extends CustomPainter {
  const _RingGaugePainter({
    required this.fraction,
    required this.trackColor,
    required this.arcColor,
  });

  final double fraction;
  final Color trackColor;
  final Color arcColor;

  @override
  void paint(Canvas canvas, Size size) {
    const stroke = 9.0;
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
  bool shouldRepaint(covariant _RingGaugePainter oldDelegate) =>
      oldDelegate.fraction != fraction ||
      oldDelegate.trackColor != trackColor ||
      oldDelegate.arcColor != arcColor;
}

class _StatusHeroCard extends StatelessWidget {
  const _StatusHeroCard({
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
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    if (massOutage != null) {
      return StatusCard(
        tone: OrbiTone.err,
        padding: const EdgeInsets.all(AppSpace.x4),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.warning_rounded, size: 20, color: c.errText),
                const SizedBox(width: AppSpace.x2),
                Expanded(
                  child: Text(
                    'Mass Outage Detected',
                    style: text.labelMedium?.copyWith(color: c.errText),
                  ),
                ),
                if (massOutage!.startedAt != null)
                  Text(
                    Formatters.relativeTime(massOutage!.startedAt),
                    style: AppText.mono(context, size: 12, color: c.errText),
                  ),
              ],
            ),
            const SizedBox(height: AppSpace.x1),
            Text(
              massOutage!.displayTitle,
              style: text.titleMedium,
            ),
            const SizedBox(height: AppSpace.x3),
            Wrap(
              spacing: AppSpace.x2,
              runSpacing: AppSpace.x2,
              children: [
                if (onAckAll != null)
                  AppButton(
                    label: 'Ack All (${massOutage!.unackedCount})',
                    icon: Icons.done_all_rounded,
                    variant: AppButtonVariant.danger,
                    onPressed: onAckAll,
                  ),
                AppButton(
                  label: 'Open Affected',
                  variant: AppButtonVariant.secondary,
                  onPressed: onOpenAffected,
                ),
              ],
            ),
          ],
        ),
      );
    }

    if (fleet.offlineDevices > 0 || fleet.criticalAlerts > 0) {
      return StatusCard(
        tone: OrbiTone.err,
        padding: const EdgeInsets.all(AppSpace.x4),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.error_outline_rounded, size: 20, color: c.errText),
                const SizedBox(width: AppSpace.x2),
                Expanded(
                  child: Text(
                    '${Formatters.pluralize(fleet.offlineDevices, 'device')} offline',
                    style: text.titleMedium,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              '${Formatters.pluralize(fleet.criticalAlerts, 'critical alert')} active across ${fleet.totalDevices} monitored nodes.',
              style: text.bodyMedium?.copyWith(color: c.textSecondary),
            ),
            const SizedBox(height: AppSpace.x3),
            Wrap(
              spacing: AppSpace.x2,
              runSpacing: AppSpace.x2,
              children: [
                AppButton(
                  label: 'Review Alerts',
                  variant: AppButtonVariant.danger,
                  onPressed: onOpenAlerts,
                ),
                AppButton(
                  label: 'View Offline',
                  variant: AppButtonVariant.secondary,
                  onPressed: onOpenAffected,
                ),
              ],
            ),
          ],
        ),
      );
    }

    return StatusCard(
      tone: OrbiTone.ok,
      padding: const EdgeInsets.all(AppSpace.x4),
      child: Row(
        children: [
          Container(
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: c.okSoft,
              borderRadius: AppRadius.mdAll,
            ),
            child: Icon(Icons.check_circle_outline_rounded, color: c.okText, size: 22),
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'All ${fleet.totalDevices} devices healthy',
                  style: text.titleMedium,
                ),
                const SizedBox(height: 2),
                Text(
                  fleet.degradedDevices > 0
                      ? '${Formatters.pluralize(fleet.degradedDevices, 'degraded node')} monitoring closely.'
                      : 'No active outages or critical alarms.',
                  style: text.bodyMedium?.copyWith(color: c.textSecondary),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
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
      child: StatusCard(
        tone: tone,
        onTap: onOpen,
        padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x2, AppSpace.x2),
        child: Row(
          children: [
            CategoryIconTile(
              icon: group.isMassOutage ? Icons.hub_outlined : Icons.notifications_active_outlined,
            ),
            const SizedBox(width: AppSpace.x3),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    group.displayTitle,
                    style: text.bodyLarge,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  Text(
                    '${group.source}${group.startedAt != null ? ' - ${Formatters.relativeTime(group.startedAt)}' : ''}',
                    style: text.bodySmall,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
            TextButton(
              onPressed: onAck,
              style: TextButton.styleFrom(
                minimumSize: const Size(AppSpace.tapMin, AppSpace.tapMin),
              ),
              child: Text(
                group.count > 1 ? 'Ack (${group.unackedCount})' : 'Ack',
                style: text.labelLarge?.copyWith(color: c.accentText),
              ),
            ),
          ],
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

class _OpticalFleetCard extends StatelessWidget {
  const _OpticalFleetCard({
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
              Expanded(child: Text('Optical Fleet', style: text.titleMedium)),
              Text(
                Formatters.pluralize(optical.total, 'ONU'),
                style: AppText.mono(context, size: 12, color: c.textMuted),
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          ProportionalBar(
            height: 10,
            segments: [
              ProportionalSegment(count: optical.optimal, color: c.ok, label: 'Optimal'),
              ProportionalSegment(count: optical.marginal, color: c.warn, label: 'Marginal'),
              ProportionalSegment(count: optical.critical, color: c.err, label: 'Critical'),
              ProportionalSegment(count: optical.noddm, color: c.borderStrong, label: 'No DDM'),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          Wrap(
            spacing: AppSpace.x4,
            runSpacing: AppSpace.x1,
            children: [
              _OpticalLegend(label: 'Optimal', count: optical.optimal, pct: optical.pct(optical.optimal), color: c.okText),
              _OpticalLegend(label: 'Marginal', count: optical.marginal, pct: optical.pct(optical.marginal), color: c.warnText),
              _OpticalLegend(label: 'Critical', count: optical.critical, pct: optical.pct(optical.critical), color: c.errText),
              _OpticalLegend(label: 'No DDM', count: optical.noddm, pct: optical.pct(optical.noddm), color: c.textMuted),
            ],
          ),
        ],
      ),
    );
  }
}

class _OpticalLegend extends StatelessWidget {
  const _OpticalLegend({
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
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 7,
          height: 7,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 5),
        Text(
          '$label ',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        Text(
          '${pct.round()}%',
          style: AppText.mono(context, size: 12, weight: FontWeight.w700, color: color),
        ),
      ],
    );
  }
}
