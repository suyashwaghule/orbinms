import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import '../auth/auth_controller.dart';
import 'tools_repository.dart';

class WorkbenchPage extends ConsumerWidget {
  const WorkbenchPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = context.orbi;
    return DefaultTabController(
      length: 5,
      child: Scaffold(
        backgroundColor: c.bgCanvas,
        appBar: AppBar(
          title: const Text('Ops Workbench'),
          bottom: TabBar(
            isScrollable: true,
            tabAlignment: TabAlignment.start,
            labelColor: c.accentText,
            unselectedLabelColor: c.textSecondary,
            indicatorColor: c.accentFill,
            tabs: const [
              Tab(text: 'Traps'),
              Tab(text: 'Syslog'),
              Tab(text: 'Maint'),
              Tab(text: 'MIBs'),
              Tab(text: 'Audit'),
            ],
          ),
        ),
        body: const TabBarView(
          children: [
            _DaemonFeedTab(isSyslog: false),
            _DaemonFeedTab(isSyslog: true),
            _MaintenanceTab(),
            _MibLookupTab(),
            _AuditTab(),
          ],
        ),
      ),
    );
  }
}

class _DaemonFeedTab extends ConsumerStatefulWidget {
  const _DaemonFeedTab({required this.isSyslog});
  final bool isSyslog;

  @override
  ConsumerState<_DaemonFeedTab> createState() => _DaemonFeedTabState();
}

class _DaemonFeedTabState extends ConsumerState<_DaemonFeedTab> {
  bool _enabled = false;
  List<Map<String, Object?>> _items = const <Map<String, Object?>>[];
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
      final res = widget.isSyslog ? await repo.fetchSyslog() : await repo.fetchTraps();
      if (!mounted) return;
      setState(() {
        _enabled = res.enabled;
        _items = res.items;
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
          _failure = UnknownFailure(
            message: widget.isSyslog ? 'Unable to load syslog feed.' : 'Unable to load SNMP traps.',
          );
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final label = widget.isSyslog ? 'Syslog' : 'SNMP Trap';

    return RefreshIndicator(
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
              : ListView(
                  padding: const EdgeInsets.all(AppSpace.x4),
                  children: [
                    if (!_enabled) ...[
                      StatusCard(
                        padding: const EdgeInsets.all(AppSpace.x3),
                        child: Row(
                          children: [
                            Icon(Icons.info_outline_rounded, color: c.warnText, size: 20),
                            const SizedBox(width: AppSpace.x2),
                            Expanded(
                              child: Text(
                                '$label listener daemon is disabled on the server. Live events will appear once enabled.',
                                style: Theme.of(context).textTheme.bodySmall?.copyWith(color: c.warnText),
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: AppSpace.x3),
                    ],
                    if (_items.isEmpty)
                      EmptyState(
                        icon: widget.isSyslog ? Icons.terminal_rounded : Icons.radar_rounded,
                        title: 'No recent $label events',
                        message: _enabled
                            ? 'Listener is active and waiting for incoming messages.'
                            : 'No archived events available.',
                      )
                    else
                      for (final item in _items) ...[
                        _buildEventCard(context, item),
                        const SizedBox(height: AppSpace.x2),
                      ],
                  ],
                ),
    );
  }

  Widget _buildEventCard(BuildContext context, Map<String, Object?> item) {
    final c = context.orbi;
    final src = (item['source_ip'] ?? item['host'] ?? item['device'] ?? '--').toString();
    final msg = (item['message'] ?? item['summary'] ?? item['oid'] ?? item.toString()).toString();
    final ts = (item['timestamp'] ?? item['received_at'] ?? item['created_at'] ?? '').toString();
    final sev = (item['severity'] ?? '').toString().toUpperCase();
    final fullLine = '$ts [$src] ${sev.isNotEmpty ? '($sev) ' : ''}$msg'.trim();

    return StatusCard(
      padding: const EdgeInsets.all(AppSpace.x3),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  src,
                  style: AppText.mono(context, size: 12, color: c.accentText),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              if (sev.isNotEmpty)
                StatusPill(
                  label: sev,
                  tone: (sev.contains('CRIT') || sev.contains('ERR'))
                      ? OrbiTone.err
                      : (sev.contains('WARN') ? OrbiTone.warn : OrbiTone.neutral),
                  compact: true,
                ),
              if (widget.isSyslog)
                IconButton(
                  tooltip: 'Copy line',
                  constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                  padding: EdgeInsets.zero,
                  icon: Icon(Icons.copy_rounded, size: 16, color: c.textMuted),
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: fullLine));
                    if (context.mounted) AppSnack.showSuccess(context, 'Copied syslog line');
                  },
                ),
            ],
          ),
          const SizedBox(height: 4),
          Text(msg, style: AppText.mono(context, size: 12, color: c.textPrimary)),
          if (ts.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(ts, style: AppText.mono(context, size: 11, color: c.textMuted)),
          ],
        ],
      ),
    );
  }
}

class _MaintenanceTab extends ConsumerStatefulWidget {
  const _MaintenanceTab();

  @override
  ConsumerState<_MaintenanceTab> createState() => _MaintenanceTabState();
}

class _MaintenanceTabState extends ConsumerState<_MaintenanceTab> {
  List<Map<String, Object?>> _windows = const <Map<String, Object?>>[];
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
      final list = await ref.read(toolsRepositoryProvider).fetchMaintenanceWindows();
      if (mounted) {
        setState(() {
          _windows = list;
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
          _failure = const UnknownFailure(message: 'Unable to load maintenance windows.');
          _loading = false;
        });
      }
    }
  }

  void _openCreateSheet() {
    AppBottomSheet.show<void>(
      context: context,
      title: 'Schedule Maintenance',
      subtitle: 'Suppresses alerts for the selected scope and duration.',
      child: _CreateMaintenanceBody(onCreated: _load),
    );
  }

  Future<void> _endNow(int id, String label) async {
    final ok = await AppBottomSheet.confirm(
      context: context,
      title: 'End Window Now?',
      message: 'Remove maintenance window "$label" and resume alerting immediately.',
      confirmLabel: 'End Now',
      danger: true,
    );
    if (!ok || !mounted) return;
    try {
      await ref.read(toolsRepositoryProvider).deleteMaintenanceWindow(id);
      if (!mounted) return;
      AppSnack.showSuccess(context, 'Maintenance window ended');
      unawaited(_load());
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Unable to end maintenance window.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final canWrite = ref.watch(authProvider).user?.hasPermission('network:write') ?? false;

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          if (canWrite) ...[
            AppButton(
              label: 'New Maintenance Window',
              icon: Icons.schedule_rounded,
              expand: true,
              onPressed: _openCreateSheet,
            ),
            const SizedBox(height: AppSpace.x3),
          ] else ...[
            Text(
              'Read-only mode: network:write required to manage maintenance windows.',
              style: Theme.of(context).textTheme.bodySmall?.copyWith(color: c.textMuted),
            ),
            const SizedBox(height: AppSpace.x3),
          ],
          if (_loading)
            const SkeletonCardList(count: 3)
          else if (_failure != null)
            ErrorState(message: _failure!.message, onRetry: _load)
          else if (_windows.isEmpty)
            const EmptyState(
              icon: Icons.event_available_rounded,
              title: 'No active windows',
              message: 'No maintenance suppressions are scheduled.',
            )
          else
            for (final w in _windows) ...[
              _buildWindowCard(context, w, canWrite),
              const SizedBox(height: AppSpace.x2),
            ],
        ],
      ),
    );
  }

  Widget _buildWindowCard(BuildContext context, Map<String, Object?> w, bool canWrite) {
    final id = int.tryParse((w['id'] ?? '').toString()) ?? 0;
    final name = (w['name'] ?? w['reason'] ?? 'Maintenance Window').toString();
    final scope = (w['scope'] ?? 'global').toString().toUpperCase();
    final start = (w['start_time'] ?? '--').toString();
    final end = (w['end_time'] ?? '--').toString();
    final text = Theme.of(context).textTheme;

    return StatusCard(
      padding: const EdgeInsets.all(AppSpace.x3),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(child: Text(name, style: text.bodyLarge)),
              StatusPill(label: scope, tone: OrbiTone.warn, compact: true),
            ],
          ),
          const SizedBox(height: 4),
          Text('$start  ->  $end', style: AppText.mono(context, size: 11, color: context.orbi.textMuted)),
          if (canWrite && id > 0) ...[
            const SizedBox(height: AppSpace.x2),
            AppButton(
              label: 'End Now',
              variant: AppButtonVariant.danger,
              icon: Icons.stop_circle_outlined,
              expand: true,
              onPressed: () => unawaited(_endNow(id, name)),
            ),
          ],
        ],
      ),
    );
  }
}

class _CreateMaintenanceBody extends ConsumerStatefulWidget {
  const _CreateMaintenanceBody({required this.onCreated});
  final Future<void> Function() onCreated;

  @override
  ConsumerState<_CreateMaintenanceBody> createState() => _CreateMaintenanceBodyState();
}

class _CreateMaintenanceBodyState extends ConsumerState<_CreateMaintenanceBody> {
  final TextEditingController _reasonCtrl = TextEditingController();
  String _scope = 'global';
  int _durationMinutes = 60;
  bool _saving = false;

  static const _durations = <(int, String)>[
    (15, '15m'),
    (30, '30m'),
    (60, '1h'),
    (120, '2h'),
    (240, '4h'),
  ];

  @override
  void dispose() {
    _reasonCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final reason = _reasonCtrl.text.trim();
    if (reason.isEmpty) {
      AppSnack.showError(context, 'Enter a reason for maintenance.');
      return;
    }
    setState(() => _saving = true);
    final now = DateTime.now().toUtc();
    try {
      await ref.read(toolsRepositoryProvider).createMaintenanceWindow(
            scope: _scope,
            reason: reason,
            start: now,
            end: now.add(Duration(minutes: _durationMinutes)),
          );
      if (!mounted) return;
      AppSnack.showSuccess(context, 'Maintenance window scheduled');
      unawaited(widget.onCreated());
      Navigator.of(context).maybePop();
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Failed to create maintenance window.');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text('Scope', style: text.labelMedium),
        const SizedBox(height: AppSpace.x2),
        AppFilterChips<String>(
          padding: EdgeInsets.zero,
          selected: _scope,
          onSelected: (v) => setState(() => _scope = v),
          items: const [
            AppChipItem(value: 'global', label: 'Global'),
            AppChipItem(value: 'olts', label: 'OLTs'),
            AppChipItem(value: 'core', label: 'Core'),
            AppChipItem(value: 'services', label: 'Services'),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        Text('Duration', style: text.labelMedium),
        const SizedBox(height: AppSpace.x2),
        AppFilterChips<int>(
          padding: EdgeInsets.zero,
          selected: _durationMinutes,
          onSelected: (v) => setState(() => _durationMinutes = v),
          items: [
            for (final (mins, label) in _durations)
              AppChipItem(value: mins, label: label),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        TextField(
          controller: _reasonCtrl,
          decoration: const InputDecoration(
            labelText: 'Reason',
            hintText: 'Fiber splice cutover, firmware upgrade...',
          ),
          maxLines: 2,
        ),
        const SizedBox(height: AppSpace.x4),
        AppButton(
          label: 'Create Window',
          icon: Icons.check_rounded,
          loading: _saving,
          expand: true,
          onPressed: _saving ? null : _submit,
        ),
      ],
    );
  }
}

class _MibLookupTab extends ConsumerStatefulWidget {
  const _MibLookupTab();

  @override
  ConsumerState<_MibLookupTab> createState() => _MibLookupTabState();
}

class _MibLookupTabState extends ConsumerState<_MibLookupTab> {
  final TextEditingController _ctrl = TextEditingController();
  List<Map<String, Object?>> _results = const <Map<String, Object?>>[];
  bool _searching = false;
  bool _hasSearched = false;
  AppFailure? _failure;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _search() async {
    final q = _ctrl.text.trim();
    if (q.isEmpty) return;
    setState(() {
      _searching = true;
      _hasSearched = true;
      _failure = null;
    });
    try {
      final list = await ref.read(toolsRepositoryProvider).lookupMibs(q);
      if (mounted) {
        setState(() {
          _results = list;
          _searching = false;
        });
      }
    } on AppFailure catch (e) {
      if (mounted) {
        setState(() {
          _failure = e;
          _searching = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _failure = const UnknownFailure(message: 'MIB lookup failed.');
          _searching = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    return ListView(
      padding: const EdgeInsets.all(AppSpace.x4),
      children: [
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _ctrl,
                textInputAction: TextInputAction.search,
                onSubmitted: (_) => unawaited(_search()),
                decoration: const InputDecoration(
                  hintText: 'Search OID or name (e.g. ifOperStatus)...',
                  prefixIcon: Icon(Icons.search_rounded),
                ),
              ),
            ),
            const SizedBox(width: AppSpace.x2),
            AppButton(
              label: 'Find',
              loading: _searching,
              onPressed: _searching ? null : _search,
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x4),
        if (_searching)
          const SkeletonCardList(count: 3)
        else if (_failure != null)
          ErrorState(message: _failure!.message, onRetry: _search)
        else if (!_hasSearched)
          const EmptyState(
            icon: Icons.manage_search_rounded,
            title: 'MIB & OID Lookup',
            message: 'Enter an OID number or MIB symbol name to query.',
          )
        else if (_results.isEmpty)
          const EmptyState(
            icon: Icons.search_off_rounded,
            title: 'No matching OIDs',
            message: 'Try a broader symbol or numeric prefix.',
          )
        else
          for (final r in _results) ...[
            StatusCard(
              padding: const EdgeInsets.all(AppSpace.x3),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          (r['name'] ?? r['symbol'] ?? 'OID').toString(),
                          style: text.bodyLarge,
                        ),
                      ),
                      IconButton(
                        tooltip: 'Copy OID',
                        constraints: const BoxConstraints(minWidth: 40, minHeight: 40),
                        icon: Icon(Icons.copy_rounded, size: 18, color: c.accentText),
                        onPressed: () async {
                          final oid = (r['oid'] ?? '').toString();
                          await Clipboard.setData(ClipboardData(text: oid));
                          if (context.mounted) AppSnack.showSuccess(context, 'Copied $oid');
                        },
                      ),
                    ],
                  ),
                  Text(
                    (r['oid'] ?? '--').toString(),
                    style: AppText.mono(context, size: 12, color: c.accentText),
                  ),
                  if ((r['description'] ?? '').toString().isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Text((r['description'] ?? '').toString(), style: text.bodySmall),
                  ],
                ],
              ),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
      ],
    );
  }
}

class _AuditTab extends ConsumerStatefulWidget {
  const _AuditTab();

  @override
  ConsumerState<_AuditTab> createState() => _AuditTabState();
}

class _AuditTabState extends ConsumerState<_AuditTab> {
  List<Map<String, Object?>> _logs = const <Map<String, Object?>>[];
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
      final list = await ref.read(toolsRepositoryProvider).fetchRwAuditLogs();
      if (mounted) {
        setState(() {
          _logs = list;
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
          _failure = const UnknownFailure(message: 'Unable to load RW audit logs.');
          _loading = false;
        });
      }
    }
  }

  void _openDiff(Map<String, Object?> entry) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final action = (entry['action'] ?? entry['operation'] ?? 'SNMP SET').toString();
    final actor = (entry['actor'] ?? entry['username'] ?? entry['user_email'] ?? '--').toString();
    final device = (entry['device_name'] ?? entry['device_ip'] ?? '--').toString();
    final reason = (entry['reason'] ?? '--').toString();
    final before = (entry['previous_value'] ?? entry['old_value'] ?? '--').toString();
    final after = (entry['new_value'] ?? entry['value'] ?? '--').toString();
    final ts = (entry['created_at'] ?? entry['timestamp'] ?? '--').toString();

    AppBottomSheet.show<void>(
      context: context,
      title: action,
      subtitle: '$device  |  $ts',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('Operator', style: text.bodySmall),
              Text(actor, style: text.bodyMedium),
            ],
          ),
          const SizedBox(height: AppSpace.x2),
          Text('Reason', style: text.bodySmall),
          const SizedBox(height: 2),
          Text(reason, style: text.bodyMedium),
          const SizedBox(height: AppSpace.x3),
          Text('Before', style: text.labelMedium),
          const SizedBox(height: 2),
          Container(
            padding: const EdgeInsets.all(AppSpace.x2),
            decoration: BoxDecoration(color: c.errSoft, borderRadius: AppRadius.smAll),
            child: Text(before, style: AppText.mono(context, size: 12, color: c.errText)),
          ),
          const SizedBox(height: AppSpace.x2),
          Text('After', style: text.labelMedium),
          const SizedBox(height: 2),
          Container(
            padding: const EdgeInsets.all(AppSpace.x2),
            decoration: BoxDecoration(color: c.okSoft, borderRadius: AppRadius.smAll),
            child: Text(after, style: AppText.mono(context, size: 12, color: c.okText)),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    return RefreshIndicator(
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
              : _logs.isEmpty
                  ? ListView(
                      children: const [
                        SizedBox(height: 48),
                        EmptyState(
                          icon: Icons.verified_user_outlined,
                          title: 'No RW audit entries',
                          message: 'Immutable SNMP SET and mutation records appear here.',
                        ),
                      ],
                    )
                  : ListView.separated(
                      padding: const EdgeInsets.all(AppSpace.x4),
                      itemCount: _logs.length,
                      separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
                      itemBuilder: (context, idx) {
                        final entry = _logs[idx];
                        final action = (entry['action'] ?? entry['operation'] ?? 'SNMP SET').toString();
                        final actor = (entry['actor'] ?? entry['username'] ?? entry['user_email'] ?? '--').toString();
                        final device = (entry['device_name'] ?? entry['device_ip'] ?? '--').toString();
                        final ok = (entry['status'] ?? 'success').toString().toLowerCase() != 'failed';

                        return StatusCard(
                          onTap: () => _openDiff(entry),
                          padding: const EdgeInsets.all(AppSpace.x3),
                          child: Row(
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(action, style: text.bodyLarge, maxLines: 1, overflow: TextOverflow.ellipsis),
                                    const SizedBox(height: 2),
                                    Text('$device  |  $actor', style: text.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis),
                                  ],
                                ),
                              ),
                              StatusPill(
                                label: ok ? 'OK' : 'FAIL',
                                tone: ok ? OrbiTone.ok : OrbiTone.err,
                                compact: true,
                              ),
                            ],
                          ),
                        );
                      },
                    ),
    );
  }
}
