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
  final TextEditingController _searchCtrl = TextEditingController();
  List<IpamPool> _pools = const <IpamPool>[];
  List<IpamSubPool> _subPools = const <IpamSubPool>[];
  bool _loading = true;
  AppFailure? _failure;
  String _searchQuery = '';
  String _poolTypeFilter = 'all';
  String _subPurposeFilter = 'all';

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
      _loading = _pools.isEmpty && _subPools.isEmpty;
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

  void _openPoolExplorer(IpamPool pool) {
    final children = _subPools.where((sp) => sp.poolId == pool.id).toList();
    unawaited(
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => _SubnetExplorerPage(
            title: pool.name,
            cidr: pool.cidr,
            subtitleParts: [
              if (pool.poolType.isNotEmpty) pool.poolType.toUpperCase(),
              if (pool.vlanId != null) 'VLAN ${pool.vlanId}',
              if (pool.gateway.isNotEmpty) 'GW ${pool.gateway}',
            ],
            isSubPool: false,
            targetId: pool.id,
            childSubPools: children,
            onOpenSubPool: (sp) => _openSubPoolExplorer(sp),
          ),
        ),
      ),
    );
  }

  void _openSubPoolExplorer(IpamSubPool sp) {
    unawaited(
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => _SubnetExplorerPage(
            title: sp.name,
            cidr: sp.cidr,
            subtitleParts: [
              if (sp.purpose.isNotEmpty) sp.purpose,
              if (sp.vlanId != null) 'VLAN ${sp.vlanId}',
              if (sp.gateway.isNotEmpty) 'GW ${sp.gateway}',
            ],
            isSubPool: true,
            targetId: sp.id,
          ),
        ),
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
              constraints: const BoxConstraints(
                minWidth: AppSpace.tapMin,
                minHeight: AppSpace.tapMin,
              ),
              icon: const Icon(Icons.refresh_rounded, size: 21),
              onPressed: () => unawaited(_load()),
            ),
          ],
          bottom: PreferredSize(
            preferredSize: const Size.fromHeight(44),
            child: Container(
              decoration: BoxDecoration(
                border: Border(bottom: BorderSide(color: c.border, width: 1)),
              ),
              child: TabBar(
                labelColor: c.accentText,
                unselectedLabelColor: c.textMuted,
                indicatorColor: c.accentFill,
                indicatorWeight: 2.5,
                dividerColor: Colors.transparent,
                labelStyle: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
                unselectedLabelStyle: const TextStyle(fontSize: 13, fontWeight: FontWeight.w500),
                tabs: [
                  Tab(height: 44, text: 'Pools (${_pools.length})'),
                  Tab(height: 44, text: 'Sub-Pools (${_subPools.length})'),
                ],
              ),
            ),
          ),
        ),
        body: _loading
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
                : TabBarView(
                    children: [
                      _buildPoolsTab(context, c),
                      _buildSubPoolsTab(context, c),
                    ],
                  ),
      ),
    );
  }

  Widget _buildPoolsTab(BuildContext context, OrbiColors c) {
    final totalIps = _pools.fold<int>(0, (acc, p) => acc + p.total);
    final totalUsed = _pools.fold<int>(0, (acc, p) => acc + p.used);
    final totalFree = _pools.fold<int>(0, (acc, p) => acc + p.free);
    final utilPct = totalIps > 0 ? (totalUsed / totalIps * 100) : 0.0;

    final availableTypes = <String>{
      for (final p in _pools)
        if (p.poolType.trim().isNotEmpty) p.poolType.trim().toLowerCase(),
    }.toList()
      ..sort();

    final q = _searchQuery.trim().toLowerCase();
    final filtered = _pools.where((p) {
      if (_poolTypeFilter != 'all' && p.poolType.trim().toLowerCase() != _poolTypeFilter) {
        return false;
      }
      if (q.isEmpty) return true;
      return p.name.toLowerCase().contains(q) ||
          p.cidr.toLowerCase().contains(q) ||
          p.gateway.toLowerCase().contains(q) ||
          p.poolType.toLowerCase().contains(q) ||
          (p.vlanId != null && 'vlan ${p.vlanId}'.contains(q));
    }).toList();

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: _load,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x3, AppSpace.x4, AppSpace.x8),
        children: [
          if (_pools.isNotEmpty) ...[
            _IpamSummaryStrip(
              stats: [
                _IpamStat(label: 'TOTAL', value: _compactInt(totalIps), color: c.textPrimary),
                _IpamStat(label: 'USED', value: _compactInt(totalUsed), color: const Color(0xFF6D28D9)),
                _IpamStat(label: 'FREE', value: _compactInt(totalFree), color: const Color(0xFF059669)),
                _IpamStat(
                  label: 'UTIL',
                  value: '${utilPct.round()}%',
                  color: _utilizationColor(utilPct),
                ),
              ],
            ),
            const SizedBox(height: AppSpace.x3),
            AppSearchBar(
              controller: _searchCtrl,
              hintText: 'Search pool name, CIDR, gateway, VLAN...',
              onChanged: (v) => setState(() => _searchQuery = v),
            ),
            if (availableTypes.length > 1) ...[
              const SizedBox(height: 10),
              _CompactChipRow(
                selected: _poolTypeFilter,
                options: [
                  const _ChipOption(value: 'all', label: 'All'),
                  for (final t in availableTypes)
                    _ChipOption(value: t, label: _titleCase(t)),
                ],
                onSelected: (v) => setState(() => _poolTypeFilter = v),
              ),
            ],
            const SizedBox(height: AppSpace.x3),
          ],
          if (_pools.isEmpty)
            const Padding(
              padding: EdgeInsets.only(top: 40),
              child: EmptyState(
                icon: Icons.lan_outlined,
                title: 'No IP pools',
                message: 'Add IPv4/IPv6 pools in the web portal.',
              ),
            )
          else if (filtered.isEmpty)
            const Padding(
              padding: EdgeInsets.only(top: 40),
              child: EmptyState(
                icon: Icons.search_off_rounded,
                title: 'No matching pools',
                message: 'Adjust search text or type filter.',
              ),
            )
          else
            for (final p in filtered) ...[
              _IpPoolCard(
                pool: p,
                childSubPoolCount: _subPools.where((sp) => sp.poolId == p.id).length,
                onTap: () => _openPoolExplorer(p),
              ),
              const SizedBox(height: AppSpace.x3),
            ],
        ],
      ),
    );
  }

  Widget _buildSubPoolsTab(BuildContext context, OrbiColors c) {
    final totalIps = _subPools.fold<int>(0, (acc, sp) => acc + sp.totalIps);
    final totalUsed = _subPools.fold<int>(0, (acc, sp) => acc + sp.usedIps);
    final totalFree = _subPools.fold<int>(0, (acc, sp) => acc + sp.availableIps);
    final utilPct = totalIps > 0 ? (totalUsed / totalIps * 100) : 0.0;

    final purposes = <String>{
      for (final sp in _subPools)
        if (sp.purpose.trim().isNotEmpty) sp.purpose.trim(),
    }.toList()
      ..sort();

    final q = _searchQuery.trim().toLowerCase();
    final filtered = _subPools.where((sp) {
      if (_subPurposeFilter != 'all' && sp.purpose.trim() != _subPurposeFilter) {
        return false;
      }
      if (q.isEmpty) return true;
      return sp.name.toLowerCase().contains(q) ||
          sp.cidr.toLowerCase().contains(q) ||
          sp.poolName.toLowerCase().contains(q) ||
          sp.purpose.toLowerCase().contains(q) ||
          (sp.vlanId != null && 'vlan ${sp.vlanId}'.contains(q));
    }).toList();

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: _load,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x3, AppSpace.x4, AppSpace.x8),
        children: [
          if (_subPools.isNotEmpty) ...[
            _IpamSummaryStrip(
              stats: [
                _IpamStat(label: 'TOTAL', value: _compactInt(totalIps), color: c.textPrimary),
                _IpamStat(label: 'USED', value: _compactInt(totalUsed), color: const Color(0xFF0D9488)),
                _IpamStat(label: 'FREE', value: _compactInt(totalFree), color: const Color(0xFF059669)),
                _IpamStat(
                  label: 'UTIL',
                  value: '${utilPct.round()}%',
                  color: _utilizationColor(utilPct),
                ),
              ],
            ),
            const SizedBox(height: AppSpace.x3),
            AppSearchBar(
              controller: _searchCtrl,
              hintText: 'Search sub-pool, CIDR, purpose, parent...',
              onChanged: (v) => setState(() => _searchQuery = v),
            ),
            if (purposes.length > 1) ...[
              const SizedBox(height: 10),
              _CompactChipRow(
                selected: _subPurposeFilter,
                options: [
                  const _ChipOption(value: 'all', label: 'All'),
                  for (final purpose in purposes.take(6))
                    _ChipOption(value: purpose, label: purpose),
                ],
                onSelected: (v) => setState(() => _subPurposeFilter = v),
              ),
            ],
            const SizedBox(height: AppSpace.x3),
          ],
          if (_subPools.isEmpty)
            const Padding(
              padding: EdgeInsets.only(top: 40),
              child: EmptyState(
                icon: Icons.account_tree_outlined,
                title: 'No sub-pools',
                message: 'Carve sub-pools inside a parent IP pool from the web portal.',
              ),
            )
          else if (filtered.isEmpty)
            const Padding(
              padding: EdgeInsets.only(top: 40),
              child: EmptyState(
                icon: Icons.search_off_rounded,
                title: 'No matching sub-pools',
                message: 'Adjust search text or purpose filter.',
              ),
            )
          else
            for (final sp in filtered) ...[
              _IpSubPoolCard(
                subPool: sp,
                onTap: () => _openSubPoolExplorer(sp),
              ),
              const SizedBox(height: AppSpace.x3),
            ],
        ],
      ),
    );
  }
}

class _IpamStat {
  const _IpamStat({
    required this.label,
    required this.value,
    required this.color,
  });

  final String label;
  final String value;
  final Color color;
}

class _IpamSummaryStrip extends StatelessWidget {
  const _IpamSummaryStrip({required this.stats});
  final List<_IpamStat> stats;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Container(
      decoration: BoxDecoration(
        color: c.bgSurface,
        borderRadius: AppRadius.lgAll,
        border: Border.all(color: c.border),
      ),
      padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 6),
      child: IntrinsicHeight(
        child: Row(
          children: [
            for (var i = 0; i < stats.length; i++) ...[
              if (i > 0) VerticalDivider(width: 1, thickness: 1, color: c.border),
              Expanded(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      stats[i].value,
                      style: AppText.mono(
                        context,
                        size: 17.5,
                        weight: FontWeight.w800,
                        color: stats[i].color,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      stats[i].label,
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.45,
                        color: c.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ChipOption {
  const _ChipOption({required this.value, required this.label});
  final String value;
  final String label;
}

class _CompactChipRow extends StatelessWidget {
  const _CompactChipRow({
    required this.selected,
    required this.options,
    required this.onSelected,
  });

  final String selected;
  final List<_ChipOption> options;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: [
          for (final opt in options) ...[
            Material(
              color: opt.value == selected ? const Color(0xFF6D28D9) : c.bgSurface,
              borderRadius: AppRadius.pill,
              child: InkWell(
                borderRadius: AppRadius.pill,
                onTap: () => onSelected(opt.value),
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6.5),
                  decoration: BoxDecoration(
                    borderRadius: AppRadius.pill,
                    border: Border.all(
                      color: opt.value == selected ? const Color(0xFF6D28D9) : c.border,
                    ),
                  ),
                  child: Text(
                    opt.label,
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: opt.value == selected ? FontWeight.w700 : FontWeight.w600,
                      color: opt.value == selected ? Colors.white : c.textSecondary,
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(width: 7),
          ],
        ],
      ),
    );
  }
}

class _IpPoolCard extends StatelessWidget {
  const _IpPoolCard({
    required this.pool,
    required this.childSubPoolCount,
    required this.onTap,
  });

  final IpamPool pool;
  final int childSubPoolCount;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final displaySubCount = childSubPoolCount > 0 ? childSubPoolCount : pool.subPoolsCount;
    final utilPct = pool.total > 0 ? (pool.used / pool.total * 100) : 0.0;
    final utilColor = _utilizationColor(utilPct);
    final isPublic = pool.poolType.toLowerCase().contains('pub');
    final badgeColor = isPublic ? const Color(0xFF6D28D9) : const Color(0xFF0284C7);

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
              color: utilPct >= 90 ? const Color(0xFFDC2626).withValues(alpha: 0.4) : c.border,
            ),
            boxShadow: isDark
                ? null
                : [
                    BoxShadow(
                      color: const Color(0xFF0F172A).withValues(alpha: 0.03),
                      blurRadius: 8,
                      offset: const Offset(0, 2),
                    ),
                  ],
          ),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 4, color: utilColor),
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
                              width: 40,
                              height: 40,
                              decoration: BoxDecoration(
                                color: badgeColor,
                                borderRadius: AppRadius.mdAll,
                              ),
                              child: Icon(
                                isPublic ? Icons.public_rounded : Icons.lan_rounded,
                                size: 20,
                                color: Colors.white,
                              ),
                            ),
                            const SizedBox(width: 11),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    pool.name,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                                          fontWeight: FontWeight.w700,
                                          fontSize: 15,
                                        ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    pool.cidr,
                                    style: AppText.mono(
                                      context,
                                      size: 12,
                                      weight: FontWeight.w600,
                                      color: c.textSecondary,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                              decoration: BoxDecoration(
                                color: utilColor.withValues(alpha: isDark ? 0.2 : 0.1),
                                borderRadius: AppRadius.pill,
                              ),
                              child: Text(
                                '${utilPct.round()}% used',
                                style: AppText.mono(
                                  context,
                                  size: 11,
                                  weight: FontWeight.w700,
                                  color: utilColor,
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 9),
                        Wrap(
                          spacing: 6,
                          runSpacing: 5,
                          children: [
                            _IpamTag(
                              label: pool.poolType.toUpperCase(),
                              color: badgeColor,
                            ),
                            if (displaySubCount > 0)
                              _IpamTag(
                                label: '$displaySubCount Sub-Pool${displaySubCount == 1 ? '' : 's'}',
                                color: const Color(0xFF0D9488),
                              ),
                            if (pool.vlanId != null)
                              _IpamTag(
                                label: 'VLAN ${pool.vlanId}',
                                color: const Color(0xFF0284C7),
                              ),
                            if (pool.gateway.isNotEmpty)
                              _IpamTag(
                                label: 'GW ${pool.gateway}',
                                color: isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569),
                              ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        ProportionalBar(
                          height: 6,
                          segments: [
                            ProportionalSegment(count: pool.used, color: const Color(0xFF6D28D9), label: 'Used'),
                            ProportionalSegment(count: pool.reserved, color: const Color(0xFFD97706), label: 'Reserved'),
                            ProportionalSegment(count: pool.free, color: const Color(0xFF059669), label: 'Free'),
                          ],
                        ),
                        const SizedBox(height: 8),
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                'Used ${pool.used}  |  Reserved ${pool.reserved}  |  Free ${pool.free}',
                                style: AppText.mono(context, size: 11.5, color: c.textMuted),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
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

class _IpSubPoolCard extends StatelessWidget {
  const _IpSubPoolCard({
    required this.subPool,
    required this.onTap,
  });

  final IpamSubPool subPool;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final utilPct = subPool.totalIps > 0 ? (subPool.usedIps / subPool.totalIps * 100) : 0.0;
    final utilColor = _utilizationColor(utilPct);
    const badgeColor = Color(0xFF0D9488);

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
              color: utilPct >= 90 ? const Color(0xFFDC2626).withValues(alpha: 0.4) : c.border,
            ),
            boxShadow: isDark
                ? null
                : [
                    BoxShadow(
                      color: const Color(0xFF0F172A).withValues(alpha: 0.03),
                      blurRadius: 8,
                      offset: const Offset(0, 2),
                    ),
                  ],
          ),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 4, color: utilColor),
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
                              width: 40,
                              height: 40,
                              decoration: BoxDecoration(
                                color: badgeColor,
                                borderRadius: AppRadius.mdAll,
                              ),
                              child: const Icon(
                                Icons.account_tree_rounded,
                                size: 20,
                                color: Colors.white,
                              ),
                            ),
                            const SizedBox(width: 11),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    subPool.name,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                                          fontWeight: FontWeight.w700,
                                          fontSize: 15,
                                        ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    subPool.cidr,
                                    style: AppText.mono(
                                      context,
                                      size: 12,
                                      weight: FontWeight.w600,
                                      color: c.textSecondary,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                              decoration: BoxDecoration(
                                color: utilColor.withValues(alpha: isDark ? 0.2 : 0.1),
                                borderRadius: AppRadius.pill,
                              ),
                              child: Text(
                                '${utilPct.round()}% used',
                                style: AppText.mono(
                                  context,
                                  size: 11,
                                  weight: FontWeight.w700,
                                  color: utilColor,
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 9),
                        Wrap(
                          spacing: 6,
                          runSpacing: 5,
                          children: [
                            _IpamTag(label: subPool.purpose, color: badgeColor),
                            if (subPool.vlanId != null)
                              _IpamTag(label: 'VLAN ${subPool.vlanId}', color: const Color(0xFF0284C7)),
                            _IpamTag(
                              label: subPool.poolName,
                              color: isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        ProportionalBar(
                          height: 6,
                          segments: [
                            ProportionalSegment(count: subPool.usedIps, color: badgeColor, label: 'Used'),
                            ProportionalSegment(count: subPool.availableIps, color: const Color(0xFF059669), label: 'Free'),
                          ],
                        ),
                        const SizedBox(height: 8),
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                'Used ${subPool.usedIps}  |  Free ${subPool.availableIps}  |  Total ${subPool.totalIps}',
                                style: AppText.mono(context, size: 11.5, color: c.textMuted),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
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

class _IpamTag extends StatelessWidget {
  const _IpamTag({required this.label, required this.color});
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2.5),
      decoration: BoxDecoration(
        color: color.withValues(alpha: isDark ? 0.2 : 0.09),
        borderRadius: AppRadius.smAll,
        border: Border.all(
          color: color.withValues(alpha: isDark ? 0.35 : 0.18),
          width: 0.8,
        ),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 10.5,
          fontWeight: FontWeight.w700,
          letterSpacing: 0.2,
          color: color,
        ),
      ),
    );
  }
}

class _SubnetExplorerPage extends ConsumerStatefulWidget {
  const _SubnetExplorerPage({
    required this.title,
    required this.cidr,
    required this.subtitleParts,
    required this.isSubPool,
    required this.targetId,
    this.childSubPools = const <IpamSubPool>[],
    this.onOpenSubPool,
  });

  final String title;
  final String cidr;
  final List<String> subtitleParts;
  final bool isSubPool;
  final int targetId;
  final List<IpamSubPool> childSubPools;
  final ValueChanged<IpamSubPool>? onOpenSubPool;

  @override
  ConsumerState<_SubnetExplorerPage> createState() => _SubnetExplorerPageState();
}

class _SubnetExplorerPageState extends ConsumerState<_SubnetExplorerPage> {
  final TextEditingController _searchCtrl = TextEditingController();
  List<IpAllocationSlot> _slots = const <IpAllocationSlot>[];
  bool _loading = true;
  String? _error;
  bool _gridMode = false; // List view is cleaner & shows owner labels directly on mobile!
  String _statusFilter = 'all'; // all, free, used, reserved
  String _query = '';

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
      _error = null;
    });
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
    } on AppFailure catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _error = 'Unable to load subnet allocations.';
          _loading = false;
        });
      }
    }
  }

  void _inspectSlot(IpAllocationSlot slot) {
    final color = _slotColor(slot.status);
    AppBottomSheet.show<void>(
      context: context,
      title: slot.ip,
      subtitle: slot.status.toUpperCase(),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: context.orbi.bgSurface,
              borderRadius: AppRadius.mdAll,
              border: Border.all(color: context.orbi.border),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Container(
                      width: 8,
                      height: 8,
                      decoration: BoxDecoration(color: color, shape: BoxShape.circle),
                    ),
                    const SizedBox(width: 7),
                    Text(
                      slot.status.toUpperCase(),
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w800, color: color),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(
                  'Assigned To',
                  style: TextStyle(fontSize: 11, color: context.orbi.textMuted, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 2),
                Text(
                  slot.label.trim().isNotEmpty ? slot.label.trim() : (slot.status == 'free' ? 'Available for assignment' : 'No label recorded'),
                  style: Theme.of(context).textTheme.bodyLarge?.copyWith(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 10),
                Text(
                  'Subnet',
                  style: TextStyle(fontSize: 11, color: context.orbi.textMuted, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 2),
                Text(widget.cidr, style: AppText.mono(context, size: 13, color: context.orbi.textSecondary)),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),
          AppButton(
            label: 'Copy ${slot.ip}',
            icon: Icons.copy_rounded,
            expand: true,
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: slot.ip));
              if (!mounted) return;
              Navigator.of(context).pop();
              AppSnack.showSuccess(context, 'Copied ${slot.ip}');
            },
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final freeSlots = _slots.where((s) => s.status == 'free').toList();
    final usedCount = _slots.where((s) => s.status == 'used').length;
    final reservedCount = _slots.where((s) => s.status == 'reserved' || s.status == 'gateway').length;
    final nextFree = freeSlots.firstOrNull;

    final q = _query.trim().toLowerCase();
    final filtered = _slots.where((s) {
      if (_statusFilter == 'free' && s.status != 'free') return false;
      if (_statusFilter == 'used' && s.status != 'used') return false;
      if (_statusFilter == 'reserved' && s.status != 'reserved' && s.status != 'gateway') return false;
      if (q.isEmpty) return true;
      return s.ip.toLowerCase().contains(q) || s.label.toLowerCase().contains(q);
    }).toList();

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        titleSpacing: 0,
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              widget.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
            ),
            Text(
              [widget.cidr, ...widget.subtitleParts].join(' · '),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: AppText.mono(context, size: 11, color: c.textMuted),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: _gridMode ? 'Switch to list view' : 'Switch to subnet grid',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: Icon(_gridMode ? Icons.view_list_rounded : Icons.grid_view_rounded, size: 21),
            onPressed: () => setState(() => _gridMode = !_gridMode),
          ),
        ],
      ),
      body: _loading
          ? ListView(padding: const EdgeInsets.all(AppSpace.x4), children: const [SkeletonCardList(count: 5)])
          : _error != null
              ? ErrorState(message: _error!, onRetry: _load)
              : RefreshIndicator(
                  color: c.accentFill,
                  onRefresh: _load,
                  child: ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x3, AppSpace.x4, AppSpace.x8),
                    children: [
                      if (nextFree != null) ...[
                        _NextFreeBanner(
                          ip: nextFree.ip,
                          onCopy: () async {
                            await Clipboard.setData(ClipboardData(text: nextFree.ip));
                            if (context.mounted) AppSnack.showSuccess(context, 'Copied ${nextFree.ip}');
                          },
                        ),
                        const SizedBox(height: AppSpace.x3),
                      ],

                      if (widget.childSubPools.isNotEmpty) ...[
                        Padding(
                          padding: const EdgeInsets.only(left: 2, bottom: 8),
                          child: Text(
                            'Child Sub-Pools (${widget.childSubPools.length})',
                            style: Theme.of(context).textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700),
                          ),
                        ),
                        Container(
                          clipBehavior: Clip.antiAlias,
                          decoration: BoxDecoration(
                            color: c.bgSurface,
                            borderRadius: AppRadius.lgAll,
                            border: Border.all(color: c.border),
                          ),
                          child: Column(
                            children: [
                              for (var i = 0; i < widget.childSubPools.length; i++) ...[
                                if (i > 0) Divider(height: 1, indent: 14, endIndent: 14, color: c.border),
                                InkWell(
                                  onTap: widget.onOpenSubPool != null
                                      ? () => widget.onOpenSubPool!(widget.childSubPools[i])
                                      : null,
                                  child: Padding(
                                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
                                    child: Row(
                                      children: [
                                        const Icon(Icons.account_tree_rounded, size: 17, color: Color(0xFF0D9488)),
                                        const SizedBox(width: 10),
                                        Expanded(
                                          child: Column(
                                            crossAxisAlignment: CrossAxisAlignment.start,
                                            children: [
                                              Text(
                                                widget.childSubPools[i].name,
                                                style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
                                              ),
                                              Text(
                                                '${widget.childSubPools[i].cidr} · ${widget.childSubPools[i].purpose}',
                                                style: AppText.mono(context, size: 11, color: c.textMuted),
                                              ),
                                            ],
                                          ),
                                        ),
                                        Text(
                                          '${widget.childSubPools[i].usedIps}/${widget.childSubPools[i].totalIps}',
                                          style: AppText.mono(context, size: 12, weight: FontWeight.w700, color: const Color(0xFF0D9488)),
                                        ),
                                        const SizedBox(width: 4),
                                        Icon(Icons.chevron_right_rounded, size: 18, color: c.textMuted),
                                      ],
                                    ),
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpace.x4),
                      ],

                      AppSearchBar(
                        controller: _searchCtrl,
                        hintText: 'Search IP or assigned host/customer...',
                        onChanged: (v) => setState(() => _query = v),
                      ),
                      const SizedBox(height: 10),
                      _CompactChipRow(
                        selected: _statusFilter,
                        options: [
                          _ChipOption(value: 'all', label: 'All (${_slots.length})'),
                          _ChipOption(value: 'free', label: 'Free (${freeSlots.length})'),
                          _ChipOption(value: 'used', label: 'Used ($usedCount)'),
                          _ChipOption(value: 'reserved', label: 'Reserved ($reservedCount)'),
                        ],
                        onSelected: (v) => setState(() => _statusFilter = v),
                      ),
                      const SizedBox(height: AppSpace.x3),

                      if (_slots.isEmpty)
                        const EmptyState(
                          icon: Icons.grid_view_rounded,
                          title: 'No allocation slots',
                          message: 'Pool detail returned zero addresses.',
                        )
                      else if (filtered.isEmpty)
                        const EmptyState(
                          icon: Icons.search_off_rounded,
                          title: 'No matching IPs',
                          message: 'Try a different search or status filter.',
                        )
                      else if (_gridMode) ...[
                        _SubnetLegend(c: c),
                        const SizedBox(height: 10),
                        GridView.builder(
                          shrinkWrap: true,
                          physics: const NeverScrollableScrollPhysics(),
                          gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                            crossAxisCount: 6,
                            mainAxisSpacing: 6,
                            crossAxisSpacing: 6,
                            childAspectRatio: 1.35,
                          ),
                          itemCount: filtered.length.clamp(0, 256),
                          itemBuilder: (context, idx) {
                            final s = filtered[idx];
                            final lastOctet = s.ip.split('.').last;
                            final color = _slotColor(s.status);
                            final isDark = Theme.of(context).brightness == Brightness.dark;
                            return Material(
                              color: color.withValues(alpha: isDark ? 0.22 : 0.11),
                              borderRadius: AppRadius.smAll,
                              child: InkWell(
                                borderRadius: AppRadius.smAll,
                                onTap: () => _inspectSlot(s),
                                child: Container(
                                  alignment: Alignment.center,
                                  decoration: BoxDecoration(
                                    borderRadius: AppRadius.smAll,
                                    border: Border.all(color: color.withValues(alpha: 0.35)),
                                  ),
                                  child: Text(
                                    lastOctet,
                                    style: AppText.mono(
                                      context,
                                      size: 12.5,
                                      weight: FontWeight.w700,
                                      color: color,
                                    ),
                                  ),
                                ),
                              ),
                            );
                          },
                        ),
                      ] else
                        Container(
                          clipBehavior: Clip.antiAlias,
                          decoration: BoxDecoration(
                            color: c.bgSurface,
                            borderRadius: AppRadius.lgAll,
                            border: Border.all(color: c.border),
                          ),
                          child: Column(
                            children: [
                              for (var i = 0; i < filtered.take(150).length; i++) ...[
                                if (i > 0) Divider(height: 1, indent: 14, endIndent: 14, color: c.border),
                                _IpListRow(
                                  slot: filtered[i],
                                  onTap: () => _inspectSlot(filtered[i]),
                                  onCopy: () async {
                                    await Clipboard.setData(ClipboardData(text: filtered[i].ip));
                                    if (context.mounted) {
                                      AppSnack.showSuccess(context, 'Copied ${filtered[i].ip}');
                                    }
                                  },
                                ),
                              ],
                              if (filtered.length > 150)
                                Padding(
                                  padding: const EdgeInsets.all(12),
                                  child: Text(
                                    'Showing 150 of ${filtered.length} IPs. Use search or filters to narrow.',
                                    textAlign: TextAlign.center,
                                    style: TextStyle(fontSize: 11.5, color: c.textMuted),
                                  ),
                                ),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
    );
  }
}

class _NextFreeBanner extends StatelessWidget {
  const _NextFreeBanner({required this.ip, required this.onCopy});
  final String ip;
  final VoidCallback onCopy;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    const green = Color(0xFF059669);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
      decoration: BoxDecoration(
        color: green.withValues(alpha: isDark ? 0.16 : 0.08),
        borderRadius: AppRadius.lgAll,
        border: Border.all(color: green.withValues(alpha: 0.3)),
      ),
      child: Row(
        children: [
          Container(
            width: 34,
            height: 34,
            decoration: BoxDecoration(
              color: green,
              borderRadius: AppRadius.smAll,
            ),
            child: const Icon(Icons.check_circle_outline_rounded, size: 18, color: Colors.white),
          ),
          const SizedBox(width: 11),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'NEXT FREE IP',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 0.5,
                    color: green,
                  ),
                ),
                const SizedBox(height: 1),
                Text(
                  ip,
                  style: AppText.mono(
                    context,
                    size: 14.5,
                    weight: FontWeight.w800,
                    color: context.orbi.textPrimary,
                  ),
                ),
              ],
            ),
          ),
          TextButton.icon(
            onPressed: onCopy,
            icon: const Icon(Icons.copy_rounded, size: 15),
            label: const Text('Copy'),
            style: TextButton.styleFrom(
              foregroundColor: green,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            ),
          ),
        ],
      ),
    );
  }
}

class _SubnetLegend extends StatelessWidget {
  const _SubnetLegend({required this.c});
  final OrbiColors c;

  @override
  Widget build(BuildContext context) {
    Widget item(String label, Color color) => Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(width: 8, height: 8, decoration: BoxDecoration(color: color, shape: BoxShape.circle)),
            const SizedBox(width: 5),
            Text(label, style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: c.textMuted)),
          ],
        );
    return Wrap(
      spacing: 14,
      runSpacing: 6,
      children: [
        item('Free', const Color(0xFF059669)),
        item('Used', const Color(0xFF6D28D9)),
        item('Reserved / GW', const Color(0xFFD97706)),
      ],
    );
  }
}

class _IpListRow extends StatelessWidget {
  const _IpListRow({
    required this.slot,
    required this.onTap,
    required this.onCopy,
  });

  final IpAllocationSlot slot;
  final VoidCallback onTap;
  final VoidCallback onCopy;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final color = _slotColor(slot.status);
    final labelText = slot.label.trim().isNotEmpty
        ? slot.label.trim()
        : (slot.status == 'free' ? 'Available' : slot.status.toUpperCase());

    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        child: Row(
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(color: color, shape: BoxShape.circle),
            ),
            const SizedBox(width: 11),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    slot.ip,
                    style: AppText.mono(
                      context,
                      size: 13.5,
                      weight: FontWeight.w700,
                      color: c.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 1),
                  Text(
                    labelText,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 12,
                      color: slot.label.trim().isNotEmpty ? c.textSecondary : c.textMuted,
                    ),
                  ),
                ],
              ),
            ),
            IconButton(
              tooltip: 'Copy IP',
              visualDensity: VisualDensity.compact,
              icon: Icon(Icons.copy_rounded, size: 16, color: c.textMuted),
              onPressed: onCopy,
            ),
          ],
        ),
      ),
    );
  }
}

Color _utilizationColor(double pct) {
  if (pct >= 90) return const Color(0xFFDC2626);
  if (pct >= 75) return const Color(0xFFD97706);
  return const Color(0xFF059669);
}

Color _slotColor(String status) {
  return switch (status) {
    'used' => const Color(0xFF6D28D9),
    'reserved' || 'gateway' => const Color(0xFFD97706),
    _ => const Color(0xFF059669),
  };
}

String _compactInt(int n) {
  if (n >= 1000000) return '${(n / 1000000).toStringAsFixed(1)}M';
  if (n >= 10000) return '${(n / 1000).toStringAsFixed(1)}k';
  return '$n';
}

String _titleCase(String s) {
  if (s.isEmpty) return s;
  return s[0].toUpperCase() + s.substring(1);
}
