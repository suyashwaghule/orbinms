import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../../core/native/haptics.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import '../tools/orbi_models.dart';
import 'alerts_controller.dart';
import 'alerts_models.dart';

class AlertsPage extends ConsumerWidget {
  const AlertsPage({super.key});

  Future<void> _ackSingle(
    BuildContext context,
    WidgetRef ref,
    AlertItem item,
  ) async {
    unawaited(ref.read(appHapticsProvider).success());
    final res = await ref.read(alertsProvider.notifier).ackAlert(item.id);
    if (!context.mounted) return;
    if (res.ok && res.prev != null) {
      AppSnack.show(
        context,
        'Acknowledged ${item.alarmType}',
        tone: OrbiTone.ok,
        duration: const Duration(seconds: 5),
        actionLabel: 'Undo',
        onAction: () => ref.read(alertsProvider.notifier).restoreState(res.prev!),
      );
    } else {
      AppSnack.showError(context, res.error ?? 'Acknowledge failed.');
    }
  }

  Future<void> _ackMany(
    BuildContext context,
    WidgetRef ref,
    List<int> ids, {
    String? groupKey,
  }) async {
    unawaited(ref.read(appHapticsProvider).success());
    final res = await ref.read(alertsProvider.notifier).ackMany(
          ids,
          groupKey: groupKey,
        );
    if (!context.mounted) return;
    if (res.ok && res.result != null) {
      final r = res.result!;
      final msg = r.failedCount > 0
          ? 'Acknowledged ${r.ackedCount}, ${r.failedCount} failed.'
          : 'Acknowledged ${Formatters.pluralize(r.ackedCount, 'alert')}.';
      AppSnack.show(
        context,
        msg,
        tone: OrbiTone.ok,
        duration: const Duration(seconds: 5),
        actionLabel: res.prev != null ? 'Undo' : null,
        onAction: res.prev != null
            ? () => ref.read(alertsProvider.notifier).restoreState(res.prev!)
            : null,
      );
    } else {
      AppSnack.showError(context, res.error ?? 'Bulk acknowledge failed.');
    }
  }

  void _muteWithUndo(BuildContext context, WidgetRef ref, String key, String label) {
    unawaited(ref.read(appHapticsProvider).selection());
    ref.read(alertsProvider.notifier).muteKey(key);
    AppSnack.show(
      context,
      'Muted $label for 1h',
      tone: OrbiTone.info,
      duration: const Duration(seconds: 5),
      actionLabel: 'Undo',
      onAction: () => ref.read(alertsProvider.notifier).unmuteKey(key),
    );
  }

  void _openAlertDetail(BuildContext context, WidgetRef ref, AlertItem item) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final tone = StatusPill.toneFromStatus(item.severity);

    AppBottomSheet.show<void>(
      context: context,
      title: item.alarmType,
      subtitle: '${item.oltName.isNotEmpty ? '${item.oltName} - ' : ''}${item.source}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: AppSpace.x2,
            runSpacing: AppSpace.x1,
            children: [
              StatusPill(label: item.severity.toUpperCase(), tone: tone),
              StatusPill(
                label: item.isAcknowledged ? 'Acknowledged' : 'Unacknowledged',
                tone: item.isAcknowledged ? OrbiTone.ok : OrbiTone.warn,
              ),
              StatusPill(
                label: '${item.dateSectionLabel()} ${item.exactClock()}',
                tone: OrbiTone.neutral,
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x4),
          Text('Message', style: text.labelMedium),
          const SizedBox(height: 4),
          Text(
            item.message.isNotEmpty ? item.message : 'No additional alarm message.',
            style: text.bodyLarge?.copyWith(color: c.textPrimary),
          ),
          if (item.isAcknowledged) ...[
            const SizedBox(height: AppSpace.x4),
            Text('Acknowledgement', style: text.labelMedium),
            const SizedBox(height: 4),
            Text(
              'By ${item.acknowledgedBy ?? 'Operator'}'
              '${item.acknowledgedAt != null ? ' at ${Formatters.relativeTime(item.acknowledgedAt)}' : ''}',
              style: text.bodyMedium?.copyWith(color: c.textSecondary),
            ),
          ],
          const SizedBox(height: AppSpace.x5),
          Wrap(
            spacing: AppSpace.x2,
            runSpacing: AppSpace.x2,
            children: [
              if (item.oltId != null)
                AppButton(
                  label: 'Open Node',
                  icon: Icons.open_in_new_rounded,
                  variant: AppButtonVariant.secondary,
                  onPressed: () {
                    Navigator.of(context).pop();
                    context.go('${AppRoutes.network}?entity=olt&id=${item.oltId}');
                  },
                ),
              AppButton(
                label: 'Copy',
                icon: Icons.copy_rounded,
                variant: AppButtonVariant.secondary,
                onPressed: () async {
                  await Clipboard.setData(ClipboardData(text: item.formatEscalationText()));
                  if (context.mounted) {
                    AppSnack.showSuccess(context, 'Alert escalation copied.');
                  }
                },
              ),
              AppButton(
                label: 'Share',
                icon: Icons.share_outlined,
                variant: AppButtonVariant.secondary,
                onPressed: () async {
                  await SharePlus.instance.share(ShareParams(text: item.formatEscalationText()));
                },
              ),
              AppButton(
                label: 'Ask Orbi',
                leading: const OrbiMascotLogo(size: 18),
                variant: AppButtonVariant.ghost,
                onPressed: () {
                  Navigator.of(context).pop();
                  unawaited(
                    context.push(
                      AppRoutes.assistant,
                      extra: OrbiLaunchArgs(
                        initialContext: <String, Object?>{'screen': 'alerts'},
                        initialPrompt: 'Check health of ${item.oltName}: ${item.alarmType}',
                      ),
                    ),
                  );
                },
              ),
            ],
          ),
        ],
      ),
      footer: item.isAcknowledged
          ? null
          : AppButton(
              label: 'Acknowledge Alert',
              icon: Icons.check_rounded,
              expand: true,
              onPressed: () {
                Navigator.of(context).pop();
                unawaited(_ackSingle(context, ref, item));
              },
            ),
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final state = ref.watch(alertsProvider);

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: state.isSelectionMode
          ? AppBar(
              leading: IconButton(
                tooltip: 'Cancel selection',
                constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
                icon: const Icon(Icons.close_rounded),
                onPressed: () => ref.read(alertsProvider.notifier).clearSelection(),
              ),
              title: Text('${state.selectedIds.length} selected'),
              actions: [
                TextButton(
                  onPressed: () => ref.read(alertsProvider.notifier).selectAllVisible(),
                  child: Text('All', style: text.labelLarge?.copyWith(color: c.textSecondary)),
                ),
                Padding(
                  padding: const EdgeInsets.only(right: AppSpace.x2),
                  child: AppButton(
                    label: 'Ack',
                    icon: Icons.done_all_rounded,
                    onPressed: () => unawaited(_ackMany(context, ref, state.selectedIds.toList())),
                  ),
                ),
              ],
            )
          : AppBar(
              title: const Text('Alerts'),
              actions: [
                IconButton(
                  tooltip: 'Ask Orbi about alerts',
                  constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
                  icon: const OrbiMascotLogo(size: 24, showBorder: true),
                  onPressed: () => unawaited(
                    context.push(
                      AppRoutes.assistant,
                      extra: const OrbiLaunchArgs(
                        initialContext: <String, Object?>{'screen': 'alerts'},
                        initialPrompt: 'Show fleet overview',
                      ),
                    ),
                  ),
                ),
                TextButton.icon(
                  onPressed: () => context.push(AppRoutes.downtime),
                  icon: const Icon(Icons.history_rounded, size: 18),
                  label: const Text('Downtime'),
                  style: TextButton.styleFrom(
                    minimumSize: const Size(AppSpace.tapMin, AppSpace.tapMin),
                    foregroundColor: c.textSecondary,
                  ),
                ),
                IconButton(
                  tooltip: state.groupedMode ? 'Switch to flat feed' : 'Group Mass LOS incidents',
                  constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
                  icon: Icon(
                    state.groupedMode ? Icons.workspaces_rounded : Icons.view_agenda_outlined,
                    color: state.groupedMode ? c.accentText : c.textSecondary,
                  ),
                  onPressed: () => ref.read(alertsProvider.notifier).toggleGroupedMode(),
                ),
              ],
            ),
      body: Column(
        children: [
          // NO wasted donut/bar chart above emergencies!
          // Server-backed severity filter strip with exact server counts.
          Padding(
            padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x3, AppSpace.x1),
            child: AppFilterChips<AlertFilter>(
              selected: state.filter,
              onSelected: (f) => unawaited(ref.read(alertsProvider.notifier).setFilter(f)),
              items: AlertFilter.values
                  .map(
                    (f) => AppChipItem<AlertFilter>(
                      value: f,
                      label: f.label,
                      count: state.summary.countFor(f),
                    ),
                  )
                  .toList(),
            ),
          ),
          Divider(color: c.border, height: 1),
          Expanded(
            child: RefreshIndicator(
              color: c.accentFill,
              backgroundColor: c.bgElevated,
              onRefresh: () async {
                final ok = await ref.read(alertsProvider.notifier).refresh();
                if (!context.mounted || ok) return;
                AppSnack.showError(
                  context,
                  ref.read(alertsProvider).errorMessage ?? 'Refresh failed.',
                );
              },
              child: _buildList(context, ref, state),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildList(BuildContext context, WidgetRef ref, AlertsState state) {
    if (state.loading && state.items.isEmpty && state.groups.isEmpty) {
      return ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: const [SkeletonCardList(count: 6)],
      );
    }

    if (state.errorMessage != null && state.items.isEmpty && state.groups.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 48),
          ErrorState(
            message: state.errorMessage!,
            technicalDetail: state.technicalDetail,
            onRetry: () => unawaited(ref.read(alertsProvider.notifier).refresh()),
          ),
        ],
      );
    }

    if (state.groupedMode) {
      if (state.groups.isEmpty) {
        return ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: const [
            SizedBox(height: 48),
            EmptyState(
              icon: Icons.verified_outlined,
              title: 'All clear',
              message: 'No active incidents match this filter.',
            ),
          ],
        );
      }

      return ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(AppSpace.x4),
        itemCount: state.groups.length,
        separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
        itemBuilder: (context, idx) {
          final group = state.groups[idx];
          final expanded = state.expandedGroupKeys.contains(group.groupKey);
          final muted = state.mutedKeys.contains(group.groupKey);
          final children = expanded
              ? state.items.where((a) => group.alarmIds.contains(a.id)).toList()
              : const <AlertItem>[];
          return _IncidentGroupCard(
            group: group,
            expanded: expanded,
            muted: muted,
            children: children,
            onToggleExpand: () =>
                ref.read(alertsProvider.notifier).toggleGroupExpanded(group.groupKey),
            onAckAll: () => unawaited(_ackMany(context, ref, group.alarmIds, groupKey: group.groupKey)),
            onMute: () => _muteWithUndo(context, ref, group.groupKey, group.source),
            onOpenChild: (a) => _openAlertDetail(context, ref, a),
          );
        },
      );
    }

    // Flat date-grouped individual feed
    final visible = state.visibleItems;
    if (visible.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: const [
          SizedBox(height: 48),
          EmptyState(
            icon: Icons.notifications_off_outlined,
            title: 'No alerts in this view',
            message: 'Pull down to refresh or switch severity filter above.',
          ),
        ],
      );
    }

    // Build rows interspersed with date section headers (Today / Yesterday / Dec 18).
    final entries = <Object>[];
    String? lastSection;
    for (final item in visible) {
      final sec = item.dateSectionLabel();
      if (sec != lastSection) {
        entries.add(sec);
        lastSection = sec;
      }
      entries.add(item);
    }

    return ListView.builder(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(AppSpace.x4),
      itemCount: entries.length,
      itemBuilder: (context, idx) {
        final entry = entries[idx];
        if (entry is String) {
          return Padding(
            padding: EdgeInsets.only(top: idx == 0 ? 0 : AppSpace.x3, bottom: AppSpace.x2),
            child: Text(entry, style: Theme.of(context).textTheme.labelMedium),
          );
        }
        final item = entry as AlertItem;
        final selected = state.selectedIds.contains(item.id);
        final muted = state.mutedKeys.contains('alert:${item.id}');
        return Padding(
          padding: const EdgeInsets.only(bottom: AppSpace.x2),
          child: _SwipeableAlertCard(
            item: item,
            selected: selected,
            muted: muted,
            selectionMode: state.isSelectionMode,
            onTap: () {
              if (state.isSelectionMode) {
                ref.read(alertsProvider.notifier).toggleSelection(item.id);
              } else {
                _openAlertDetail(context, ref, item);
              }
            },
            onLongPress: () => ref.read(alertsProvider.notifier).toggleSelection(item.id),
            onSwipeAck: () => unawaited(_ackSingle(context, ref, item)),
            onSwipeMute: () => _muteWithUndo(context, ref, 'alert:${item.id}', item.source),
          ),
        );
      },
    );
  }
}

class _IncidentGroupCard extends StatelessWidget {
  const _IncidentGroupCard({
    required this.group,
    required this.expanded,
    required this.muted,
    required this.children,
    required this.onToggleExpand,
    required this.onAckAll,
    required this.onMute,
    required this.onOpenChild,
  });

  final IncidentGroup group;
  final bool expanded;
  final bool muted;
  final List<AlertItem> children;
  final VoidCallback onToggleExpand;
  final VoidCallback onAckAll;
  final VoidCallback onMute;
  final ValueChanged<AlertItem> onOpenChild;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final tone = StatusPill.toneFromStatus(group.severity);

    return Dismissible(
      key: ValueKey<String>('grp_${group.groupKey}'),
      background: Container(
        alignment: Alignment.centerLeft,
        padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4),
        decoration: BoxDecoration(color: c.okSoft, borderRadius: AppRadius.lgAll),
        child: Icon(Icons.done_all_rounded, color: c.okText),
      ),
      secondaryBackground: Container(
        alignment: Alignment.centerRight,
        padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4),
        decoration: BoxDecoration(color: c.infoSoft, borderRadius: AppRadius.lgAll),
        child: Icon(Icons.notifications_paused_outlined, color: c.infoText),
      ),
      confirmDismiss: (dir) async {
        if (dir == DismissDirection.startToEnd) {
          onAckAll();
          return false;
        }
        onMute();
        return false;
      },
      child: StatusCard(
        tone: group.isMassOutage ? OrbiTone.err : tone,
        padding: const EdgeInsets.all(AppSpace.x3),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                CategoryIconTile(
                  icon: group.isMassOutage ? Icons.hub_outlined : Icons.warning_amber_rounded,
                ),
                const SizedBox(width: AppSpace.x3),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        group.headline,
                        style: text.bodyLarge?.copyWith(fontWeight: FontWeight.w600),
                      ),
                      const SizedBox(height: 2),
                      Wrap(
                        spacing: AppSpace.x2,
                        runSpacing: 2,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          StatusPill(label: group.severity.toUpperCase(), tone: tone, compact: true),
                          if (muted)
                            const StatusPill(label: 'Muted 1h', tone: OrbiTone.info, compact: true),
                          if (group.startedAt != null)
                            Text(
                              Formatters.relativeTime(group.startedAt),
                              style: AppText.mono(context, size: 12, color: c.textMuted),
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: AppSpace.x3),
            Wrap(
              spacing: AppSpace.x2,
              runSpacing: AppSpace.x2,
              children: [
                if (group.unackedCount > 0)
                  AppButton(
                    label: group.unackedCount > 1
                        ? 'Ack All (${group.unackedCount})'
                        : 'Ack',
                    variant: group.isMassOutage ? AppButtonVariant.danger : AppButtonVariant.secondary,
                    icon: Icons.done_all_rounded,
                    onPressed: onAckAll,
                  ),
                AppButton(
                  label: expanded ? 'Collapse' : 'Expand (${group.count})',
                  variant: AppButtonVariant.ghost,
                  icon: expanded ? Icons.expand_less_rounded : Icons.expand_more_rounded,
                  onPressed: onToggleExpand,
                ),
              ],
            ),
            if (expanded && children.isNotEmpty) ...[
              Divider(color: c.border, height: AppSpace.x4),
              for (final child in children)
                InkWell(
                  borderRadius: AppRadius.smAll,
                  onTap: () => onOpenChild(child),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: AppSpace.x2),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            child.message.isNotEmpty ? child.message : child.source,
                            style: text.bodyMedium?.copyWith(color: c.textSecondary),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        const SizedBox(width: AppSpace.x2),
                        Text(
                          child.exactClock(),
                          style: AppText.mono(context, size: 12, color: c.textMuted),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }
}

class _SwipeableAlertCard extends StatelessWidget {
  const _SwipeableAlertCard({
    required this.item,
    required this.selected,
    required this.muted,
    required this.selectionMode,
    required this.onTap,
    required this.onLongPress,
    required this.onSwipeAck,
    required this.onSwipeMute,
  });

  final AlertItem item;
  final bool selected;
  final bool muted;
  final bool selectionMode;
  final VoidCallback onTap;
  final VoidCallback onLongPress;
  final VoidCallback onSwipeAck;
  final VoidCallback onSwipeMute;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final tone = StatusPill.toneFromStatus(item.severity);

    return Dismissible(
      key: ValueKey<String>('al_${item.id}'),
      direction: selectionMode ? DismissDirection.none : DismissDirection.horizontal,
      background: Container(
        alignment: Alignment.centerLeft,
        padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4),
        decoration: BoxDecoration(color: c.okSoft, borderRadius: AppRadius.lgAll),
        child: Row(
          children: [
            Icon(Icons.check_rounded, color: c.okText),
            const SizedBox(width: AppSpace.x2),
            Text('Acknowledge', style: text.labelLarge?.copyWith(color: c.okText)),
          ],
        ),
      ),
      secondaryBackground: Container(
        alignment: Alignment.centerRight,
        padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4),
        decoration: BoxDecoration(color: c.infoSoft, borderRadius: AppRadius.lgAll),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.end,
          children: [
            Text('Mute 1h', style: text.labelLarge?.copyWith(color: c.infoText)),
            const SizedBox(width: AppSpace.x2),
            Icon(Icons.notifications_paused_outlined, color: c.infoText),
          ],
        ),
      ),
      confirmDismiss: (dir) async {
        if (dir == DismissDirection.startToEnd) {
          onSwipeAck();
        } else {
          onSwipeMute();
        }
        return false;
      },
      child: InkWell(
        borderRadius: AppRadius.lgAll,
        onTap: onTap,
        onLongPress: onLongPress,
        child: StatusCard(
          tone: selected ? OrbiTone.accent : (item.isAcknowledged ? OrbiTone.neutral : tone),
          padding: const EdgeInsets.all(AppSpace.x3),
          child: Row(
            children: [
              if (selectionMode) ...[
                Icon(
                  selected ? Icons.check_circle_rounded : Icons.radio_button_unchecked_rounded,
                  color: selected ? c.accentText : c.textMuted,
                ),
                const SizedBox(width: AppSpace.x2),
              ] else ...[
                StatusDot(tone: tone, semanticLabel: item.severity),
                const SizedBox(width: AppSpace.x3),
              ],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      item.message.isNotEmpty ? item.message : item.alarmType,
                      style: text.bodyLarge,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '${item.oltName.isNotEmpty ? '${item.oltName} - ' : ''}${item.source}',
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
                  Text(
                    Formatters.relativeTime(item.createdAt),
                    style: AppText.mono(context, size: 12, color: c.textMuted),
                  ),
                  const SizedBox(height: 4),
                  if (muted)
                    const StatusPill(label: 'Muted', tone: OrbiTone.info, compact: true)
                  else if (item.isAcknowledged)
                    const StatusPill(label: 'Acked', tone: OrbiTone.ok, compact: true),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
