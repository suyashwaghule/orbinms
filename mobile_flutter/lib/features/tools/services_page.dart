import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'tools_repository.dart';

class ServicesPage extends ConsumerStatefulWidget {
  const ServicesPage({super.key});

  @override
  ConsumerState<ServicesPage> createState() => _ServicesPageState();
}

class _ServicesPageState extends ConsumerState<ServicesPage> {
  List<ServiceProbeItem> _items = const <ServiceProbeItem>[];
  String _filter = 'ALL';
  bool _loading = true;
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
      final list = await ref.read(toolsRepositoryProvider).fetchServices();
      if (mounted) {
        setState(() {
          _items = list;
          _loading = false;
        });
      }
    } on AppFailure catch (e) {
      if (mounted) {
        setState(() {
          _failure = e;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _failure = const UnknownFailure(message: 'Unable to load external services.');
          _loading = false;
        });
      }
    }
  }

  void _openDetail(ServiceProbeItem svc) {
    AppBottomSheet.show<void>(
      context: context,
      title: svc.name,
      subtitle: svc.target,
      child: _ServiceDetailBody(
        item: svc,
        onProbed: _load,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final filtered = _filter == 'ALL'
        ? _items
        : _items.where((s) => s.probeType == _filter).toList();

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(title: const Text('External Services')),
      body: Column(
        children: [
          AppFilterChips<String>(
            selected: _filter,
            onSelected: (v) => setState(() => _filter = v),
            items: [
              AppChipItem(value: 'ALL', label: 'All', count: _items.length),
              const AppChipItem(value: 'HTTP', label: 'HTTP'),
              const AppChipItem(value: 'DNS', label: 'DNS'),
              const AppChipItem(value: 'TLS', label: 'TLS'),
              const AppChipItem(value: 'TCP', label: 'TCP'),
            ],
          ),
          Expanded(
            child: RefreshIndicator(
              color: c.accentFill,
              onRefresh: _load,
              child: _loading
                  ? ListView(
                      padding: const EdgeInsets.all(AppSpace.x4),
                      children: const [SkeletonCardList(count: 4)],
                    )
                  : _failure != null
                      ? ListView(
                          children: [
                            const SizedBox(height: 48),
                            ErrorState(message: _failure!.message, onRetry: _load),
                          ],
                        )
                      : filtered.isEmpty
                          ? ListView(
                              children: const [
                                SizedBox(height: 48),
                                EmptyState(
                                  icon: Icons.http_rounded,
                                  title: 'No service probes',
                                  message: 'No external probes match this filter.',
                                ),
                              ],
                            )
                          : ListView.separated(
                              padding: const EdgeInsets.all(AppSpace.x4),
                              itemCount: filtered.length,
                              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
                              itemBuilder: (context, idx) {
                                final s = filtered[idx];
                                final latency = s.latencyMs != null
                                    ? '${s.latencyMs!.toStringAsFixed(0)} ms'
                                    : '--';
                                final tlsExpiring = s.tlsDaysRemaining != null &&
                                    s.tlsDaysRemaining! > 0 &&
                                    s.tlsDaysRemaining! <= 14;

                                return StatusCard(
                                  onTap: () => _openDetail(s),
                                  padding: const EdgeInsets.all(AppSpace.x3),
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.stretch,
                                    children: [
                                      Row(
                                        children: [
                                          Expanded(
                                            child: Text(
                                              s.name,
                                              style: text.bodyLarge,
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                            ),
                                          ),
                                          const SizedBox(width: AppSpace.x2),
                                          StatusPill(
                                            label: s.isUp ? 'UP' : s.status,
                                            tone: s.isUp ? OrbiTone.ok : OrbiTone.err,
                                            compact: true,
                                          ),
                                        ],
                                      ),
                                      const SizedBox(height: 4),
                                      Text(
                                        s.target,
                                        style: AppText.mono(context, size: 12, color: c.textMuted),
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                      const SizedBox(height: AppSpace.x2),
                                      Wrap(
                                        spacing: AppSpace.x2,
                                        runSpacing: AppSpace.x1,
                                        crossAxisAlignment: WrapCrossAlignment.center,
                                        children: [
                                          StatusPill(label: s.probeType, tone: OrbiTone.neutral, compact: true),
                                          if (s.httpCode != null)
                                            StatusPill(
                                              label: 'HTTP ${s.httpCode}',
                                              tone: (s.httpCode! >= 200 && s.httpCode! < 400)
                                                  ? OrbiTone.ok
                                                  : OrbiTone.err,
                                              compact: true,
                                            ),
                                          Text(
                                            latency,
                                            style: AppText.mono(context, size: 12, color: c.textSecondary),
                                          ),
                                          if (s.isTlsExpired)
                                            const StatusPill(label: 'Expired', tone: OrbiTone.err, compact: true)
                                          else if (tlsExpiring)
                                            StatusPill(
                                              label: 'TLS ${s.tlsDaysRemaining}d',
                                              tone: OrbiTone.warn,
                                              compact: true,
                                            )
                                          else if (s.tlsDaysRemaining != null)
                                            Text(
                                              'TLS ${s.tlsDaysRemaining}d',
                                              style: text.bodySmall,
                                            ),
                                        ],
                                      ),
                                    ],
                                  ),
                                );
                              },
                            ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ServiceDetailBody extends ConsumerStatefulWidget {
  const _ServiceDetailBody({required this.item, required this.onProbed});
  final ServiceProbeItem item;
  final Future<void> Function() onProbed;

  @override
  ConsumerState<_ServiceDetailBody> createState() => _ServiceDetailBodyState();
}

class _ServiceDetailBodyState extends ConsumerState<_ServiceDetailBody> {
  bool _probing = false;

  Future<void> _probe() async {
    setState(() => _probing = true);
    try {
      await ref.read(toolsRepositoryProvider).pingService(widget.item.id);
      if (!mounted) return;
      AppSnack.showSuccess(context, 'Live probe completed for ${widget.item.name}');
      unawaited(widget.onProbed());
      Navigator.of(context).maybePop();
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Probe failed.');
    } finally {
      if (mounted) setState(() => _probing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.item;
    final text = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        MetricStrip(
          items: [
            MetricStripItem(label: 'Status', value: s.isUp ? 'UP' : s.status),
            MetricStripItem(
              label: 'Latency',
              value: s.latencyMs != null ? '${s.latencyMs!.toStringAsFixed(0)} ms' : '--',
            ),
            MetricStripItem(
              label: 'Uptime',
              value: s.uptimePct != null ? '${s.uptimePct!.toStringAsFixed(1)}%' : '--',
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('Probe Type', style: text.bodySmall),
            Text(s.probeType, style: text.bodyMedium),
          ],
        ),
        if (s.httpCode != null) ...[
          const SizedBox(height: AppSpace.x2),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('HTTP Status', style: text.bodySmall),
              Text('${s.httpCode}', style: AppText.mono(context, size: 13)),
            ],
          ),
        ],
        if (s.tlsDaysRemaining != null) ...[
          const SizedBox(height: AppSpace.x2),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('TLS Certificate', style: text.bodySmall),
              s.isTlsExpired
                  ? const StatusPill(label: 'Expired', tone: OrbiTone.err, compact: true)
                  : Text('${s.tlsDaysRemaining} days left', style: text.bodyMedium),
            ],
          ),
        ],
        const SizedBox(height: AppSpace.x4),
        AppButton(
          label: 'Run Probe Now',
          icon: Icons.bolt_rounded,
          loading: _probing,
          expand: true,
          onPressed: _probing ? null : _probe,
        ),
      ],
    );
  }
}
