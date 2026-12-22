import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../../core/charts/charts.dart';
import '../../core/errors/app_failure.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import '../tools/orbi_models.dart';
import 'onu_models.dart';
import 'onu_repository.dart';
import 'splice_mode_page.dart';

/// Flagship ONU Detail screen:
/// - Explicitly labeled ONU Rx vs OLT Rx + calibrated GponSignalBar + delta vs PON avg
/// - One-tap Live 3s Splice Mode (WakeLock + haptic improvement tick)
/// - Focused OpticalTrendChart (Rx + OLT Rx, + Tx toggle) & independent traffic chart
/// - Prev / Next ONU on same PON stepper + WhatsApp ticket share + Ask Orbi
class OnuDetailPage extends ConsumerStatefulWidget {
  const OnuDetailPage({super.key, required this.onuId});
  final int onuId;

  @override
  ConsumerState<OnuDetailPage> createState() => _OnuDetailPageState();
}

class _OnuDetailPageState extends ConsumerState<OnuDetailPage> {
  final CancelToken _summaryCancel = CancelToken();
  final CancelToken _opticalCancel = CancelToken();
  final CancelToken _trafficCancel = CancelToken();

  OnuDetailSummary? _onu;
  OnuOpticalHistorySeries _optical = const OnuOpticalHistorySeries();
  List<ChartPoint> _traffic = const <ChartPoint>[];
  List<OnuDowntimeItem> _downtime = const <OnuDowntimeItem>[];
  List<int> _neighbors = const <int>[];

  bool _loading = true;
  AppFailure? _failure;

  @override
  void initState() {
    super.initState();
    unawaited(_loadAll());
  }

  @override
  void dispose() {
    _summaryCancel.cancel('ONU screen closed');
    _opticalCancel.cancel('ONU screen closed');
    _trafficCancel.cancel('ONU screen closed');
    super.dispose();
  }

  Future<void> _loadAll() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    final repo = ref.read(onuRepositoryProvider);

    try {
      final summary = await repo.fetchSummary(widget.onuId, cancelToken: _summaryCancel);
      if (!mounted) return;
      setState(() {
        _onu = summary;
        _loading = false;
      });

      // Independent parallel history fetches so slow traffic never blocks optical curve!
      unawaited(
        repo.fetchOpticalHistory(widget.onuId, cancelToken: _opticalCancel).then((s) {
          if (mounted) setState(() => _optical = s);
        }).catchError((_) {}),
      );
      unawaited(
        repo.fetchTrafficHistory(widget.onuId, cancelToken: _trafficCancel).then((t) {
          if (mounted) setState(() => _traffic = t);
        }).catchError((_) {}),
      );
      unawaited(
        repo.fetchDowntime(widget.onuId).then((d) {
          if (mounted) setState(() => _downtime = d);
        }).catchError((_) {}),
      );
      if (summary.ponPortId != null) {
        unawaited(
          repo.fetchPonNeighborIds(summary.oltId, summary.ponPortId!).then((ids) {
            if (mounted) setState(() => _neighbors = ids);
          }).catchError((_) {}),
        );
      }
    } on AppFailure catch (e) {
      if (!mounted) return;
      setState(() {
        _failure = e;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _failure = const UnknownFailure(message: 'Unable to load ONU details.');
        _loading = false;
      });
    }
  }

  int? get _prevOnuId {
    final idx = _neighbors.indexOf(widget.onuId);
    return idx > 0 ? _neighbors[idx - 1] : null;
  }

  int? get _nextOnuId {
    final idx = _neighbors.indexOf(widget.onuId);
    return (idx >= 0 && idx < _neighbors.length - 1) ? _neighbors[idx + 1] : null;
  }

  void _openSpliceMode(OnuDetailSummary onu) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        fullscreenDialog: true,
        builder: (_) => SpliceModePage(onuId: widget.onuId, initial: onu),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final onu = _onu;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        title: Text(onu?.customerName ?? 'ONU #${widget.onuId}'),
        actions: [
          if (onu != null) ...[
            IconButton(
              tooltip: 'Ask Orbi about this ONU',
              constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
              icon: const OrbiMascotLogo(size: 24, showBorder: true),
              onPressed: () => unawaited(
                context.push(
                  AppRoutes.assistant,
                  extra: OrbiLaunchArgs(
                    initialContext: <String, Object?>{
                      'screen': 'onu-operations',
                      'onu_id': widget.onuId,
                      'onu_serial': onu.serialNumber,
                      'olt_id': onu.oltId,
                      'device_id': onu.oltId,
                    },
                    initialPrompt: 'Diagnose optical signal for ${onu.serialNumber}',
                  ),
                ),
              ),
            ),
            IconButton(
              tooltip: 'Share WhatsApp ticket',
              constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
              icon: const Icon(Icons.share_outlined),
              onPressed: () => unawaited(
                SharePlus.instance.share(ShareParams(text: onu.formatWhatsappTicket())),
              ),
            ),
          ],
        ],
      ),
      body: _loading
          ? const Padding(
              padding: EdgeInsets.all(AppSpace.x4),
              child: SkeletonCardList(count: 4),
            )
          : _failure != null
              ? ErrorState(
                  message: _failure!.message,
                  technicalDetail: _failure!.technicalDetail,
                  onRetry: () => unawaited(_loadAll()),
                )
              : onu == null
                  ? const EmptyState(
                      icon: Icons.settings_input_hdmi_outlined,
                      title: 'ONU not found',
                      message: 'This subscriber ONU could not be loaded.',
                    )
                  : ListView(
                      padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x2, AppSpace.x4, AppSpace.x8),
                      children: [
                        // 1. Flagship Optical Hero
                        StatusCard(
                          tone: onu.isOnline ? OrbiTone.neutral : OrbiTone.err,
                          padding: const EdgeInsets.all(AppSpace.x4),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      '${onu.oltName}${onu.ponName.isNotEmpty ? ' / ${onu.ponName}' : ''}',
                                      style: text.bodySmall?.copyWith(color: c.textSecondary),
                                    ),
                                  ),
                                  StatusPill(
                                    label: onu.status,
                                    tone: onu.isOnline ? OrbiTone.ok : OrbiTone.err,
                                    compact: true,
                                  ),
                                ],
                              ),
                              if (!onu.isOnline && onu.offlineReason.isNotEmpty) ...[
                                const SizedBox(height: AppSpace.x1),
                                Text(
                                  'Last down reason: ${onu.offlineReason}',
                                  style: text.bodyMedium?.copyWith(color: c.errText, fontWeight: FontWeight.w600),
                                ),
                              ],
                              const SizedBox(height: AppSpace.x3),
                              GponSignalBar(
                                rxDbm: onu.rxPowerDbm,
                                ponAvgDbm: onu.ponAvgRxDbm,
                                label: 'ONU Rx',
                              ),
                              if (onu.deltaVsPonLabel != null) ...[
                                const SizedBox(height: AppSpace.x2),
                                Text(
                                  onu.deltaVsPonLabel!,
                                  style: AppText.mono(
                                    context,
                                    size: 12,
                                    weight: FontWeight.w600,
                                    color: (onu.deltaVsPonDb ?? 0) < -3 ? c.warnText : c.textSecondary,
                                  ),
                                ),
                              ],
                              const SizedBox(height: AppSpace.x3),
                              MetricStrip(
                                items: [
                                  MetricStripItem(
                                    label: 'OLT Rx',
                                    value: Formatters.dbm(onu.oltRxPowerDbm, decimals: 1),
                                  ),
                                  MetricStripItem(
                                    label: 'ONU Tx',
                                    value: Formatters.dbm(onu.txPowerDbm, decimals: 1),
                                  ),
                                  MetricStripItem(
                                    label: 'Dist',
                                    value: onu.distanceM != null ? '${onu.distanceM}m' : Formatters.missing,
                                  ),
                                ],
                              ),
                              const SizedBox(height: AppSpace.x3),
                              AppButton(
                                label: 'Live Splice Mode (3s)',
                                icon: Icons.center_focus_strong_rounded,
                                expand: true,
                                onPressed: () => _openSpliceMode(onu),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpace.x3),

                        // 2. Optical Trend Chart (Rx + OLT Rx, Tx toggle)
                        StatusCard(
                          padding: const EdgeInsets.all(AppSpace.x4),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Text('Optical History', style: text.titleMedium),
                              const SizedBox(height: AppSpace.x2),
                              OpticalTrendChart(
                                rxSeries: _optical.rx,
                                oltRxSeries: _optical.oltRx,
                                txSeries: _optical.tx,
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpace.x3),

                        // 3. Independent Traffic Speed Chart
                        StatusCard(
                          padding: const EdgeInsets.all(AppSpace.x4),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Row(
                                children: [
                                  Expanded(child: Text('Traffic Speed', style: text.titleMedium)),
                                  Text(
                                    'D ${Formatters.mbps(onu.rxRateMbps)} | U ${Formatters.mbps(onu.txRateMbps)}',
                                    style: AppText.mono(context, size: 12, color: c.textMuted),
                                  ),
                                ],
                              ),
                              const SizedBox(height: AppSpace.x2),
                              MetricAreaChart(
                                series: _traffic,
                                unit: ' Mbps',
                                color: c.infoText,
                                height: 170,
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpace.x3),

                        // 4. Uncollapsed Identity, LAN & Service Card
                        StatusCard(
                          padding: const EdgeInsets.all(AppSpace.x4),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('Identity & Service', style: text.titleMedium),
                              const SizedBox(height: AppSpace.x2),
                              if (onu.serialNumber.isNotEmpty)
                                CopyableValue(label: 'Serial', value: onu.serialNumber),
                              if (onu.macAddress.isNotEmpty)
                                CopyableValue(label: 'MAC', value: onu.macAddress),
                              if (onu.routerIp.isNotEmpty)
                                CopyableValue(label: 'Router IP', value: onu.routerIp),
                              if (onu.vlanId != null)
                                CopyableValue(label: 'VLAN', value: onu.vlanId.toString()),
                              const SizedBox(height: AppSpace.x2),
                              Text(
                                'LAN: ${onu.ontLanStatus.isNotEmpty ? onu.ontLanStatus : Formatters.missing}  |  '
                                'Router: ${onu.routerStatus.isNotEmpty ? onu.routerStatus : Formatters.missing}',
                                style: text.bodySmall?.copyWith(color: c.textSecondary),
                              ),
                              if (onu.planName.isNotEmpty || onu.address.isNotEmpty) ...[
                                const SizedBox(height: 4),
                                Text(
                                  [
                                    if (onu.planName.isNotEmpty) onu.planName,
                                    if (onu.address.isNotEmpty) onu.address,
                                  ].join(' - '),
                                  style: text.bodySmall,
                                ),
                              ],
                              const SizedBox(height: AppSpace.x3),
                              AppButton(
                                label: 'Ask Orbi AI',
                                leading: const OrbiMascotLogo(size: 18),
                                variant: AppButtonVariant.ghost,
                                onPressed: () => unawaited(
                                  context.push(
                                    AppRoutes.assistant,
                                    extra: OrbiLaunchArgs(
                                      initialContext: <String, Object?>{
                                        'screen': 'onu-operations',
                                        'onu_id': widget.onuId,
                                        'onu_serial': onu.serialNumber,
                                        'olt_id': onu.oltId,
                                        'device_id': onu.oltId,
                                      },
                                      initialPrompt: 'Diagnose optical signal for ${onu.serialNumber}',
                                    ),
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpace.x3),

                        // 5. Downtime Timeline
                        if (_downtime.isNotEmpty) ...[
                          StatusCard(
                            padding: const EdgeInsets.all(AppSpace.x4),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text('Downtime Timeline', style: text.titleMedium),
                                const SizedBox(height: AppSpace.x2),
                                for (final dt in _downtime.take(6))
                                  Padding(
                                    padding: const EdgeInsets.symmetric(vertical: 6),
                                    child: Row(
                                      children: [
                                        StatusDot(
                                          tone: dt.isOngoing ? OrbiTone.err : OrbiTone.neutral,
                                          semanticLabel: dt.status,
                                        ),
                                        const SizedBox(width: AppSpace.x2),
                                        Expanded(
                                          child: Text(dt.cause, style: text.bodyMedium),
                                        ),
                                        Text(
                                          dt.isOngoing ? 'OPEN' : Formatters.uptime(dt.durationSeconds),
                                          style: AppText.mono(
                                            context,
                                            size: 12,
                                            color: dt.isOngoing ? c.errText : c.textMuted,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                              ],
                            ),
                          ),
                          const SizedBox(height: AppSpace.x3),
                        ],

                        // 6. Prev / Next ONU on PON stepper (one-handed field check!)
                        if (_neighbors.length > 1)
                          Row(
                            children: [
                              Expanded(
                                child: AppButton(
                                  label: 'Prev ONU',
                                  icon: Icons.chevron_left_rounded,
                                  variant: AppButtonVariant.secondary,
                                  onPressed: _prevOnuId == null
                                      ? null
                                      : () => context.pushReplacement('${AppRoutes.network}/onus/$_prevOnuId'),
                                ),
                              ),
                              const SizedBox(width: AppSpace.x3),
                              Expanded(
                                child: AppButton(
                                  label: 'Next ONU',
                                  icon: Icons.chevron_right_rounded,
                                  variant: AppButtonVariant.secondary,
                                  onPressed: _nextOnuId == null
                                      ? null
                                      : () => context.pushReplacement('${AppRoutes.network}/onus/$_nextOnuId'),
                                ),
                              ),
                            ],
                          ),
                      ],
                    ),
    );
  }
}
