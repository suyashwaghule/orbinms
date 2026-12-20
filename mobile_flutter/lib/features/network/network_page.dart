import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/native/haptics.dart';
import '../../core/native/qr_payload_parser.dart';
import '../../core/native/qr_scanner_sheet.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import '../pulse/pulse_controller.dart';
import '../pulse/pulse_models.dart';
import 'network_controller.dart';
import 'network_models.dart';

class NetworkPage extends ConsumerStatefulWidget {
  const NetworkPage({super.key});

  @override
  ConsumerState<NetworkPage> createState() => _NetworkPageState();
}

class _NetworkPageState extends ConsumerState<NetworkPage> {
  final TextEditingController _searchCtrl = TextEditingController();
  final ScrollController _scrollCtrl = ScrollController();
  Timer? _debounce;

  @override
  void initState() {
    super.initState();
    _scrollCtrl.addListener(_onScroll);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _scrollCtrl.dispose();
    _searchCtrl.dispose();
    super.dispose();
  }

  void _onScroll() {
    if (!_scrollCtrl.hasClients) return;
    final pos = _scrollCtrl.position;
    if (pos.pixels >= pos.maxScrollExtent - 280) {
      unawaited(ref.read(networkProvider.notifier).loadMore());
    }
  }

  void _onSearchChanged(String val) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 280), () {
      final current = ref.read(networkProvider).filter;
      unawaited(
        ref.read(networkProvider.notifier).updateFilter(current.copyWith(query: val)),
      );
    });
  }

  Future<void> _scanQr() async {
    final payload = await showQrScannerSheet(
      context,
      title: 'Scan Device QR or Barcode',
      hint: 'Match hostname, serial, or MAC inside the fleet.',
    );
    if (!mounted || payload == null) return;
    if (payload is QrEntityLinkPayload) {
      unawaited(context.push('${AppRoutes.network}/device/${payload.entityId}'));
      return;
    }
    if (payload is QrAssetTagPayload && payload.identifier.isNotEmpty) {
      _searchCtrl.text = payload.identifier;
      _onSearchChanged(payload.identifier);
    }
  }

  void _openFilterSheet(NetworkState state) {
    var status = state.filter.status;
    var vendor = state.filter.vendor;
    var site = state.filter.site;
    var hasAlerts = state.filter.hasAlerts;
    var sort = state.filter.sort;

    AppBottomSheet.show<void>(
      context: context,
      title: 'Filter & Sort Fleet',
      child: StatefulBuilder(
        builder: (sheetCtx, setSheet) {
          final text = Theme.of(sheetCtx).textTheme;
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('Status', style: text.labelMedium),
              const SizedBox(height: AppSpace.x2),
              Wrap(
                spacing: AppSpace.x2,
                runSpacing: AppSpace.x2,
                children: [
                  for (final s in const <String>['', 'ONLINE', 'OFFLINE', 'DEGRADED'])
                    ChoiceChip(
                      label: Text(s.isEmpty ? 'All' : s),
                      selected: status == s,
                      onSelected: (_) => setSheet(() => status = s),
                    ),
                ],
              ),
              const SizedBox(height: AppSpace.x4),
              Text('Sort By', style: text.labelMedium),
              const SizedBox(height: AppSpace.x2),
              Wrap(
                spacing: AppSpace.x2,
                runSpacing: AppSpace.x2,
                children: [
                  for (final opt in const <(String, String)>[
                    ('status', 'Status'),
                    ('name', 'Name'),
                    ('latency', 'Latency'),
                    ('cpu', 'CPU'),
                    ('alerts', 'Alerts'),
                  ])
                    ChoiceChip(
                      label: Text(opt.$2),
                      selected: sort == opt.$1,
                      onSelected: (_) => setSheet(() => sort = opt.$1),
                    ),
                ],
              ),
              const SizedBox(height: AppSpace.x3),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Only with active alerts'),
                value: hasAlerts,
                onChanged: (v) => setSheet(() => hasAlerts = v),
              ),
              if (state.facets.vendors.isNotEmpty) ...[
                const SizedBox(height: AppSpace.x3),
                Text('Vendor', style: text.labelMedium),
                const SizedBox(height: AppSpace.x2),
                Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x2,
                  children: [
                    ChoiceChip(
                      label: const Text('All'),
                      selected: vendor.isEmpty,
                      onSelected: (_) => setSheet(() => vendor = ''),
                    ),
                    for (final v in state.facets.vendors.take(12))
                      ChoiceChip(
                        label: Text(v),
                        selected: vendor == v,
                        onSelected: (_) => setSheet(() => vendor = v),
                      ),
                  ],
                ),
              ],
              if (state.facets.sites.isNotEmpty) ...[
                const SizedBox(height: AppSpace.x3),
                Text('Site', style: text.labelMedium),
                const SizedBox(height: AppSpace.x2),
                Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x2,
                  children: [
                    ChoiceChip(
                      label: const Text('All'),
                      selected: site.isEmpty,
                      onSelected: (_) => setSheet(() => site = ''),
                    ),
                    for (final s in state.facets.sites.take(12))
                      ChoiceChip(
                        label: Text(s),
                        selected: site == s,
                        onSelected: (_) => setSheet(() => site = s),
                      ),
                  ],
                ),
              ],
            ],
          );
        },
      ),
      footer: Row(
        children: [
          Expanded(
            child: AppButton(
              label: 'Reset',
              variant: AppButtonVariant.secondary,
              onPressed: () {
                Navigator.of(context).pop();
                unawaited(
                  ref.read(networkProvider.notifier).updateFilter(state.filter.clearFacets()),
                );
              },
            ),
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: AppButton(
              label: 'Apply',
              onPressed: () {
                Navigator.of(context).pop();
                unawaited(
                  ref.read(networkProvider.notifier).updateFilter(
                        state.filter.copyWith(
                          status: status,
                          vendor: vendor,
                          site: site,
                          hasAlerts: hasAlerts,
                          sort: sort,
                        ),
                      ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _pinDevice(FleetDevice d) async {
    unawaited(ref.read(appHapticsProvider).success());
    await ref.read(pulseProvider.notifier).togglePin(
          PinnedWatchItem(
            id: d.id,
            entityType: d.isOlt ? 'olt' : 'device',
            name: d.name,
            subtitle: '${d.ipAddress} - ${d.displayCategory}',
          ),
        );
    if (mounted) {
      AppSnack.showSuccess(context, 'Updated Pulse pin for ${d.name}');
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final state = ref.watch(networkProvider);
    final isCircuits = state.filter.segment == FleetSegment.circuits;
    final activeCount = state.filter.activeFacetCount;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        title: const Text('Network'),
        actions: [
          if (isCircuits)
            TextButton.icon(
              onPressed: state.pingingCircuits
                  ? null
                  : () async {
                      final res = await ref.read(networkProvider.notifier).pingAllCircuits();
                      if (!context.mounted) return;
                      if (res.ok) {
                        AppSnack.showSuccess(context, res.message);
                      } else {
                        AppSnack.showError(context, res.message);
                      }
                    },
              icon: const Icon(Icons.network_ping_rounded, size: 18),
              label: Text(state.pingingCircuits ? 'Pinging...' : 'Ping All'),
              style: TextButton.styleFrom(
                minimumSize: const Size(AppSpace.tapMin, AppSpace.tapMin),
              ),
            )
          else ...[
            IconButton(
              tooltip: state.density == FleetDensity.standard
                  ? 'Compact NOC density'
                  : 'Standard card density',
              constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
              icon: Icon(
                state.density == FleetDensity.standard
                    ? Icons.view_headline_rounded
                    : Icons.view_agenda_outlined,
              ),
              onPressed: () => unawaited(ref.read(networkProvider.notifier).toggleDensity()),
            ),
            IconButton(
              tooltip: 'Filter fleet',
              constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
              icon: Badge.count(
                isLabelVisible: activeCount > 0,
                count: activeCount,
                child: const Icon(Icons.tune_rounded),
              ),
              onPressed: () => _openFilterSheet(state),
            ),
          ],
        ],
      ),
      body: Column(
        children: [
          // Top segmented fleet bar
          Padding(
            padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x1, AppSpace.x3, AppSpace.x1),
            child: AppFilterChips<FleetSegment>(
              selected: state.filter.segment,
              onSelected: (seg) {
                unawaited(
                  ref.read(networkProvider.notifier).updateFilter(state.filter.copyWith(segment: seg)),
                );
              },
              items: FleetSegment.values
                  .map((s) => AppChipItem<FleetSegment>(value: s, label: s.label))
                  .toList(),
            ),
          ),
          // Sticky search + QR bar
          if (!isCircuits)
            Padding(
              padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x1, AppSpace.x4, AppSpace.x2),
              child: AppSearchBar(
                controller: _searchCtrl,
                hintText: 'Search name, IP, vendor, site...',
                onChanged: _onSearchChanged,
                onQrTap: _scanQr,
              ),
            ),
          // Removable active-filter chips
          if (!isCircuits && activeCount > 0)
            Padding(
              padding: const EdgeInsets.fromLTRB(AppSpace.x4, 0, AppSpace.x4, AppSpace.x2),
              child: SizedBox(
                height: 36,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  children: [
                    if (state.filter.status.isNotEmpty)
                      _RemovableChip(
                        label: state.filter.status,
                        onRemove: () => unawaited(
                          ref.read(networkProvider.notifier).updateFilter(state.filter.copyWith(status: '')),
                        ),
                      ),
                    if (state.filter.vendor.isNotEmpty)
                      _RemovableChip(
                        label: state.filter.vendor,
                        onRemove: () => unawaited(
                          ref.read(networkProvider.notifier).updateFilter(state.filter.copyWith(vendor: '')),
                        ),
                      ),
                    if (state.filter.site.isNotEmpty)
                      _RemovableChip(
                        label: state.filter.site,
                        onRemove: () => unawaited(
                          ref.read(networkProvider.notifier).updateFilter(state.filter.copyWith(site: '')),
                        ),
                      ),
                    if (state.filter.hasAlerts)
                      _RemovableChip(
                        label: 'Has Alerts',
                        onRemove: () => unawaited(
                          ref.read(networkProvider.notifier).updateFilter(state.filter.copyWith(hasAlerts: false)),
                        ),
                      ),
                    if (state.filter.sort != 'status')
                      _RemovableChip(
                        label: 'Sort: ${state.filter.sort}',
                        onRemove: () => unawaited(
                          ref.read(networkProvider.notifier).updateFilter(state.filter.copyWith(sort: 'status')),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          Divider(color: c.border, height: 1),
          Expanded(
            child: RefreshIndicator(
              color: c.accentFill,
              backgroundColor: c.bgElevated,
              onRefresh: () async {
                final ok = await ref.read(networkProvider.notifier).refresh();
                if (!context.mounted || ok) return;
                AppSnack.showError(
                  context,
                  ref.read(networkProvider).errorMessage ?? 'Refresh failed.',
                );
              },
              child: isCircuits ? _buildCircuitsList(state) : _buildDevicesList(state),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildCircuitsList(NetworkState state) {
    if (state.loading && state.circuits.isEmpty) {
      return ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: const [SkeletonCardList(count: 5)],
      );
    }
    if (state.errorMessage != null && state.circuits.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 48),
          ErrorState(
            message: state.errorMessage!,
            technicalDetail: state.technicalDetail,
            onRetry: () => unawaited(ref.read(networkProvider.notifier).refresh()),
          ),
        ],
      );
    }
    if (state.circuits.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: const [
          SizedBox(height: 48),
          EmptyState(
            icon: Icons.cable_rounded,
            title: 'No leased lines configured',
            message: 'Enterprise circuits added in the web portal appear here.',
          ),
        ],
      );
    }

    final upCount = state.circuits.where((c) => c.isOnline).length;
    final downCount = state.circuits.length - upCount;

    return ListView.builder(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(AppSpace.x4),
      itemCount: state.circuits.length + 1,
      itemBuilder: (context, idx) {
        if (idx == 0) {
          return Padding(
            padding: const EdgeInsets.only(bottom: AppSpace.x3),
            child: MetricStrip(
              items: [
                MetricStripItem(label: 'Circuits', value: state.circuits.length.toString()),
                MetricStripItem(label: 'Up', value: upCount.toString(), tone: OrbiTone.ok),
                MetricStripItem(
                  label: 'Down',
                  value: downCount.toString(),
                  tone: downCount > 0 ? OrbiTone.err : OrbiTone.neutral,
                ),
              ],
            ),
          );
        }
        final line = state.circuits[idx - 1];
        final tone = line.isOnline ? OrbiTone.ok : OrbiTone.err;
        return Padding(
          padding: const EdgeInsets.only(bottom: AppSpace.x2),
          child: StatusCard(
            onTap: () => context.push('${AppRoutes.network}/circuits/${line.id}'),
            padding: const EdgeInsets.all(AppSpace.x3),
            child: Row(
              children: [
                const CategoryIconTile(icon: Icons.cable_rounded),
                const SizedBox(width: AppSpace.x3),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(line.name, style: Theme.of(context).textTheme.bodyLarge, maxLines: 1, overflow: TextOverflow.ellipsis),
                      Text(
                        '${line.provider} - ${Formatters.linkSpeedMbps(line.bandwidthMbps)}',
                        style: Theme.of(context).textTheme.bodySmall,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ],
                  ),
                ),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    StatusPill(label: line.status, tone: tone, compact: true),
                    const SizedBox(height: 4),
                    Text(
                      line.honestLatency,
                      style: AppText.mono(context, size: 12, color: context.orbi.textMuted),
                    ),
                  ],
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildDevicesList(NetworkState state) {
    final c = context.orbi;
    if (state.loading && state.devices.isEmpty) {
      return ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: const [SkeletonCardList(count: 6)],
      );
    }
    if (state.errorMessage != null && state.devices.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 48),
          ErrorState(
            message: state.errorMessage!,
            technicalDetail: state.technicalDetail,
            onRetry: () => unawaited(ref.read(networkProvider.notifier).refresh()),
          ),
        ],
      );
    }
    if (state.devices.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 48),
          EmptyState(
            icon: Icons.dns_outlined,
            title: 'No matching devices',
            message: 'Adjust search or clear active fleet filters.',
            actionLabel: state.filter.activeFacetCount > 0 ? 'Clear Filters' : null,
            onAction: state.filter.activeFacetCount > 0
                ? () => unawaited(
                      ref.read(networkProvider.notifier).updateFilter(state.filter.clearFacets()),
                    )
                : null,
          ),
        ],
      );
    }

    final showOltSummary = state.filter.segment == FleetSegment.olts;
    final headerCount = showOltSummary ? 1 : 0;
    const footerCount = 1; // loading more OR end of list

    return ListView.builder(
      controller: _scrollCtrl,
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(AppSpace.x4),
      itemCount: headerCount + state.devices.length + footerCount,
      itemBuilder: (context, idx) {
        if (showOltSummary && idx == 0) {
          return Padding(
            padding: const EdgeInsets.only(bottom: AppSpace.x3),
            child: MetricStrip(
              items: [
                MetricStripItem(label: 'OLTs', value: state.totalDevices.toString()),
                MetricStripItem(label: 'ONUs', value: state.oltTotalOnus.toString()),
                MetricStripItem(label: 'Online', value: state.oltOnlineOnus.toString(), tone: OrbiTone.ok),
                MetricStripItem(
                  label: 'LOS',
                  value: state.oltLosOnus.toString(),
                  tone: state.oltLosOnus > 0 ? OrbiTone.err : OrbiTone.neutral,
                ),
              ],
            ),
          );
        }

        final listIdx = idx - headerCount;
        if (listIdx >= state.devices.length) {
          if (state.loadingMore) {
            return const Padding(
              padding: EdgeInsets.symmetric(vertical: AppSpace.x4),
              child: Center(child: SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2))),
            );
          }
          return Padding(
            padding: const EdgeInsets.symmetric(vertical: AppSpace.x4),
            child: Text(
              state.hasMore
                  ? 'Scroll for more (${state.devices.length}/${state.totalDevices})'
                  : 'End of list (${state.devices.length})',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(color: c.textMuted),
            ),
          );
        }

        final dev = state.devices[listIdx];
        return Padding(
          padding: EdgeInsets.only(
            bottom: state.density == FleetDensity.compact ? AppSpace.x1 : AppSpace.x2,
          ),
          child: Dismissible(
            key: ValueKey<String>('dev_${dev.id}'),
            background: Container(
              alignment: Alignment.centerLeft,
              padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4),
              decoration: BoxDecoration(color: c.accentSoft, borderRadius: AppRadius.lgAll),
              child: Icon(Icons.copy_rounded, color: c.accentText),
            ),
            secondaryBackground: Container(
              alignment: Alignment.centerRight,
              padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4),
              decoration: BoxDecoration(color: c.infoSoft, borderRadius: AppRadius.lgAll),
              child: Icon(Icons.push_pin_outlined, color: c.infoText),
            ),
            confirmDismiss: (dir) async {
              if (dir == DismissDirection.startToEnd) {
                await Clipboard.setData(ClipboardData(text: dev.ipAddress));
                if (context.mounted) AppSnack.showSuccess(context, 'Copied ${dev.ipAddress}');
              } else {
                await _pinDevice(dev);
              }
              return false;
            },
            child: state.density == FleetDensity.compact
                ? _CompactDeviceRow(
                    device: dev,
                    onTap: () => unawaited(context.push(
                      dev.isOlt
                          ? '${AppRoutes.network}/olt/${dev.id}'
                          : '${AppRoutes.network}/device/${dev.id}',
                    )),
                  )
                : _StandardDeviceCard(
                    device: dev,
                    onTap: () => unawaited(context.push(
                      dev.isOlt
                          ? '${AppRoutes.network}/olt/${dev.id}'
                          : '${AppRoutes.network}/device/${dev.id}',
                    )),
                  ),
          ),
        );
      },
    );
  }
}

class _StandardDeviceCard extends StatelessWidget {
  const _StandardDeviceCard({required this.device, required this.onTap});
  final FleetDevice device;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final tone = StatusPill.toneFromStatus(device.status);

    return StatusCard(
      onTap: onTap,
      padding: const EdgeInsets.all(AppSpace.x3),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              CategoryIconTile(icon: _iconFor(device.displayCategory)),
              const SizedBox(width: AppSpace.x3),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      device.name,
                      style: text.bodyLarge?.copyWith(fontWeight: FontWeight.w600),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    const SizedBox(height: 2),
                    Text(
                      [
                        if (device.ipAddress.isNotEmpty) device.ipAddress,
                        if (device.site.isNotEmpty) device.site,
                      ].join(' - '),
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
                  StatusDot(tone: tone, semanticLabel: device.status),
                  const SizedBox(height: 6),
                  Text(
                    device.honestLatency,
                    style: AppText.mono(
                      context,
                      size: 12,
                      weight: FontWeight.w600,
                      color: device.isOnline ? c.textSecondary : c.textMuted,
                    ),
                  ),
                ],
              ),
            ],
          ),
          if (device.isOlt && device.totalOnus > 0) ...[
            const SizedBox(height: AppSpace.x2),
            ProportionalBar(
              height: 6,
              segments: [
                ProportionalSegment(count: device.onlineOnus, color: c.ok, label: 'Online'),
                ProportionalSegment(count: device.offlineOnus, color: c.err, label: 'Offline'),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              '${device.onlineOnus}/${device.totalOnus} ONUs online',
              style: AppText.mono(context, size: 12, color: c.textMuted),
            ),
          ] else if (device.hasSnmpMetrics) ...[
            const SizedBox(height: AppSpace.x2),
            Text(
              'CPU ${Formatters.percent(device.cpuUsage)}  RAM ${Formatters.percent(device.memoryUsage)}',
              style: AppText.mono(context, size: 12, color: c.textMuted),
            ),
          ],
        ],
      ),
    );
  }
}

class _CompactDeviceRow extends StatelessWidget {
  const _CompactDeviceRow({required this.device, required this.onTap});
  final FleetDevice device;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final tone = StatusPill.toneFromStatus(device.status);

    return Material(
      color: c.bgSurface,
      borderRadius: AppRadius.mdAll,
      child: InkWell(
        borderRadius: AppRadius.mdAll,
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: AppSpace.x3, vertical: 10),
          decoration: BoxDecoration(
            borderRadius: AppRadius.mdAll,
            border: Border.all(color: c.border),
          ),
          child: Row(
            children: [
              StatusDot(tone: tone, semanticLabel: device.status),
              const SizedBox(width: AppSpace.x2),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      device.name,
                      style: text.bodyLarge?.copyWith(fontSize: 14),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    Text(
                      device.ipAddress,
                      style: AppText.mono(context, size: 12, color: c.textMuted),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
              ),
              Text(
                device.honestLatency,
                style: AppText.mono(
                  context,
                  size: 12,
                  color: device.isOnline ? c.textSecondary : c.textMuted,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _RemovableChip extends StatelessWidget {
  const _RemovableChip({required this.label, required this.onRemove});
  final String label;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(right: AppSpace.x2),
      child: InputChip(
        label: Text(label),
        onDeleted: onRemove,
        visualDensity: VisualDensity.compact,
      ),
    );
  }
}

IconData _iconFor(String category) {
  final v = category.toLowerCase();
  if (v.contains('olt')) return Icons.router_rounded;
  if (v.contains('switch')) return Icons.settings_ethernet_rounded;
  if (v.contains('router') || v.contains('mikrotik')) return Icons.hub_outlined;
  if (v.contains('fire')) return Icons.shield_outlined;
  if (v.contains('ups') || v.contains('power')) return Icons.battery_charging_full_rounded;
  if (v.contains('wire') || v.contains('ap')) return Icons.wifi_rounded;
  if (v.contains('serv')) return Icons.dns_outlined;
  return Icons.device_hub_outlined;
}
