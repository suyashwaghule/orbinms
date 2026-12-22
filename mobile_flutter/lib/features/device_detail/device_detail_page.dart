import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import '../olt/olt_detail_page.dart';
import '../tools/orbi_models.dart';
import 'category_hero_widgets.dart';
import 'device_detail_models.dart';
import 'device_detail_repository.dart';
import 'protected_rw_sheet.dart';

/// Category-driven Device Detail console (`Overview | Ports | Alarms | Audit`).
/// Dispatches OLTs straight to Phase 11 [OltDetailPage] based on `device_category`.
class DeviceDetailPage extends ConsumerStatefulWidget {
  const DeviceDetailPage({super.key, required this.deviceId});
  final int deviceId;

  @override
  ConsumerState<DeviceDetailPage> createState() => _DeviceDetailPageState();
}

class _DeviceDetailPageState extends ConsumerState<DeviceDetailPage>
    with SingleTickerProviderStateMixin {
  late final TabController _tabCtrl;
  DeviceDetailPayload? _payload;
  List<RwAuditEntry> _auditLogs = const <RwAuditEntry>[];
  bool _loading = true;
  AppFailure? _failure;

  @override
  void initState() {
    super.initState();
    _tabCtrl = TabController(length: 4, vsync: this);
    unawaited(_load());
  }

  @override
  void dispose() {
    _tabCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = _payload == null;
      _failure = null;
    });
    final repo = ref.read(deviceDetailRepositoryProvider);
    try {
      final data = await repo.fetchDetail(widget.deviceId);
      if (!mounted) return;
      setState(() {
        _payload = data;
        _loading = false;
      });
      unawaited(
        repo.fetchAuditLogs(widget.deviceId).then((logs) {
          if (mounted) setState(() => _auditLogs = logs);
        }).catchError((_) {}),
      );
    } on AppFailure catch (e) {
      if (!mounted) return;
      setState(() {
        _failure = e;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _failure = const UnknownFailure(message: 'Unable to load device details.');
        _loading = false;
      });
    }
  }

  void _openPortSheet(DeviceProfile device, DeviceInterface port) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final canRw = device.writePrivilegeEnabled &&
        (device.categoryKind == DeviceCategoryKind.switchDevice ||
            device.categoryKind == DeviceCategoryKind.server);
    final nextAdminUp = port.isAdminDown;

    AppBottomSheet.show<void>(
      context: context,
      title: port.name,
      subtitle: 'ifIndex ${port.ifIndex} - ${Formatters.linkSpeedMbps(port.speedMbps)}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: AppSpace.x2,
            children: [
              StatusPill(
                label: 'Admin: ${port.adminStatus.isNotEmpty ? port.adminStatus : 'UNKNOWN'}',
                tone: port.isAdminDown ? OrbiTone.neutral : OrbiTone.info,
              ),
              StatusPill(
                label: 'Oper: ${port.operStatus.isNotEmpty ? port.operStatus : 'UNKNOWN'}',
                tone: port.isOperUp ? OrbiTone.ok : OrbiTone.err,
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x4),
          MetricStrip(
            items: [
              MetricStripItem(label: 'Rx', value: Formatters.mbps(port.rxMbps)),
              MetricStripItem(label: 'Tx', value: Formatters.mbps(port.txMbps)),
              MetricStripItem(
                label: 'Errors',
                value: port.totalErrors.toString(),
                tone: port.totalErrors > 0 ? OrbiTone.err : OrbiTone.neutral,
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          Text(
            'Rx Errors: ${port.rxErrors}  |  Tx Errors: ${port.txErrors}',
            style: text.bodySmall?.copyWith(color: c.textSecondary),
          ),
        ],
      ),
      footer: !canRw
          ? null
          : AppButton(
              label: nextAdminUp ? 'Set Admin UP' : 'Set Admin DOWN',
              variant: nextAdminUp ? AppButtonVariant.primary : AppButtonVariant.danger,
              icon: Icons.fingerprint_rounded,
              expand: true,
              onPressed: () async {
                Navigator.of(context).pop();
                final impact = port.totalMbps > 0.5
                    ? 'Port ${port.name} carries ${Formatters.mbps(port.totalMbps)} live traffic.'
                    : 'Changing admin state on ${port.name} will be recorded in the RW audit log.';
                final res = await confirmProtectedSnmpWrite(
                  context,
                  ref,
                  actionTitle: '${nextAdminUp ? 'Enable' : 'Disable'} ${port.name}',
                  impactWarning: impact,
                );
                if (!res.confirmed || !mounted) return;
                try {
                  await ref.read(deviceDetailRepositoryProvider).setPortAdmin(
                        category: device.categoryKind,
                        deviceId: device.id,
                        ifIndex: port.ifIndex,
                        adminUp: nextAdminUp,
                        reason: res.reason,
                      );
                  if (!mounted) return;
                  AppSnack.showSuccess(
                    context,
                    '${port.name} set to ${nextAdminUp ? 'UP' : 'DOWN'} (audited).',
                  );
                  await _load();
                } on AppFailure catch (e) {
                  if (mounted) AppSnack.showError(context, e.message);
                } catch (_) {
                  if (mounted) AppSnack.showError(context, 'SNMP write failed.');
                }
              },
            ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final payload = _payload;
    if (payload != null && payload.device.categoryKind == DeviceCategoryKind.olt) {
      return OltDetailPage(oltId: payload.device.id);
    }

    final c = context.orbi;
    final dev = payload?.device;
    final alarmCount = payload?.alarms.length ?? 0;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(dev?.name ?? 'Device #${widget.deviceId}', maxLines: 1, overflow: TextOverflow.ellipsis),
            if (dev != null)
              Text(
                '${dev.categoryKind.label} - ${dev.ipAddress}',
                style: AppText.mono(context, size: 12, color: c.textMuted),
              ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Ask Orbi about this device',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: const Icon(Icons.auto_awesome_outlined, size: 20),
            onPressed: () {
              final targetName = dev?.name ?? 'Device #${widget.deviceId}';
              unawaited(
                context.push(
                  AppRoutes.assistant,
                  extra: OrbiLaunchArgs(
                    initialContext: <String, Object?>{
                      'screen': 'device_detail',
                      'device_id': widget.deviceId,
                    },
                    initialPrompt: 'Check health of $targetName',
                  ),
                ),
              );
            },
          ),
          if (dev != null)
            Padding(
              padding: const EdgeInsets.only(right: AppSpace.x3),
              child: Center(
                child: StatusPill(
                  label: dev.status,
                  tone: StatusPill.toneFromStatus(dev.status),
                  compact: true,
                ),
              ),
            ),
        ],
        bottom: TabBar(
          controller: _tabCtrl,
          tabs: [
            const Tab(text: 'Overview'),
            const Tab(text: 'Ports'),
            Tab(text: alarmCount > 0 ? 'Alarms ($alarmCount)' : 'Alarms'),
            const Tab(text: 'Audit'),
          ],
        ),
      ),
      body: _loading
          ? const Padding(
              padding: EdgeInsets.all(AppSpace.x4),
              child: SkeletonCardList(count: 4),
            )
          : _failure != null && payload == null
              ? ErrorState(
                  message: _failure!.message,
                  technicalDetail: _failure!.technicalDetail,
                  onRetry: () => unawaited(_load()),
                )
              : payload == null
                  ? const EmptyState(
                      icon: Icons.dns_outlined,
                      title: 'Device unavailable',
                      message: 'Could not load device details.',
                    )
                  : TabBarView(
                      controller: _tabCtrl,
                      children: [
                        _buildOverview(payload),
                        _buildPorts(payload),
                        _buildAlarms(payload),
                        _buildAudit(),
                      ],
                    ),
    );
  }

  Widget _buildOverview(DeviceDetailPayload p) {
    final d = p.device;
    return RefreshIndicator(
      color: context.orbi.accentFill,
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          if (d.maintenanceMode) ...[
            const StatusCard(
              tone: OrbiTone.info,
              padding: EdgeInsets.all(AppSpace.x3),
              child: Row(
                children: [
                  Icon(Icons.construction_rounded, size: 18),
                  SizedBox(width: AppSpace.x2),
                  Expanded(child: Text('Maintenance mode is active on this device.')),
                ],
              ),
            ),
            const SizedBox(height: AppSpace.x3),
          ],
          CategoryDeviceHero(
            device: d,
            interfaces: p.interfaces,
            onPortTap: (port) => _openPortSheet(d, port),
          ),
          const SizedBox(height: AppSpace.x3),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Identity & Hardware', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: AppSpace.x2),
                if (d.ipAddress.isNotEmpty) CopyableValue(label: 'IP', value: d.ipAddress),
                if (d.serialNumber.isNotEmpty) CopyableValue(label: 'Serial', value: d.serialNumber),
                if (d.vendor.isNotEmpty || d.model.isNotEmpty)
                  Text(
                    'Model: ${d.vendor} ${d.model}'.trim(),
                    style: Theme.of(context).textTheme.bodyMedium,
                  ),
                if (d.site.isNotEmpty)
                  Text('Site: ${d.site}', style: Theme.of(context).textTheme.bodySmall),
                if (d.cpuSpecs.isNotEmpty || d.ramSpecs.isNotEmpty || d.diskSpecs.isNotEmpty) ...[
                  const SizedBox(height: AppSpace.x2),
                  Text(
                    [
                      if (d.cpuSpecs.isNotEmpty) d.cpuSpecs,
                      if (d.ramSpecs.isNotEmpty) d.ramSpecs,
                      if (d.diskSpecs.isNotEmpty) d.diskSpecs,
                    ].join(' | '),
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildPorts(DeviceDetailPayload p) {
    if (p.interfaces.isEmpty) {
      return const EmptyState(
        icon: Icons.settings_ethernet_rounded,
        title: 'No interfaces polled',
        message: 'SNMP interface discovery has not reported ports yet.',
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.all(AppSpace.x4),
      itemCount: p.interfaces.length,
      separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
      itemBuilder: (context, idx) {
        final iface = p.interfaces[idx];
        return StatusCard(
          onTap: () => _openPortSheet(p.device, iface),
          padding: const EdgeInsets.all(AppSpace.x3),
          child: Row(
            children: [
              StatusDot(
                tone: iface.totalErrors > 0
                    ? OrbiTone.err
                    : (iface.isOperUp ? OrbiTone.ok : OrbiTone.neutral),
                semanticLabel: iface.operStatus,
              ),
              const SizedBox(width: AppSpace.x3),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(iface.name, style: Theme.of(context).textTheme.bodyLarge),
                    Text(
                      '${Formatters.linkSpeedMbps(iface.speedMbps)} | '
                      'Admin ${iface.adminStatus} / Oper ${iface.operStatus}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(
                    Formatters.mbps(iface.totalMbps),
                    style: AppText.mono(context, size: 12),
                  ),
                  if (iface.totalErrors > 0)
                    Text(
                      '${iface.totalErrors} err',
                      style: AppText.mono(context, size: 12, color: context.orbi.errText),
                    ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }

  Widget _buildAlarms(DeviceDetailPayload p) {
    if (p.alarms.isEmpty && p.downtime.isEmpty) {
      return const EmptyState(
        icon: Icons.verified_outlined,
        title: 'No alarms or recent outages',
        message: 'This device is operating cleanly.',
      );
    }
    return ListView(
      padding: const EdgeInsets.all(AppSpace.x4),
      children: [
        for (final a in p.alarms) ...[
          StatusCard(
            tone: StatusPill.toneFromStatus(a.severity),
            padding: const EdgeInsets.all(AppSpace.x3),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(a.message, style: Theme.of(context).textTheme.bodyLarge),
                      Text(
                        '${a.source} - ${Formatters.relativeTime(a.createdAt)}',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
                if (!a.isAcknowledged)
                  TextButton(
                    onPressed: () async {
                      try {
                        await ref.read(deviceDetailRepositoryProvider).ackAlarm(a.id);
                        await _load();
                      } catch (_) {
                        if (mounted) AppSnack.showError(context, 'Ack failed.');
                      }
                    },
                    child: const Text('Ack'),
                  ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x2),
        ],
        if (p.downtime.isNotEmpty) ...[
          const SizedBox(height: AppSpace.x3),
          Text('Recent Downtime', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: AppSpace.x2),
          for (final dt in p.downtime) ...[
            StatusCard(
              padding: const EdgeInsets.all(AppSpace.x3),
              child: Row(
                children: [
                  StatusPill(
                    label: dt.isOpen ? 'OPEN' : 'RESOLVED',
                    tone: dt.isOpen ? OrbiTone.err : OrbiTone.ok,
                    compact: true,
                  ),
                  const SizedBox(width: AppSpace.x3),
                  Expanded(child: Text(dt.cause, style: Theme.of(context).textTheme.bodyMedium)),
                  Text(
                    Formatters.uptime(dt.durationSeconds),
                    style: AppText.mono(context, size: 12),
                  ),
                ],
              ),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
        ],
      ],
    );
  }

  Widget _buildAudit() {
    if (_auditLogs.isEmpty) {
      return const EmptyState(
        icon: Icons.fact_check_outlined,
        title: 'No RW audit entries',
        message: 'SNMP SET mutations on this device are logged immutably here.',
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.all(AppSpace.x4),
      itemCount: _auditLogs.length,
      separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
      itemBuilder: (context, idx) {
        final log = _auditLogs[idx];
        return StatusCard(
          onTap: () {
            AppBottomSheet.show<void>(
              context: context,
              title: log.operation,
              subtitle: 'By ${log.actor} - ${log.status}',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (log.reason.isNotEmpty)
                    Text('Reason: ${log.reason}', style: Theme.of(context).textTheme.bodyLarge),
                  const SizedBox(height: AppSpace.x3),
                  Text('Before: ${log.oldValue.isNotEmpty ? log.oldValue : Formatters.missing}'),
                  Text('After: ${log.newValue.isNotEmpty ? log.newValue : Formatters.missing}'),
                ],
              ),
            );
          },
          padding: const EdgeInsets.all(AppSpace.x3),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(log.operation, style: Theme.of(context).textTheme.bodyLarge),
                    Text(
                      '${log.actor}${log.reason.isNotEmpty ? ' - ${log.reason}' : ''}',
                      style: Theme.of(context).textTheme.bodySmall,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
              ),
              StatusPill(
                label: log.status,
                tone: log.status.contains('OK') || log.status.contains('SUCCESS')
                    ? OrbiTone.ok
                    : OrbiTone.warn,
                compact: true,
              ),
            ],
          ),
        );
      },
    );
  }
}
