import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import '../auth/auth_controller.dart';
import 'tools_repository.dart';

class DiscoveryPage extends ConsumerStatefulWidget {
  const DiscoveryPage({super.key});

  @override
  ConsumerState<DiscoveryPage> createState() => _DiscoveryPageState();
}

class _DiscoveryPageState extends ConsumerState<DiscoveryPage> {
  List<Map<String, Object?>> _devices = const <Map<String, Object?>>[];
  List<Map<String, Object?>> _jobs = const <Map<String, Object?>>[];
  List<Map<String, Object?>> _links = const <Map<String, Object?>>[];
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
      final results = await Future.wait([
        repo.fetchDiscoveredDevices(),
        repo.fetchDiscoveryJobs(),
        repo.fetchTopologyLinks(),
      ]);
      if (!mounted) return;
      setState(() {
        _devices = results[0];
        _jobs = results[1];
        _links = results[2];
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
          bottom: TabBar(
            labelColor: c.accentText,
            unselectedLabelColor: c.textSecondary,
            indicatorColor: c.accentFill,
            tabs: [
              Tab(text: 'Devices (${_devices.length})'),
              Tab(text: 'Jobs (${_jobs.length})'),
              Tab(text: 'Topology (${_links.length})'),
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
                    children: [
                      _DevicesTab(
                        devices: _devices,
                        canWrite: canWrite,
                        adoptingIds: _adoptingIds,
                        onAdopt: _adopt,
                        onRefresh: _load,
                      ),
                      _JobsTab(jobs: _jobs, onRefresh: _load),
                      _TopologyTab(links: _links, onRefresh: _load),
                    ],
                  ),
      ),
    );
  }
}

class _DevicesTab extends StatelessWidget {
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
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: onRefresh,
      child: devices.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(
                  icon: Icons.radar_rounded,
                  title: 'No discovered nodes',
                  message: 'Run a discovery job from the web portal to scan subnets.',
                ),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: devices.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
              itemBuilder: (context, idx) {
                final d = devices[idx];
                final id = int.tryParse((d['id'] ?? '').toString()) ?? 0;
                final ip = (d['ip_address'] ?? d['ip'] ?? '--').toString();
                final host = (d['hostname'] ?? d['sys_name'] ?? d['name'] ?? ip).toString();
                final vendor = (d['vendor'] ?? d['device_type'] ?? 'Unknown').toString();
                final adopted = d['is_monitored'] == true ||
                    d['imported'] == true ||
                    (d['status'] ?? '').toString().toLowerCase() == 'imported';
                final busy = adoptingIds.contains(id);

                return StatusCard(
                  padding: const EdgeInsets.all(AppSpace.x3),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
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
                        if (canWrite)
                          AppButton(
                            label: 'Adopt to Monitoring',
                            icon: Icons.add_circle_outline_rounded,
                            loading: busy,
                            expand: true,
                            onPressed: busy ? null : () => unawaited(onAdopt(id, host)),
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
    );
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

class _TopologyTab extends StatelessWidget {
  const _TopologyTab({required this.links, required this.onRefresh});

  final List<Map<String, Object?>> links;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: onRefresh,
      child: links.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(
                  icon: Icons.hub_outlined,
                  title: 'No neighbor links',
                  message: 'LLDP/CDP hop-by-hop links appear after discovery runs.',
                ),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: links.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
              itemBuilder: (context, idx) {
                final l = links[idx];
                final src = (l['source_name'] ?? l['source'] ?? l['from'] ?? 'Node A').toString();
                final dst = (l['target_name'] ?? l['target'] ?? l['to'] ?? 'Node B').toString();
                final localPort = (l['local_port'] ?? l['source_port'] ?? '--').toString();
                final remotePort = (l['remote_port'] ?? l['target_port'] ?? '--').toString();
                final proto = (l['protocol'] ?? '').toString().toUpperCase();

                return StatusCard(
                  padding: const EdgeInsets.all(AppSpace.x3),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(child: Text(src, style: text.bodyMedium, maxLines: 1, overflow: TextOverflow.ellipsis)),
                          Padding(
                            padding: const EdgeInsets.symmetric(horizontal: AppSpace.x2),
                            child: Icon(Icons.compare_arrows_rounded, size: 18, color: c.accentText),
                          ),
                          Expanded(
                            child: Text(
                              dst,
                              style: text.bodyMedium,
                              textAlign: TextAlign.end,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x2),
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              '$localPort <-> $remotePort',
                              style: AppText.mono(context, size: 12, color: c.textMuted),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          if (proto.isNotEmpty) StatusPill(label: proto, tone: OrbiTone.neutral, compact: true),
                        ],
                      ),
                    ],
                  ),
                );
              },
            ),
    );
  }
}
