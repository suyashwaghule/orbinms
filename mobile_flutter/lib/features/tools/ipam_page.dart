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
  bool _loading = true;
  AppFailure? _failure;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    setState(() { _loading = true; _failure = null; });
    try {
      final list = await ref.read(toolsRepositoryProvider).fetchIpPools();
      if (mounted) setState(() { _pools = list; _loading = false; });
    } on AppFailure catch (e) {
      if (mounted) setState(() { _failure = e; _loading = false; });
    } catch (_) {
      if (mounted) setState(() { _failure = const UnknownFailure(message: 'Unable to load IP pools.'); _loading = false; });
    }
  }

  void _openPoolSheet(IpamPool pool) {
    AppBottomSheet.show<void>(
      context: context,
      title: pool.name,
      subtitle: '${pool.cidr}${pool.vlanId != null ? ' - VLAN ${pool.vlanId}' : ''}',
      child: _PoolHeatmapBody(pool: pool),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(title: const Text('IPAM & Subnets')),
      body: RefreshIndicator(
        color: c.accentFill,
        onRefresh: _load,
        child: _loading
            ? ListView(padding: const EdgeInsets.all(AppSpace.x4), children: const [SkeletonCardList(count: 4)])
            : _failure != null
                ? ListView(children: [const SizedBox(height: 48), ErrorState(message: _failure!.message, onRetry: _load)])
                : _pools.isEmpty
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
      ),
    );
  }
}

class _PoolHeatmapBody extends ConsumerStatefulWidget {
  const _PoolHeatmapBody({required this.pool});
  final IpamPool pool;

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
      final list = await ref.read(toolsRepositoryProvider).fetchPoolAllocations(widget.pool.id);
      if (mounted) setState(() { _slots = list; _loading = false; });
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
