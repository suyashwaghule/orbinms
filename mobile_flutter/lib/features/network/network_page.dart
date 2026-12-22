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
            padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x3, AppSpace.x2),
            child: _FleetSegmentBar(
              selected: state.filter.segment,
              onSelected: (seg) {
                unawaited(
                  ref.read(networkProvider.notifier).updateFilter(state.filter.copyWith(segment: seg)),
                );
              },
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
      padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x3, AppSpace.x4, AppSpace.x6),
      itemCount: state.circuits.length + 1,
      itemBuilder: (context, idx) {
        if (idx == 0) {
          return Padding(
            padding: const EdgeInsets.only(bottom: AppSpace.x3),
            child: _SummaryStripCard(
              items: [
                _SummaryStat(label: 'Circuits', value: state.circuits.length.toString(), color: const Color(0xFF0891B2)),
                _SummaryStat(label: 'Up', value: upCount.toString(), color: const Color(0xFF059669)),
                _SummaryStat(
                  label: 'Down',
                  value: downCount.toString(),
                  color: downCount > 0 ? const Color(0xFFDC2626) : context.orbi.textMuted,
                ),
              ],
            ),
          );
        }
        final line = state.circuits[idx - 1];
        return Padding(
          padding: const EdgeInsets.only(bottom: AppSpace.x3),
          child: _CircuitCard(
            line: line,
            onTap: () => context.push('${AppRoutes.network}/circuits/${line.id}'),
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
      padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x3, AppSpace.x4, AppSpace.x6),
      itemCount: headerCount + state.devices.length + footerCount,
      itemBuilder: (context, idx) {
        if (showOltSummary && idx == 0) {
          return Padding(
            padding: const EdgeInsets.only(bottom: AppSpace.x3),
            child: _SummaryStripCard(
              items: [
                _SummaryStat(label: 'OLTs', value: state.totalDevices.toString(), color: const Color(0xFF6D28D9)),
                _SummaryStat(label: 'ONUs', value: state.oltTotalOnus.toString(), color: const Color(0xFF0284C7)),
                _SummaryStat(label: 'Online', value: state.oltOnlineOnus.toString(), color: const Color(0xFF059669)),
                _SummaryStat(
                  label: 'LOS',
                  value: state.oltLosOnus.toString(),
                  color: state.oltLosOnus > 0 ? const Color(0xFFDC2626) : c.textMuted,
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
            bottom: state.density == FleetDensity.compact ? AppSpace.x2 : AppSpace.x3,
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

class _FleetSegmentBar extends StatelessWidget {
  const _FleetSegmentBar({required this.selected, required this.onSelected});
  final FleetSegment selected;
  final ValueChanged<FleetSegment> onSelected;

  static IconData _iconForSegment(FleetSegment s) {
    return switch (s) {
      FleetSegment.all => Icons.apps_rounded,
      FleetSegment.olts => Icons.hub_rounded,
      FleetSegment.switches => Icons.settings_ethernet_rounded,
      FleetSegment.routers => Icons.router_rounded,
      FleetSegment.infra => Icons.dns_rounded,
      FleetSegment.circuits => Icons.cable_rounded,
    };
  }

  static Color _colorForSegment(FleetSegment s) {
    return switch (s) {
      FleetSegment.all => const Color(0xFF6D28D9),
      FleetSegment.olts => const Color(0xFF6D28D9),
      FleetSegment.switches => const Color(0xFF0284C7),
      FleetSegment.routers => const Color(0xFF4F46E5),
      FleetSegment.infra => const Color(0xFF334155),
      FleetSegment.circuits => const Color(0xFF0891B2),
    };
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      padding: const EdgeInsets.symmetric(horizontal: AppSpace.x1),
      child: Row(
        children: [
          for (final seg in FleetSegment.values) ...[
            Builder(builder: (context) {
              final isSelected = seg == selected;
              final activeColor = _colorForSegment(seg);
              return Material(
                color: isSelected ? activeColor : c.bgSurface,
                borderRadius: AppRadius.pill,
                child: InkWell(
                  borderRadius: AppRadius.pill,
                  onTap: () => onSelected(seg),
                  child: Container(
                    constraints: const BoxConstraints(minHeight: 38),
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                    decoration: BoxDecoration(
                      borderRadius: AppRadius.pill,
                      border: Border.all(
                        color: isSelected ? activeColor : c.border,
                        width: isSelected ? 1.2 : 1,
                      ),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          _iconForSegment(seg),
                          size: 15,
                          color: isSelected ? Colors.white : c.textSecondary,
                        ),
                        const SizedBox(width: 6),
                        Text(
                          seg.label,
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: isSelected ? FontWeight.w700 : FontWeight.w600,
                            color: isSelected ? Colors.white : c.textPrimary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              );
            }),
            const SizedBox(width: 8),
          ],
        ],
      ),
    );
  }
}

class _SummaryStat {
  const _SummaryStat({
    required this.label,
    required this.value,
    required this.color,
  });

  final String label;
  final String value;
  final Color color;
}

class _SummaryStripCard extends StatelessWidget {
  const _SummaryStripCard({required this.items});
  final List<_SummaryStat> items;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      decoration: BoxDecoration(
        color: c.bgSurface,
        borderRadius: AppRadius.lgAll,
        border: Border.all(color: c.border),
        boxShadow: isDark
            ? null
            : [
                BoxShadow(
                  color: const Color(0xFF0F172A).withValues(alpha: 0.04),
                  blurRadius: 10,
                  offset: const Offset(0, 3),
                ),
              ],
      ),
      padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 6),
      child: Row(
        children: [
          for (var i = 0; i < items.length; i++) ...[
            if (i > 0)
              Container(
                width: 1,
                height: 36,
                color: c.border,
              ),
            Expanded(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Container(
                    width: 22,
                    height: 3,
                    margin: const EdgeInsets.only(bottom: 6),
                    decoration: BoxDecoration(
                      color: items[i].color,
                      borderRadius: AppRadius.pill,
                    ),
                  ),
                  Text(
                    items[i].value,
                    style: AppText.mono(
                      context,
                      size: 19,
                      weight: FontWeight.w800,
                      color: items[i].color,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    items[i].label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      letterSpacing: 0.2,
                      color: c.textMuted,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _DeviceVisual {
  const _DeviceVisual({
    required this.icon,
    required this.color,
    required this.label,
  });

  final IconData icon;
  final Color color;
  final String label;
}

_DeviceVisual _deviceVisualFor({
  required String category,
  String deviceType = '',
  String vendor = '',
  String name = '',
  bool isOlt = false,
}) {
  final haystack = '$category $deviceType $vendor $name'.toLowerCase();
  if (isOlt || haystack.contains('olt') || haystack.contains('gpon') || haystack.contains('epon')) {
    return const _DeviceVisual(
      icon: Icons.hub_rounded,
      color: Color(0xFF6D28D9),
      label: 'OLT',
    );
  }
  if (haystack.contains('firewall') ||
      haystack.contains('forti') ||
      haystack.contains('pfsense') ||
      haystack.contains('palo') ||
      haystack.contains('sophos') ||
      haystack.contains('utm')) {
    return const _DeviceVisual(
      icon: Icons.shield_rounded,
      color: Color(0xFFEA580C),
      label: 'FIREWALL',
    );
  }
  if (haystack.contains('switch') ||
      haystack.contains('cisco catalyst') ||
      RegExp(r'\bsw\b').hasMatch(haystack)) {
    return const _DeviceVisual(
      icon: Icons.settings_ethernet_rounded,
      color: Color(0xFF0284C7),
      label: 'SWITCH',
    );
  }
  if (haystack.contains('router') ||
      haystack.contains('mikrotik') ||
      haystack.contains('ccr') ||
      haystack.contains('bng') ||
      haystack.contains('bgp') ||
      haystack.contains('routerboard')) {
    return const _DeviceVisual(
      icon: Icons.router_rounded,
      color: Color(0xFF4F46E5),
      label: 'ROUTER',
    );
  }
  if (haystack.contains('wire') ||
      haystack.contains('wifi') ||
      haystack.contains('ptp') ||
      haystack.contains('ubiquiti') ||
      haystack.contains('ubnt') ||
      haystack.contains('cambium') ||
      haystack.contains('mimosa') ||
      haystack.contains('radio') ||
      RegExp(r'\bap\b').hasMatch(haystack)) {
    return const _DeviceVisual(
      icon: Icons.wifi_rounded,
      color: Color(0xFF0D9488),
      label: 'WIRELESS',
    );
  }
  if (haystack.contains('ups') ||
      haystack.contains('power') ||
      haystack.contains('pdu') ||
      haystack.contains('battery') ||
      haystack.contains('inverter')) {
    return const _DeviceVisual(
      icon: Icons.bolt_rounded,
      color: Color(0xFFD97706),
      label: 'POWER',
    );
  }
  if (haystack.contains('cam') ||
      haystack.contains('cctv') ||
      haystack.contains('nvr') ||
      haystack.contains('dvr')) {
    return const _DeviceVisual(
      icon: Icons.videocam_rounded,
      color: Color(0xFFDB2777),
      label: 'CAMERA',
    );
  }
  if (haystack.contains('serv') ||
      haystack.contains('proxmox') ||
      haystack.contains('esxi') ||
      haystack.contains('linux') ||
      haystack.contains('nas')) {
    return const _DeviceVisual(
      icon: Icons.dns_rounded,
      color: Color(0xFF334155),
      label: 'SERVER',
    );
  }
  if (haystack.contains('service') || haystack.contains('cloud') || haystack.contains('http')) {
    return const _DeviceVisual(
      icon: Icons.cloud_done_rounded,
      color: Color(0xFF059669),
      label: 'SERVICE',
    );
  }
  if (haystack.contains('circuit') || haystack.contains('leased')) {
    return const _DeviceVisual(
      icon: Icons.cable_rounded,
      color: Color(0xFF0891B2),
      label: 'CIRCUIT',
    );
  }
  return const _DeviceVisual(
    icon: Icons.devices_other_rounded,
    color: Color(0xFF64748B),
    label: 'DEVICE',
  );
}

String _cleanPlaceholderText(String raw) {
  final trimmed = raw.trim();
  if (trimmed.length <= 1) return '';
  final lower = trimmed.toLowerCase();
  if (lower == 'none' ||
      lower == 'null' ||
      lower == 'n/a' ||
      lower == 'na' ||
      lower == 'unknown' ||
      lower == 'undefined' ||
      lower == '--' ||
      lower == 'nil') {
    return '';
  }
  return trimmed;
}

Color _statusStripeColor(String status) {
  return switch (status.toUpperCase()) {
    'ONLINE' || 'UP' => const Color(0xFF059669),
    'OFFLINE' || 'DOWN' => const Color(0xFFDC2626),
    'DEGRADED' || 'WARNING' || 'WARN' => const Color(0xFFD97706),
    _ => const Color(0xFF64748B),
  };
}

class _LatencyBadge extends StatelessWidget {
  const _LatencyBadge({
    required this.latencyMs,
    required this.text,
    required this.isOnline,
  });

  final double? latencyMs;
  final String text;
  final bool isOnline;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final hasValue = isOnline && latencyMs != null && latencyMs! > 0 && text != '--';

    late final Color fg;
    late final Color bg;
    if (!hasValue) {
      fg = c.textMuted;
      bg = isDark ? const Color(0xFF1E293B) : const Color(0xFFF1F5F9);
    } else if (latencyMs! > 150) {
      fg = isDark ? const Color(0xFFFCA5A5) : const Color(0xFFB91C1C);
      bg = const Color(0xFFDC2626).withValues(alpha: isDark ? 0.22 : 0.12);
    } else if (latencyMs! >= 50) {
      fg = isDark ? const Color(0xFFFCD34D) : const Color(0xFFB45309);
      bg = const Color(0xFFD97706).withValues(alpha: isDark ? 0.22 : 0.12);
    } else {
      fg = isDark ? const Color(0xFF6EE7B7) : const Color(0xFF047857);
      bg = const Color(0xFF059669).withValues(alpha: isDark ? 0.22 : 0.11);
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: AppRadius.pill,
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (hasValue && latencyMs! > 150) ...[
            Icon(Icons.speed_rounded, size: 11, color: fg),
            const SizedBox(width: 3),
          ],
          Text(
            text,
            style: AppText.mono(
              context,
              size: 11.5,
              weight: FontWeight.w700,
              color: fg,
            ),
          ),
        ],
      ),
    );
  }
}

class _MicroTag extends StatelessWidget {
  const _MicroTag({
    required this.label,
    required this.color,
    this.icon,
  });

  final String label;
  final Color color;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2.5),
      decoration: BoxDecoration(
        color: color.withValues(alpha: isDark ? 0.20 : 0.10),
        borderRadius: AppRadius.smAll,
        border: Border.all(
          color: color.withValues(alpha: isDark ? 0.35 : 0.20),
          width: 0.8,
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 10.5, color: color),
            const SizedBox(width: 3),
          ],
          Text(
            label,
            style: TextStyle(
              fontSize: 10.5,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.2,
              color: isDark ? color.withValues(alpha: 0.95) : color,
            ),
          ),
        ],
      ),
    );
  }
}

class _MetricMiniPill extends StatelessWidget {
  const _MetricMiniPill({
    required this.label,
    required this.percent,
  });

  final String label;
  final double? percent;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final val = percent ?? 0;
    final Color color;
    if (val >= 90) {
      color = const Color(0xFFDC2626);
    } else if (val >= 80) {
      color = const Color(0xFFD97706);
    } else {
      color = isDark ? const Color(0xFF94A3B8) : const Color(0xFF334155);
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: isDark ? 0.18 : 0.08),
        borderRadius: AppRadius.smAll,
      ),
      child: Text(
        '$label ${Formatters.percent(percent)}',
        style: AppText.mono(
          context,
          size: 11.5,
          weight: FontWeight.w700,
          color: color,
        ),
      ),
    );
  }
}

class _CircuitCard extends StatelessWidget {
  const _CircuitCard({required this.line, required this.onTap});
  final LeasedLineItem line;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final text = Theme.of(context).textTheme;
    final stripeColor = line.isOnline ? const Color(0xFF059669) : const Color(0xFFDC2626);
    const badgeColor = Color(0xFF0891B2);

    return Material(
      color: c.bgSurface,
      borderRadius: AppRadius.lgAll,
      child: InkWell(
        borderRadius: AppRadius.lgAll,
        onTap: onTap,
        child: Container(
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(
            borderRadius: AppRadius.lgAll,
            border: Border.all(color: c.border),
            boxShadow: isDark
                ? null
                : [
                    BoxShadow(
                      color: const Color(0xFF0F172A).withValues(alpha: 0.035),
                      blurRadius: 8,
                      offset: const Offset(0, 2),
                    ),
                  ],
          ),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 4, color: stripeColor),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(
                      children: [
                        Container(
                          width: 44,
                          height: 44,
                          decoration: BoxDecoration(
                            color: badgeColor,
                            borderRadius: AppRadius.mdAll,
                          ),
                          child: const Icon(Icons.cable_rounded, color: Colors.white, size: 22),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              Text(
                                line.name,
                                style: text.bodyLarge?.copyWith(
                                  fontWeight: FontWeight.w700,
                                  fontSize: 15,
                                ),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                              const SizedBox(height: 3),
                              Text(
                                '${line.provider} · ${Formatters.linkSpeedMbps(line.bandwidthMbps)}',
                                style: text.bodySmall?.copyWith(color: c.textMuted),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                              const SizedBox(height: 6),
                              Wrap(
                                spacing: 6,
                                runSpacing: 4,
                                children: [
                                  const _MicroTag(label: 'CIRCUIT', color: badgeColor),
                                  _MicroTag(
                                    label: line.status,
                                    color: stripeColor,
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            _LatencyBadge(
                              latencyMs: line.latencyMs,
                              text: line.honestLatency,
                              isOnline: line.isOnline,
                            ),
                            Icon(Icons.chevron_right_rounded, size: 18, color: c.textMuted),
                          ],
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

class _StandardDeviceCard extends StatelessWidget {
  const _StandardDeviceCard({required this.device, required this.onTap});
  final FleetDevice device;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final text = Theme.of(context).textTheme;
    final visual = _deviceVisualFor(
      category: device.displayCategory,
      deviceType: device.deviceType,
      vendor: device.vendor,
      name: device.name,
      isOlt: device.isOlt,
    );
    final stripeColor = _statusStripeColor(device.status);
    final cleanSite = _cleanPlaceholderText(device.site);
    final cleanVendor = _cleanPlaceholderText(device.vendor);
    final showOnuBar = device.isOlt && device.totalOnus > 0;
    final showSnmp = device.hasSnmpMetrics;
    final statusLabel = device.status == 'UNKNOWN' ? 'UNKNOWN' : device.status;

    return Material(
      color: c.bgSurface,
      borderRadius: AppRadius.lgAll,
      child: InkWell(
        borderRadius: AppRadius.lgAll,
        onTap: onTap,
        child: Container(
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(
            borderRadius: AppRadius.lgAll,
            border: Border.all(
              color: device.status == 'OFFLINE'
                  ? const Color(0xFFDC2626).withValues(alpha: 0.45)
                  : c.border,
            ),
            boxShadow: isDark
                ? null
                : [
                    BoxShadow(
                      color: const Color(0xFF0F172A).withValues(alpha: 0.035),
                      blurRadius: 8,
                      offset: const Offset(0, 2),
                    ),
                  ],
          ),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 4, color: stripeColor),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(12, 12, 12, 11),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Container(
                              width: 44,
                              height: 44,
                              decoration: BoxDecoration(
                                color: visual.color,
                                borderRadius: AppRadius.mdAll,
                              ),
                              child: Icon(
                                visual.icon,
                                size: 22,
                                color: Colors.white,
                              ),
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    device.name,
                                    style: text.bodyLarge?.copyWith(
                                      fontWeight: FontWeight.w700,
                                      fontSize: 15,
                                      height: 1.2,
                                    ),
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                  const SizedBox(height: 3),
                                  Wrap(
                                    crossAxisAlignment: WrapCrossAlignment.center,
                                    spacing: 5,
                                    runSpacing: 2,
                                    children: [
                                      if (device.ipAddress.isNotEmpty)
                                        Text(
                                          device.ipAddress,
                                          style: AppText.mono(
                                            context,
                                            size: 12,
                                            weight: FontWeight.w500,
                                            color: c.textSecondary,
                                          ),
                                        ),
                                      if (device.ipAddress.isNotEmpty && cleanSite.isNotEmpty)
                                        Text(
                                          '·',
                                          style: TextStyle(color: c.textMuted, fontWeight: FontWeight.w800),
                                        ),
                                      if (cleanSite.isNotEmpty)
                                        Row(
                                          mainAxisSize: MainAxisSize.min,
                                          children: [
                                            Icon(Icons.location_on_outlined, size: 12, color: c.textMuted),
                                            const SizedBox(width: 2),
                                            Flexible(
                                              child: Text(
                                                cleanSite,
                                                style: text.bodySmall?.copyWith(
                                                  color: c.textMuted,
                                                  fontSize: 12,
                                                ),
                                                maxLines: 1,
                                                overflow: TextOverflow.ellipsis,
                                              ),
                                            ),
                                          ],
                                        ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.end,
                              children: [
                                _LatencyBadge(
                                  latencyMs: device.latencyMs,
                                  text: device.honestLatency,
                                  isOnline: device.isOnline,
                                ),
                                const SizedBox(height: 5),
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Container(
                                      width: 7,
                                      height: 7,
                                      decoration: BoxDecoration(
                                        color: stripeColor,
                                        shape: BoxShape.circle,
                                      ),
                                    ),
                                    const SizedBox(width: 4),
                                    Text(
                                      statusLabel,
                                      style: TextStyle(
                                        fontSize: 10,
                                        fontWeight: FontWeight.w800,
                                        letterSpacing: 0.35,
                                        color: stripeColor,
                                      ),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ],
                        ),
                        const SizedBox(height: 9),
                        Wrap(
                          spacing: 6,
                          runSpacing: 5,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            _MicroTag(label: visual.label, color: visual.color),
                            if (cleanVendor.isNotEmpty &&
                                cleanVendor.toUpperCase() != visual.label)
                              _MicroTag(
                                label: cleanVendor.toUpperCase(),
                                color: isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569),
                              ),
                            if (device.activeAlarmsCount > 0)
                              _MicroTag(
                                label: '${device.activeAlarmsCount} ${device.activeAlarmsCount == 1 ? 'ALARM' : 'ALARMS'}',
                                color: const Color(0xFFDC2626),
                                icon: Icons.warning_amber_rounded,
                              ),
                          ],
                        ),
                        if (showOnuBar || showSnmp) ...[
                          const SizedBox(height: 9),
                          Divider(height: 1, color: c.border.withValues(alpha: 0.7)),
                          const SizedBox(height: 9),
                        ],
                        if (showOnuBar) ...[
                          ProportionalBar(
                            height: 8,
                            segments: [
                              ProportionalSegment(
                                count: device.onlineOnus,
                                color: const Color(0xFF059669),
                                label: 'Online',
                              ),
                              ProportionalSegment(
                                count: device.offlineOnus,
                                color: const Color(0xFFDC2626),
                                label: 'LOS',
                              ),
                            ],
                          ),
                          const SizedBox(height: 7),
                          Row(
                            children: [
                              _OnuLegendItem(
                                dotColor: const Color(0xFF059669),
                                text: '${device.onlineOnus} Online',
                                textColor: const Color(0xFF059669),
                              ),
                              const SizedBox(width: 12),
                              _OnuLegendItem(
                                dotColor: device.offlineOnus > 0
                                    ? const Color(0xFFDC2626)
                                    : c.textMuted,
                                text: '${device.offlineOnus} LOS',
                                textColor: device.offlineOnus > 0
                                    ? const Color(0xFFDC2626)
                                    : c.textMuted,
                              ),
                              const Spacer(),
                              Text(
                                '${device.totalOnus} Total',
                                style: AppText.mono(
                                  context,
                                  size: 11.5,
                                  weight: FontWeight.w600,
                                  color: c.textMuted,
                                ),
                              ),
                            ],
                          ),
                        ],
                        if (showOnuBar && showSnmp) const SizedBox(height: 7),
                        if (showSnmp)
                          Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            children: [
                              if ((device.cpuUsage ?? 0) > 0)
                                _MetricMiniPill(label: 'CPU', percent: device.cpuUsage),
                              if ((device.memoryUsage ?? 0) > 0)
                                _MetricMiniPill(label: 'RAM', percent: device.memoryUsage),
                            ],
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

class _OnuLegendItem extends StatelessWidget {
  const _OnuLegendItem({
    required this.dotColor,
    required this.text,
    required this.textColor,
  });

  final Color dotColor;
  final String text;
  final Color textColor;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 7,
          height: 7,
          decoration: BoxDecoration(color: dotColor, shape: BoxShape.circle),
        ),
        const SizedBox(width: 4),
        Text(
          text,
          style: AppText.mono(
            context,
            size: 11.5,
            weight: FontWeight.w700,
            color: textColor,
          ),
        ),
      ],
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
    final visual = _deviceVisualFor(
      category: device.displayCategory,
      deviceType: device.deviceType,
      vendor: device.vendor,
      name: device.name,
      isOlt: device.isOlt,
    );
    final stripeColor = _statusStripeColor(device.status);
    final cleanSite = _cleanPlaceholderText(device.site);

    return Material(
      color: c.bgSurface,
      borderRadius: AppRadius.mdAll,
      child: InkWell(
        borderRadius: AppRadius.mdAll,
        onTap: onTap,
        child: Container(
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(
            borderRadius: AppRadius.mdAll,
            border: Border.all(color: c.border),
          ),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 3, color: stripeColor),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
                    child: Row(
                      children: [
                        Container(
                          width: 30,
                          height: 30,
                          decoration: BoxDecoration(
                            color: visual.color,
                            borderRadius: AppRadius.smAll,
                          ),
                          child: Icon(visual.icon, size: 16, color: Colors.white),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              Text(
                                device.name,
                                style: text.bodyLarge?.copyWith(
                                  fontSize: 13.5,
                                  fontWeight: FontWeight.w700,
                                ),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                              Text(
                                [
                                  if (device.ipAddress.isNotEmpty) device.ipAddress,
                                  if (cleanSite.isNotEmpty) cleanSite,
                                ].join(' · '),
                                style: AppText.mono(context, size: 11, color: c.textMuted),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ],
                          ),
                        ),
                        if (device.activeAlarmsCount > 0) ...[
                          const SizedBox(width: 6),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
                            decoration: BoxDecoration(
                              color: const Color(0xFFDC2626).withValues(alpha: 0.14),
                              borderRadius: AppRadius.smAll,
                            ),
                            child: Text(
                              '${device.activeAlarmsCount}',
                              style: AppText.mono(
                                context,
                                size: 10.5,
                                weight: FontWeight.w800,
                                color: const Color(0xFFDC2626),
                              ),
                            ),
                          ),
                        ],
                        const SizedBox(width: 8),
                        _LatencyBadge(
                          latencyMs: device.latencyMs,
                          text: device.honestLatency,
                          isOnline: device.isOnline,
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
