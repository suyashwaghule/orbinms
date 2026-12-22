import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../../core/errors/app_failure.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import '../tools/orbi_models.dart';
import 'alerts_models.dart';
import 'alerts_repository.dart';

/// Dedicated Downtime Logs screen calling `/api/network/{olts,onus}/downtime-history`.
/// ZERO silent fallback to Alerts!
class DowntimePage extends ConsumerStatefulWidget {
  const DowntimePage({super.key});

  @override
  ConsumerState<DowntimePage> createState() => _DowntimePageState();
}

class _DowntimePageState extends ConsumerState<DowntimePage> {
  final TextEditingController _searchCtrl = TextEditingController();
  DowntimeScope _scope = DowntimeScope.olts;
  DowntimeRange _range = DowntimeRange.days7;
  String _statusFilter = ''; // '', 'ongoing', 'resolved'

  List<DowntimeEntry> _items = const <DowntimeEntry>[];
  bool _loading = true;
  AppFailure? _failure;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final res = await ref.read(alertsRepositoryProvider).fetchDowntime(
            scope: _scope,
            status: _statusFilter.isEmpty ? null : _statusFilter,
            search: _searchCtrl.text,
            perPage: 100,
          );
      if (!mounted) return;
      setState(() {
        _items = res.items;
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
        _failure = const UnknownFailure(message: 'Unable to load downtime logs.');
        _loading = false;
      });
    }
  }

  List<DowntimeEntry> get _rangeFiltered {
    final cutoff = DateTime.now().subtract(Duration(days: _range.days));
    return _items.where((e) {
      if (e.isOpen) return true;
      if (e.startedAt == null) return true;
      return e.startedAt!.isAfter(cutoff);
    }).toList();
  }

  double _computeSlaPercent(List<DowntimeEntry> entries) {
    final windowSec = _range.days * 86400;
    if (windowSec <= 0) return 100.0;
    final totalDown = entries.fold<int>(0, (sum, e) => sum + e.effectiveDurationSeconds());
    final raw = (1.0 - (totalDown / windowSec)) * 100.0;
    return raw.clamp(0.0, 100.0);
  }

  int _computeMttrSeconds(List<DowntimeEntry> entries) {
    final resolved = entries.where((e) => !e.isOpen && e.durationSeconds > 0).toList();
    if (resolved.isEmpty) return 0;
    final sum = resolved.fold<int>(0, (s, e) => s + e.durationSeconds);
    return sum ~/ resolved.length;
  }

  Future<void> _exportCsv(List<DowntimeEntry> entries) async {
    const header = 'Scope,Entity,Status,Started,Resolved,DurationSec,Cause';
    final csv = <String>[header, ...entries.map((e) => e.toCsvRow())].join('\n');
    await SharePlus.instance.share(ShareParams(text: csv, subject: 'OrbiNMS Downtime Logs (${_scope.label})'));
  }

  void _openDetail(DowntimeEntry entry) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    AppBottomSheet.show<void>(
      context: context,
      title: entry.entityName,
      subtitle: '${entry.scope.label} Downtime Event #${entry.id}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: AppSpace.x2,
            children: [
              StatusPill(
                label: entry.isOpen ? 'OPEN' : 'RESOLVED',
                tone: entry.isOpen ? OrbiTone.err : OrbiTone.ok,
              ),
              if (entry.failureCode != null && entry.failureCode!.isNotEmpty)
                StatusPill(label: entry.failureCode!, tone: OrbiTone.neutral),
            ],
          ),
          const SizedBox(height: AppSpace.x4),
          _DetailRow(label: 'Cause', value: entry.cause, text: text, c: c),
          _DetailRow(
            label: 'Duration',
            value: Formatters.uptime(entry.effectiveDurationSeconds()),
            text: text,
            c: c,
          ),
          _DetailRow(
            label: 'Started',
            value: entry.startedAt?.toLocal().toString() ?? Formatters.missing,
            text: text,
            c: c,
          ),
          _DetailRow(
            label: 'Resolved',
            value: entry.resolvedAt?.toLocal().toString() ?? 'Ongoing',
            text: text,
            c: c,
          ),
          if (entry.serialNumber != null && entry.serialNumber!.isNotEmpty)
            CopyableValue(label: 'Serial', value: entry.serialNumber!),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final filtered = _rangeFiltered;
    final openCount = filtered.where((e) => e.isOpen).length;
    final sla = _computeSlaPercent(filtered);
    final mttrSec = _computeMttrSeconds(filtered);

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        title: const Text('Downtime Logs'),
        actions: [
          IconButton(
            tooltip: 'Ask Orbi about downtime',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: const Icon(Icons.auto_awesome_outlined, size: 20),
            onPressed: () => unawaited(
              context.push(
                AppRoutes.assistant,
                extra: const OrbiLaunchArgs(
                  initialContext: <String, Object?>{'screen': 'downtime'},
                  initialPrompt: 'Show incidents and maintenance windows in last 24 hours',
                ),
              ),
            ),
          ),
          IconButton(
            tooltip: 'Export CSV',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: const Icon(Icons.ios_share_rounded),
            onPressed: filtered.isEmpty ? null : () => unawaited(_exportCsv(filtered)),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x2, AppSpace.x4, AppSpace.x2),
            child: Column(
              children: [
                AppSearchBar(
                  controller: _searchCtrl,
                  hintText: 'Filter by node, serial, or cause...',
                  onSubmitted: (_) => unawaited(_load()),
                  onClear: () => unawaited(_load()),
                ),
                const SizedBox(height: AppSpace.x2),
                Row(
                  children: [
                    Expanded(
                      flex: 2,
                      child: AppFilterChips<DowntimeScope>(
                        selected: _scope,
                        onSelected: (next) {
                          setState(() => _scope = next);
                          unawaited(_load());
                        },
                        items: DowntimeScope.values
                            .map((s) => AppChipItem<DowntimeScope>(value: s, label: s.label))
                            .toList(),
                      ),
                    ),
                    const SizedBox(width: AppSpace.x2),
                    Expanded(
                      flex: 3,
                      child: AppFilterChips<DowntimeRange>(
                        selected: _range,
                        onSelected: (next) => setState(() => _range = next),
                        items: DowntimeRange.values
                            .map((r) => AppChipItem<DowntimeRange>(value: r, label: r.label))
                            .toList(),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpace.x1),
                AppFilterChips<String>(
                  selected: _statusFilter,
                  onSelected: (next) {
                    setState(() => _statusFilter = next);
                    unawaited(_load());
                  },
                  items: const <AppChipItem<String>>[
                    AppChipItem<String>(value: '', label: 'All'),
                    AppChipItem<String>(value: 'ongoing', label: 'Ongoing'),
                    AppChipItem<String>(value: 'resolved', label: 'Resolved'),
                  ],
                ),
              ],
            ),
          ),
          Divider(color: c.border, height: 1),
          Expanded(
            child: RefreshIndicator(
              color: c.accentFill,
              onRefresh: _load,
              child: _loading
                  ? ListView(
                      padding: const EdgeInsets.all(AppSpace.x4),
                      children: const [SkeletonCardList(count: 5)],
                    )
                  : _failure != null
                      ? ListView(
                          physics: const AlwaysScrollableScrollPhysics(),
                          children: [
                            const SizedBox(height: 48),
                            ErrorState(
                              message: _failure!.message,
                              technicalDetail: _failure!.technicalDetail,
                              onRetry: () => unawaited(_load()),
                            ),
                          ],
                        )
                      : ListView(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: const EdgeInsets.all(AppSpace.x4),
                          children: [
                            MetricStrip(
                              items: [
                                MetricStripItem(
                                  label: 'SLA',
                                  value: '${sla.toStringAsFixed(sla >= 99.9 ? 2 : 1)}%',
                                  tone: sla >= 99.0 ? OrbiTone.ok : OrbiTone.warn,
                                ),
                                MetricStripItem(
                                  label: 'Events',
                                  value: filtered.length.toString(),
                                ),
                                MetricStripItem(
                                  label: 'Open',
                                  value: openCount.toString(),
                                  tone: openCount > 0 ? OrbiTone.err : OrbiTone.ok,
                                ),
                                MetricStripItem(
                                  label: 'MTTR',
                                  value: mttrSec > 0 ? Formatters.uptime(mttrSec) : Formatters.missing,
                                ),
                              ],
                            ),
                            const SizedBox(height: AppSpace.x4),
                            if (filtered.isEmpty)
                              const EmptyState(
                                icon: Icons.verified_outlined,
                                title: 'No downtime logged',
                                message: 'Zero outage events match this scope and date range.',
                              )
                            else
                              for (final entry in filtered) ...[
                                StatusCard(
                                  tone: entry.isOpen ? OrbiTone.err : OrbiTone.neutral,
                                  onTap: () => _openDetail(entry),
                                  padding: const EdgeInsets.all(AppSpace.x3),
                                  child: Row(
                                    children: [
                                      CategoryIconTile(
                                        icon: entry.scope == DowntimeScope.olts
                                            ? Icons.router_rounded
                                            : Icons.settings_input_hdmi_outlined,
                                      ),
                                      const SizedBox(width: AppSpace.x3),
                                      Expanded(
                                        child: Column(
                                          crossAxisAlignment: CrossAxisAlignment.start,
                                          children: [
                                            Text(
                                              entry.entityName,
                                              style: text.bodyLarge,
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                            ),
                                            Text(
                                              entry.cause,
                                              style: text.bodySmall,
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                            ),
                                          ],
                                        ),
                                      ),
                                      const SizedBox(width: AppSpace.x2),
                                      Column(
                                        crossAxisAlignment: CrossAxisAlignment.end,
                                        children: [
                                          StatusPill(
                                            label: entry.isOpen ? 'OPEN' : 'RESOLVED',
                                            tone: entry.isOpen ? OrbiTone.err : OrbiTone.ok,
                                            compact: true,
                                          ),
                                          const SizedBox(height: 4),
                                          Text(
                                            Formatters.uptime(entry.effectiveDurationSeconds()),
                                            style: AppText.mono(context, size: 12, color: c.textMuted),
                                          ),
                                        ],
                                      ),
                                    ],
                                  ),
                                ),
                                const SizedBox(height: AppSpace.x2),
                              ],
                          ],
                        ),
            ),
          ),
        ],
      ),
    );
  }
}

class _DetailRow extends StatelessWidget {
  const _DetailRow({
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
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpace.x3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 84, child: Text(label, style: text.labelMedium)),
          Expanded(
            child: Text(value, style: text.bodyMedium?.copyWith(color: c.textPrimary)),
          ),
        ],
      ),
    );
  }
}
