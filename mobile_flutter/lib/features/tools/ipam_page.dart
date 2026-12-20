import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'tools_repository.dart';

class IpamPage extends ConsumerStatefulWidget {
  const IpamPage({super.key});

  @override
  ConsumerState<IpamPage> createState() => _IpamPageState();
}

class _IpamPageState extends ConsumerState<IpamPage> {
  List<IpamPool> _pools = const <IpamPool>[];
  List<IpamSubPool> _subPools = const <IpamSubPool>[];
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
    final repo = ref.read(toolsRepositoryProvider);
    try {
      final results = await Future.wait<Object>([
        repo.fetchIpPools(),
        repo.fetchIpSubPools(),
      ]);
      if (mounted) {
        setState(() {
          _pools = results[0] as List<IpamPool>;
          _subPools = results[1] as List<IpamSubPool>;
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
          _failure = const UnknownFailure(message: 'Unable to load IP pools.');
          _loading = false;
        });
      }
    }
  }

  void _openPoolSheet(IpamPool pool) {
    final children = _subPools.where((sp) => sp.poolId == pool.id).toList();
    AppBottomSheet.show<void>(
      context: context,
      title: pool.name,
      subtitle: '${pool.cidr}${pool.gateway.isNotEmpty ? '  |  GW ${pool.gateway}' : ''}',
      child: _PoolHeatmapBody(
        isSubPool: false,
        targetId: pool.id,
        childSubPools: children,
        onOpenSubPool: (sp) {
          Navigator.of(context).pop();
          _openSubPoolSheet(sp);
        },
      ),
    );
  }

  void _openSubPoolSheet(IpamSubPool sp) {
    AppBottomSheet.show<void>(
      context: context,
      title: sp.name,
      subtitle: '${sp.cidr}${sp.vlanId != null ? '  |  VLAN ${sp.vlanId}' : ''}  |  ${sp.purpose}',
      child: _PoolHeatmapBody(
        isSubPool: true,
        targetId: sp.id,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        backgroundColor: c.bgCanvas,
        appBar: AppBar(
          title: const Text('IPAM & Subnets'),
          actions: [
            IconButton(
              tooltip: 'Refresh pools',
              constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
              icon: const Icon(Icons.refresh_rounded),
              onPressed: () => unawaited(_load()),
            ),
          ],
          bottom: TabBar(
            labelColor: c.accentText,
            unselectedLabelColor: c.textSecondary,
            indicatorColor: c.accentFill,
            tabs: [
              Tab(text: 'Pools (${_pools.length})'),
              Tab(text: 'Sub-Pools (${_subPools.length})'),
            ],
          ),
        ),
        body: _loading
            ? ListView(padding: const EdgeInsets.all(AppSpace.x4), children: const [SkeletonCardList(count: 4)])
            : _failure != null
                ? ListView(children: [const SizedBox(height: 48), ErrorState(message: _failure!.message, onRetry: _load)])
                : TabBarView(
                    children: [
                      _buildPoolsList(context, c),
                      _buildSubPoolsList(context, c),
                    ],
                  ),
      ),
    );
  }

  Widget _buildPoolsList(BuildContext context, OrbiColors c) {
    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: _load,
      child: _pools.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(icon: Icons.lan_outlined, title: 'No IP pools', message: 'Add IPv4/IPv6 pools in the web portal.'),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: _pools.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x3),
              itemBuilder: (context, idx) {
                final p = _pools[idx];
                final childCount = _subPools.where((sp) => sp.poolId == p.id).length;
                final displaySubCount = childCount > 0 ? childCount : p.subPoolsCount;

                return StatusCard(
                  onTap: () => _openPoolSheet(p),
                  padding: const EdgeInsets.all(AppSpace.x4),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(child: Text(p.name, style: Theme.of(context).textTheme.titleMedium)),
                          Text(p.cidr, style: AppText.mono(context, size: 12, color: c.textMuted)),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x2),
                      Wrap(
                        spacing: AppSpace.x2,
                        runSpacing: AppSpace.x1,
                        children: [
                          StatusPill(label: p.poolType.toUpperCase(), tone: OrbiTone.neutral, compact: true),
                          if (displaySubCount > 0)
                            StatusPill(
                              label: '$displaySubCount Sub-Pool${displaySubCount == 1 ? '' : 's'}',
                              tone: OrbiTone.accent,
                              compact: true,
                            ),
                          if (p.gateway.isNotEmpty)
                            StatusPill(label: 'GW ${p.gateway}', tone: OrbiTone.info, compact: true),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x3),
                      ProportionalBar(
                        height: 10,
                        segments: [
                          ProportionalSegment(count: p.used, color: c.accentFill, label: 'Used'),
                          ProportionalSegment(count: p.reserved, color: c.warn, label: 'Reserved'),
                          ProportionalSegment(count: p.free, color: c.ok, label: 'Free'),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x2),
                      Text(
                        'Used ${p.used}  |  Reserved ${p.reserved}  |  Free ${p.free}',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                );
              },
            ),
    );
  }

  Widget _buildSubPoolsList(BuildContext context, OrbiColors c) {
    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: _load,
      child: _subPools.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(
                  icon: Icons.account_tree_outlined,
                  title: 'No sub-pools',
                  message: 'Carve sub-pools inside a parent IP pool from the web portal.',
                ),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: _subPools.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x3),
              itemBuilder: (context, idx) {
                final sp = _subPools[idx];
                return StatusCard(
                  onTap: () => _openSubPoolSheet(sp),
                  padding: const EdgeInsets.all(AppSpace.x4),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(child: Text(sp.name, style: Theme.of(context).textTheme.titleMedium)),
                          Text(sp.cidr, style: AppText.mono(context, size: 12, color: c.textMuted)),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x2),
                      Wrap(
                        spacing: AppSpace.x2,
                        runSpacing: AppSpace.x1,
                        children: [
                          StatusPill(label: sp.purpose, tone: OrbiTone.accent, compact: true),
                          if (sp.vlanId != null)
                            StatusPill(label: 'VLAN ${sp.vlanId}', tone: OrbiTone.info, compact: true),
                          StatusPill(label: 'Parent: ${sp.poolName}', tone: OrbiTone.neutral, compact: true),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x3),
                      ProportionalBar(
                        height: 10,
                        segments: [
                          ProportionalSegment(count: sp.usedIps, color: c.accentFill, label: 'Used'),
                          ProportionalSegment(count: sp.availableIps, color: c.ok, label: 'Free'),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x2),
                      Text(
                        'Used ${sp.usedIps}  |  Free ${sp.availableIps}  |  Total ${sp.totalIps}',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                );
              },
            ),
    );
  }
}

class _PoolHeatmapBody extends ConsumerStatefulWidget {
  const _PoolHeatmapBody({
    required this.isSubPool,
    required this.targetId,
    this.childSubPools = const <IpamSubPool>[],
    this.onOpenSubPool,
  });

  final bool isSubPool;
  final int targetId;
  final List<IpamSubPool> childSubPools;
  final ValueChanged<IpamSubPool>? onOpenSubPool;

  @override
  ConsumerState<_PoolHeatmapBody> createState() => _PoolHeatmapBodyState();
}

class _PoolHeatmapBodyState extends ConsumerState<_PoolHeatmapBody> {
  List<IpAllocationSlot> _slots = const <IpAllocationSlot>[];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final repo = ref.read(toolsRepositoryProvider);
      final list = widget.isSubPool
          ? await repo.fetchSubPoolAllocations(widget.targetId)
          : await repo.fetchPoolAllocations(widget.targetId);
      if (mounted) {
        setState(() {
          _slots = list;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final nextFree = _slots.where((s) => s.status == 'free').firstOrNull;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (widget.childSubPools.isNotEmpty) ...[
          Text('Sub-Pools (${widget.childSubPools.length})', style: Theme.of(context).textTheme.labelMedium),
          const SizedBox(height: AppSpace.x2),
          for (final sp in widget.childSubPools) ...[
            StatusCard(
              onTap: widget.onOpenSubPool != null ? () => widget.onOpenSubPool!(sp) : null,
              padding: const EdgeInsets.all(AppSpace.x3),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(sp.name, style: Theme.of(context).textTheme.bodyLarge),
                        Text(
                          '${sp.cidr}  |  ${sp.purpose}${sp.vlanId != null ? '  |  VLAN ${sp.vlanId}' : ''}',
                          style: AppText.mono(context, size: 11, color: c.textMuted),
                        ),
                      ],
                    ),
                  ),
                  Text(
                    '${sp.usedIps}/${sp.totalIps}',
                    style: AppText.mono(context, size: 12, color: c.accentText),
                  ),
                ],
              ),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
          const SizedBox(height: AppSpace.x2),
        ],
        if (nextFree != null) ...[
          AppButton(
            label: 'Copy Next Free: ${nextFree.ip}',
            icon: Icons.copy_rounded,
            expand: true,
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: nextFree.ip));
              if (context.mounted) AppSnack.showSuccess(context, 'Copied ${nextFree.ip}');
            },
          ),
          const SizedBox(height: AppSpace.x3),
        ],
        if (_loading)
          const SkeletonShimmer(height: 120)
        else if (_slots.isEmpty)
          const EmptyState(icon: Icons.grid_view_rounded, title: 'No allocation slots', message: 'Pool detail returned zero addresses.')
        else ...[
          Text('8-Column Subnet Heatmap (${_slots.length} IPs)', style: Theme.of(context).textTheme.labelMedium),
          const SizedBox(height: AppSpace.x2),
          GridView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 8,
              mainAxisSpacing: 4,
              crossAxisSpacing: 4,
              childAspectRatio: 1.15,
            ),
            itemCount: _slots.length.clamp(0, 256),
            itemBuilder: (context, idx) {
              final s = _slots[idx];
              final lastOctet = s.ip.split('.').last;
              final Color bg;
              final Color fg;
              if (s.status == 'used') {
                bg = c.accentSoft;
                fg = c.accentText;
              } else if (s.status == 'reserved' || s.status == 'gateway') {
                bg = c.warnSoft;
                fg = c.warnText;
              } else {
                bg = c.okSoft;
                fg = c.okText;
              }
              return InkWell(
                borderRadius: AppRadius.smAll,
                onTap: () => AppSnack.showInfo(
                  context,
                  '${s.ip} - ${s.status.toUpperCase()}${s.label.isNotEmpty ? ' (${s.label})' : ''}',
                ),
                child: Container(
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: bg,
                    borderRadius: AppRadius.smAll,
                    border: Border.all(color: fg.withValues(alpha: 0.4)),
                  ),
                  child: Text(
                    lastOctet,
                    style: AppText.mono(context, size: 12, color: fg),
                  ),
                ),
              );
            },
          ),
          const SizedBox(height: AppSpace.x2),
          Text('Green: Free  |  Violet: Used  |  Amber: Reserved/GW', style: Theme.of(context).textTheme.bodySmall),
        ],
      ],
    );
  }
}
