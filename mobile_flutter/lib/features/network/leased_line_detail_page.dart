import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import 'network_models.dart';
import 'network_repository.dart';

/// Dedicated Leased Line Circuit detail screen with live Ping Circuit & carrier dialer.
class LeasedLineDetailPage extends ConsumerStatefulWidget {
  const LeasedLineDetailPage({super.key, required this.lineId});
  final int lineId;

  @override
  ConsumerState<LeasedLineDetailPage> createState() => _LeasedLineDetailPageState();
}

class _LeasedLineDetailPageState extends ConsumerState<LeasedLineDetailPage> {
  LeasedLineItem? _line;
  bool _loading = true;
  bool _pinging = false;
  AppFailure? _failure;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final item = await ref.read(networkRepositoryProvider).fetchCircuitDetail(widget.lineId);
      if (!mounted) return;
      setState(() {
        _line = item;
        _loading = false;
      });
    } on AppFailure catch (e) {
      if (!mounted) return;
      setState(() {
        _failure = e;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _failure = const UnknownFailure(message: 'Unable to load circuit details.');
        _loading = false;
      });
    }
  }

  Future<void> _pingCircuit() async {
    setState(() => _pinging = true);
    try {
      final updated = await ref.read(networkRepositoryProvider).pollCircuit(widget.lineId);
      if (!mounted) return;
      setState(() {
        if (updated != null) _line = updated;
        _pinging = false;
      });
      AppSnack.showSuccess(
        context,
        'Circuit ${updated?.status ?? 'polled'} (${updated?.honestLatency ?? Formatters.missing})',
      );
    } on AppFailure catch (e) {
      if (!mounted) return;
      setState(() => _pinging = false);
      AppSnack.showError(context, e.message);
    } catch (_) {
      if (!mounted) return;
      setState(() => _pinging = false);
      AppSnack.showError(context, 'Ping failed.');
    }
  }

  Future<void> _dialSupport(String phone) async {
    final uri = Uri(scheme: 'tel', path: phone.trim());
    if (await canLaunchUrl(uri)) {
      await launchUrl(uri);
    } else if (mounted) {
      AppSnack.showError(context, 'Cannot open dialer on this device.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final line = _line;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(title: Text(line?.name ?? 'Circuit #${widget.lineId}')),
      body: _loading
          ? const Padding(
              padding: EdgeInsets.all(AppSpace.x4),
              child: SkeletonCardList(count: 3),
            )
          : _failure != null
              ? ErrorState(
                  message: _failure!.message,
                  technicalDetail: _failure!.technicalDetail,
                  onRetry: () => unawaited(_load()),
                )
              : line == null
                  ? const EmptyState(
                      icon: Icons.cable_rounded,
                      title: 'Circuit not found',
                      message: 'This leased line may have been removed.',
                    )
                  : ListView(
                      padding: const EdgeInsets.all(AppSpace.x4),
                      children: [
                        StatusCard(
                          tone: line.isOnline ? OrbiTone.ok : OrbiTone.err,
                          padding: const EdgeInsets.all(AppSpace.x4),
                          child: Row(
                            children: [
                              const CategoryIconTile(icon: Icons.cable_rounded),
                              const SizedBox(width: AppSpace.x3),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(line.name, style: text.titleMedium),
                                    Text(
                                      '${line.provider} - ${line.customerName}',
                                      style: text.bodyMedium?.copyWith(color: c.textSecondary),
                                    ),
                                  ],
                                ),
                              ),
                              StatusPill(
                                label: line.status,
                                tone: line.isOnline ? OrbiTone.ok : OrbiTone.err,
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpace.x3),
                        MetricStrip(
                          items: [
                            MetricStripItem(
                              label: 'SLA',
                              value: line.slaPct != null
                                  ? '${line.slaPct!.toStringAsFixed(2)}%'
                                  : Formatters.missing,
                              tone: (line.slaPct ?? 100) >= 99.0 ? OrbiTone.ok : OrbiTone.warn,
                            ),
                            MetricStripItem(label: 'Latency', value: line.honestLatency),
                            MetricStripItem(
                              label: 'Loss',
                              value: Formatters.percent(line.packetLossPct),
                              tone: (line.packetLossPct ?? 0) > 1 ? OrbiTone.err : OrbiTone.neutral,
                            ),
                            MetricStripItem(
                              label: 'BW',
                              value: Formatters.linkSpeedMbps(line.bandwidthMbps),
                            ),
                          ],
                        ),
                        if (line.slaPct != null) ...[
                          const SizedBox(height: AppSpace.x3),
                          StatusCard(
                            padding: const EdgeInsets.all(AppSpace.x4),
                            child: ThresholdBar(
                              label: 'SLA Compliance',
                              valueText: '${line.slaPct!.toStringAsFixed(2)}%',
                              fraction: (line.slaPct! / 100).clamp(0.0, 1.0),
                              tone: line.slaPct! >= 99.0 ? OrbiTone.ok : OrbiTone.warn,
                              height: 8,
                            ),
                          ),
                        ],
                        const SizedBox(height: AppSpace.x3),
                        StatusCard(
                          padding: const EdgeInsets.all(AppSpace.x4),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('Circuit Path', style: text.titleMedium),
                              const SizedBox(height: AppSpace.x3),
                              _PathLine(label: 'A-End', value: line.endpointA, text: text, c: c),
                              const SizedBox(height: AppSpace.x2),
                              _PathLine(label: 'B-End', value: line.endpointB, text: text, c: c),
                              Divider(color: c.border, height: AppSpace.x5),
                              CopyableValue(label: 'Circuit ID', value: line.circuitId),
                              if (line.ipAddress.isNotEmpty)
                                CopyableValue(label: 'CPE IP', value: line.ipAddress),
                              if (line.portName.isNotEmpty)
                                CopyableValue(label: 'Port', value: line.portName),
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpace.x4),
                        Row(
                          children: [
                            Expanded(
                              child: AppButton(
                                label: 'Ping Circuit',
                                icon: Icons.network_ping_rounded,
                                loading: _pinging,
                                onPressed: _pinging ? null : _pingCircuit,
                              ),
                            ),
                            if (line.supportPhone != null && line.supportPhone!.isNotEmpty) ...[
                              const SizedBox(width: AppSpace.x3),
                              Expanded(
                                child: AppButton(
                                  label: 'Call Carrier',
                                  icon: Icons.call_outlined,
                                  variant: AppButtonVariant.secondary,
                                  onPressed: () => unawaited(_dialSupport(line.supportPhone!)),
                                ),
                              ),
                            ],
                          ],
                        ),
                      ],
                    ),
    );
  }
}

class _PathLine extends StatelessWidget {
  const _PathLine({
    required this.label,
    required this.value,
    required this.text,
    required this.c,
  });

  final String label;
  final String value;
  final TextTheme text;
  final OrbiColors c;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(width: 60, child: Text(label, style: text.labelMedium)),
        Expanded(
          child: Text(
            value.isNotEmpty ? value : Formatters.missing,
            style: text.bodyMedium?.copyWith(color: c.textPrimary),
          ),
        ),
      ],
    );
  }
}
