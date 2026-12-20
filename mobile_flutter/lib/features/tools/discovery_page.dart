import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import '../auth/auth_controller.dart';
import 'discovery_models.dart';
import 'tools_repository.dart';
import 'topology_canvas.dart';

class DiscoveryPage extends ConsumerStatefulWidget {
  const DiscoveryPage({super.key});

  @override
  ConsumerState<DiscoveryPage> createState() => _DiscoveryPageState();
}

class _DiscoveryPageState extends ConsumerState<DiscoveryPage> {
  List<Map<String, Object?>> _devices = const <Map<String, Object?>>[];
  List<Map<String, Object?>> _jobs = const <Map<String, Object?>>[];
  TopologyGraph _topology = const TopologyGraph();
  bool _loading = true;
  AppFailure? _failure;
  final Set<int> _adoptingIds = <int>{};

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
        repo.fetchDiscoveredDevices(),
        repo.fetchDiscoveryJobs(),
        repo.fetchTopologyGraph(includeMonitored: true),
      ]);
      if (!mounted) return;
      setState(() {
        _devices = results[0] as List<Map<String, Object?>>;
        _jobs = results[1] as List<Map<String, Object?>>;
        _topology = results[2] as TopologyGraph;
        _loading = false;
      });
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
          _failure = const UnknownFailure(message: 'Unable to load discovery data.');
          _loading = false;
        });
      }
    }
  }

  Future<void> _adopt(int id, String label) async {
    final ok = await AppBottomSheet.confirm(
      context: context,
      title: 'Adopt to Monitoring?',
      message: 'Import "$label" into active fleet monitoring.',
      confirmLabel: 'Adopt',
    );
    if (!ok || !mounted) return;
    setState(() => _adoptingIds.add(id));
    try {
      await ref.read(toolsRepositoryProvider).adoptDiscoveredDevice(id);
      if (!mounted) return;
      AppSnack.showSuccess(context, 'Adopted $label into monitoring');
      unawaited(_load());
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Unable to adopt device.');
    } finally {
      if (mounted) setState(() => _adoptingIds.remove(id));
    }
  }

  void _openScanSheet() {
    AppBottomSheet.show<void>(
      context: context,
      title: 'Start Subnet Scan',
      subtitle: 'Launch an authorized ICMP/SNMP discovery job.',
      child: _StartScanSheetBody(onStarted: _load),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final canWrite = ref.watch(authProvider).user?.hasPermission('network:write') ?? false;

    return DefaultTabController(
      length: 3,
      child: Scaffold(
        backgroundColor: c.bgCanvas,
        appBar: AppBar(
          title: const Text('Auto-Discovery'),
          actions: [
            if (canWrite)
              IconButton(
                tooltip: 'Start discovery scan',
                constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
                icon: const Icon(Icons.radar_rounded),
                onPressed: _openScanSheet,
              ),
            IconButton(
              tooltip: 'Refresh',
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
              Tab(text: 'Topology (${_topology.stats.nodeCount})'),
              Tab(text: 'Devices (${_devices.length})'),
              Tab(text: 'Jobs (${_jobs.length})'),
            ],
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
                    physics: const NeverScrollableScrollPhysics(),
                    children: [
                      TopologyExplorerView(
                        graph: _topology,
                        canWrite: canWrite,
                        onAdoptNode: _adopt,
                        onRefresh: _load,
                      ),
                      _DevicesTab(
                        devices: _devices,
                        canWrite: canWrite,
                        adoptingIds: _adoptingIds,
                        onAdopt: _adopt,
                        onRefresh: _load,
                      ),
                      _JobsTab(jobs: _jobs, onRefresh: _load),
                    ],
                  ),
      ),
    );
  }
}

class _StartScanSheetBody extends ConsumerStatefulWidget {
  const _StartScanSheetBody({required this.onStarted});
  final Future<void> Function() onStarted;

  @override
  ConsumerState<_StartScanSheetBody> createState() => _StartScanSheetBodyState();
}

class _StartScanSheetBodyState extends ConsumerState<_StartScanSheetBody> {
  final TextEditingController _subnetCtrl = TextEditingController();
  final TextEditingController _nameCtrl = TextEditingController(text: 'Mobile Discovery Scan');
  bool _starting = false;

  @override
  void dispose() {
    _subnetCtrl.dispose();
    _nameCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final target = _subnetCtrl.text.trim();
    if (target.isEmpty) {
      AppSnack.showError(context, 'Enter a CIDR subnet or IP range (e.g. 10.10.0.0/24).');
      return;
    }
    setState(() => _starting = true);
    try {
      await ref.read(toolsRepositoryProvider).startDiscoveryScan(
            targetSubnet: target,
            scanName: _nameCtrl.text.trim().isEmpty ? 'Mobile Discovery Scan' : _nameCtrl.text.trim(),
          );
      if (!mounted) return;
      AppSnack.showSuccess(context, 'Discovery scan launched for $target');
      unawaited(widget.onStarted());
      Navigator.of(context).maybePop();
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Unable to start discovery scan.');
    } finally {
      if (mounted) setState(() => _starting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        TextField(
          controller: _subnetCtrl,
          decoration: const InputDecoration(
            labelText: 'Target Subnet (CIDR)',
            hintText: '192.168.10.0/24',
          ),
        ),
        const SizedBox(height: AppSpace.x3),
        TextField(
          controller: _nameCtrl,
          decoration: const InputDecoration(labelText: 'Scan Name'),
        ),
        const SizedBox(height: AppSpace.x4),
        AppButton(
          label: 'Launch Scan',
          icon: Icons.radar_rounded,
          loading: _starting,
          expand: true,
          onPressed: _starting ? null : _submit,
        ),
      ],
    );
  }
}

class _DevicesTab extends StatefulWidget {
  const _DevicesTab({
    required this.devices,
    required this.canWrite,
    required this.adoptingIds,
    required this.onAdopt,
    required this.onRefresh,
  });

  final List<Map<String, Object?>> devices;
  final bool canWrite;
  final Set<int> adoptingIds;
  final Future<void> Function(int id, String label) onAdopt;
  final Future<void> Function() onRefresh;

  @override
  State<_DevicesTab> createState() => _DevicesTabState();
}

class _DevicesTabState extends State<_DevicesTab> {
  final TextEditingController _searchCtrl = TextEditingController();
  String _statusFilter = 'ALL';

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final q = _searchCtrl.text.trim().toLowerCase();

    final filtered = widget.devices.where((d) {
      final adopted = d['is_monitored'] == true ||
          d['imported'] == true ||
          (d['status'] ?? '').toString().toLowerCase() == 'imported' ||
          (d['import_status'] ?? '').toString().toUpperCase() == 'IMPORTED';
      if (_statusFilter == 'NEW' && adopted) return false;
      if (_statusFilter == 'MONITORED' && !adopted) return false;
      if (q.isEmpty) return true;
      final hay = '${d['hostname'] ?? ''} ${d['sys_name'] ?? ''} ${d['name'] ?? ''} ${d['ip_address'] ?? ''} ${d['vendor'] ?? ''} ${d['device_type'] ?? ''}'.toLowerCase();
      return hay.contains(q);
    }).toList();

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x3, AppSpace.x4, AppSpace.x2),
          child: Column(
            children: [
              AppSearchBar(
                controller: _searchCtrl,
                hintText: 'Filter discovered devices...',
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: AppSpace.x2),
              AppFilterChips<String>(
                padding: EdgeInsets.zero,
                selected: _statusFilter,
                onSelected: (v) => setState(() => _statusFilter = v),
                items: [
                  AppChipItem(value: 'ALL', label: 'All', count: widget.devices.length),
                  const AppChipItem(value: 'NEW', label: 'New', tone: OrbiTone.info),
                  const AppChipItem(value: 'MONITORED', label: 'Monitored', tone: OrbiTone.ok),
                ],
              ),
            ],
          ),
        ),
        Expanded(
          child: RefreshIndicator(
            color: c.accentFill,
            onRefresh: widget.onRefresh,
            child: filtered.isEmpty
                ? ListView(
                    children: const [
                      SizedBox(height: 48),
                      EmptyState(
                        icon: Icons.radar_rounded,
                        title: 'No matching devices',
                        message: 'Run a discovery job or clear filters to inspect nodes.',
                      ),
                    ],
                  )
                : ListView.separated(
                    padding: const EdgeInsets.all(AppSpace.x4),
                    itemCount: filtered.length,
                    separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
                    itemBuilder: (context, idx) {
                      final d = filtered[idx];
                      final id = int.tryParse((d['id'] ?? '').toString()) ?? 0;
                      final ip = (d['ip_address'] ?? d['ip'] ?? '--').toString();
                      final host = (d['hostname'] ?? d['sys_name'] ?? d['name'] ?? ip).toString();
                      final vendor = (d['vendor'] ?? d['device_type'] ?? 'Unknown').toString();
                      final adopted = d['is_monitored'] == true ||
                          d['imported'] == true ||
                          (d['status'] ?? '').toString().toLowerCase() == 'imported' ||
                          (d['import_status'] ?? '').toString().toUpperCase() == 'IMPORTED';
                      final busy = widget.adoptingIds.contains(id);

                      return StatusCard(
                        padding: const EdgeInsets.all(AppSpace.x3),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Row(
                              children: [
                                CategoryIconTile(icon: _iconForType((d['device_type'] ?? vendor).toString())),
                                const SizedBox(width: AppSpace.x3),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(host, style: text.bodyLarge, maxLines: 1, overflow: TextOverflow.ellipsis),
                                      const SizedBox(height: 2),
                                      Text(
                                        '$ip  |  $vendor',
                                        style: AppText.mono(context, size: 12, color: c.textMuted),
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                    ],
                                  ),
                                ),
                                StatusPill(
                                  label: adopted ? 'MONITORED' : 'NEW',
                                  tone: adopted ? OrbiTone.ok : OrbiTone.info,
                                  compact: true,
                                ),
                              ],
                            ),
                            if (!adopted && id > 0) ...[
                              const SizedBox(height: AppSpace.x3),
                              if (widget.canWrite)
                                AppButton(
                                  label: 'Adopt to Monitoring',
                                  icon: Icons.add_circle_outline_rounded,
                                  loading: busy,
                                  expand: true,
                                  onPressed: busy ? null : () => unawaited(widget.onAdopt(id, host)),
                                )
                              else
                                Text(
                                  'Requires network:write permission to adopt.',
                                  style: text.bodySmall?.copyWith(color: c.textMuted),
                                ),
                            ],
                          ],
                        ),
                      );
                    },
                  ),
          ),
        ),
      ],
    );
  }

  static IconData _iconForType(String raw) {
    final v = raw.toLowerCase();
    if (v.contains('olt')) return Icons.router_rounded;
    if (v.contains('switch')) return Icons.settings_ethernet_rounded;
    if (v.contains('router') || v.contains('mikrotik')) return Icons.device_hub_rounded;
    if (v.contains('fire')) return Icons.shield_outlined;
    if (v.contains('wire') || v.contains('ap')) return Icons.wifi_rounded;
    if (v.contains('ups') || v.contains('power')) return Icons.battery_charging_full_rounded;
    if (v.contains('serv')) return Icons.dns_outlined;
    return Icons.devices_other_rounded;
  }
}

class _JobsTab extends StatelessWidget {
  const _JobsTab({required this.jobs, required this.onRefresh});

  final List<Map<String, Object?>> jobs;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: onRefresh,
      child: jobs.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(
                  icon: Icons.history_rounded,
                  title: 'No discovery jobs',
                  message: 'Recent subnet scan jobs will appear here.',
                ),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: jobs.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
              itemBuilder: (context, idx) {
                final j = jobs[idx];
                final subnet = (j['subnet'] ?? j['target_cidr'] ?? j['name'] ?? 'Scan Job').toString();
                final status = (j['status'] ?? 'UNKNOWN').toString().toUpperCase();
                final found = (j['devices_found'] ?? j['found_count'] ?? '--').toString();
                final started = (j['started_at'] ?? j['created_at'] ?? '--').toString();
                final tone = switch (status) {
                  'COMPLETED' || 'DONE' || 'SUCCESS' => OrbiTone.ok,
                  'RUNNING' || 'PENDING' => OrbiTone.info,
                  'FAILED' || 'ERROR' => OrbiTone.err,
                  _ => OrbiTone.neutral,
                };
                return StatusCard(
                  padding: const EdgeInsets.all(AppSpace.x3),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(subnet, style: AppText.mono(context, size: 13, color: c.textPrimary)),
                            const SizedBox(height: 2),
                            Text('Found: $found  |  $started', style: text.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis),
                          ],
                        ),
                      ),
                      const SizedBox(width: AppSpace.x2),
                      StatusPill(label: status, tone: tone, compact: true),
                    ],
                  ),
                );
              },
            ),
    );
  }
}
