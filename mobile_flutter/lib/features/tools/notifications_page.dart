import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'tools_repository.dart';

class NotificationsPage extends ConsumerStatefulWidget {
  const NotificationsPage({super.key});

  @override
  ConsumerState<NotificationsPage> createState() => _NotificationsPageState();
}

class _NotificationsPageState extends ConsumerState<NotificationsPage> {
  List<Map<String, Object?>> _rules = const <Map<String, Object?>>[];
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
    final repo = ref.read(toolsRepositoryProvider);
    try {
      final results = await Future.wait([
        repo.fetchNotificationRules(),
        repo.fetchNotificationLogs(),
      ]);
      if (!mounted) return;
      setState(() {
        _rules = results[0];
        _logs = results[1];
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
          _failure = const UnknownFailure(message: 'Unable to load notification settings.');
          _loading = false;
        });
      }
    }
  }

  void _openRuleSheet(Map<String, Object?> rule) {
    final name = (rule['name'] ?? rule['title'] ?? 'Alert Rule').toString();
    final channel = (rule['channel'] ?? rule['type'] ?? '--').toString();
    AppBottomSheet.show<void>(
      context: context,
      title: name,
      subtitle: 'Channel: $channel',
      child: _RuleDetailBody(rule: rule, onTested: _load),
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
          title: const Text('Notifications & Policy'),
          bottom: TabBar(
            labelColor: c.accentText,
            unselectedLabelColor: c.textSecondary,
            indicatorColor: c.accentFill,
            tabs: [
              Tab(text: 'Rules (${_rules.length})'),
              Tab(text: 'Logs (${_logs.length})'),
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
                      _RulesTab(rules: _rules, onTap: _openRuleSheet, onRefresh: _load),
                      _LogsTab(logs: _logs, onRefresh: _load),
                    ],
                  ),
      ),
    );
  }
}

class _RulesTab extends StatelessWidget {
  const _RulesTab({
    required this.rules,
    required this.onTap,
    required this.onRefresh,
  });

  final List<Map<String, Object?>> rules;
  final ValueChanged<Map<String, Object?>> onTap;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: onRefresh,
      child: rules.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(
                  icon: Icons.campaign_outlined,
                  title: 'No notification rules',
                  message: 'Configure routing rules in the web portal.',
                ),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: rules.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
              itemBuilder: (context, idx) {
                final r = rules[idx];
                final name = (r['name'] ?? r['title'] ?? 'Rule').toString();
                final channel = (r['channel'] ?? r['type'] ?? '--').toString().toUpperCase();
                final severity = (r['severity'] ?? r['min_severity'] ?? 'ALL').toString().toUpperCase();
                final enabled = r['is_enabled'] != false && r['enabled'] != false;

                return StatusCard(
                  onTap: () => onTap(r),
                  padding: const EdgeInsets.all(AppSpace.x3),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(name, style: text.bodyLarge, maxLines: 1, overflow: TextOverflow.ellipsis),
                            const SizedBox(height: 2),
                            Text('$channel  |  Severity: $severity', style: text.bodySmall),
                          ],
                        ),
                      ),
                      const SizedBox(width: AppSpace.x2),
                      StatusPill(
                        label: enabled ? 'ON' : 'OFF',
                        tone: enabled ? OrbiTone.ok : OrbiTone.neutral,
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

class _RuleDetailBody extends ConsumerStatefulWidget {
  const _RuleDetailBody({required this.rule, required this.onTested});
  final Map<String, Object?> rule;
  final Future<void> Function() onTested;

  @override
  ConsumerState<_RuleDetailBody> createState() => _RuleDetailBodyState();
}

class _RuleDetailBodyState extends ConsumerState<_RuleDetailBody> {
  bool _sending = false;

  Future<void> _sendTest() async {
    final id = int.tryParse((widget.rule['id'] ?? '').toString()) ?? 0;
    if (id <= 0) return;
    final name = (widget.rule['name'] ?? 'this rule').toString();
    final ok = await AppBottomSheet.confirm(
      context: context,
      title: 'Send Test Alert?',
      message: 'Dispatch a live test notification through "$name" to its configured recipients.',
      confirmLabel: 'Send Test',
    );
    if (!ok || !mounted) return;
    setState(() => _sending = true);
    try {
      await ref.read(toolsRepositoryProvider).testNotificationRule(id);
      if (!mounted) return;
      AppSnack.showSuccess(context, 'Test alert dispatched');
      unawaited(widget.onTested());
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Failed to send test alert.');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.rule;
    final text = Theme.of(context).textTheme;
    final target = (r['target'] ?? r['destination'] ?? r['recipients'] ?? '--').toString();
    final severity = (r['severity'] ?? r['min_severity'] ?? 'ALL').toString().toUpperCase();
    final enabled = r['is_enabled'] != false && r['enabled'] != false;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('State', style: text.bodySmall),
            StatusPill(label: enabled ? 'ENABLED' : 'DISABLED', tone: enabled ? OrbiTone.ok : OrbiTone.neutral, compact: true),
          ],
        ),
        const SizedBox(height: AppSpace.x2),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('Min Severity', style: text.bodySmall),
            Text(severity, style: text.bodyMedium),
          ],
        ),
        const SizedBox(height: AppSpace.x2),
        Text('Destination', style: text.bodySmall),
        const SizedBox(height: 2),
        Text(target, style: AppText.mono(context, size: 12)),
        const SizedBox(height: AppSpace.x4),
        AppButton(
          label: 'Test Alert',
          icon: Icons.send_outlined,
          loading: _sending,
          expand: true,
          onPressed: _sending ? null : _sendTest,
        ),
      ],
    );
  }
}

class _LogsTab extends StatelessWidget {
  const _LogsTab({required this.logs, required this.onRefresh});

  final List<Map<String, Object?>> logs;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: onRefresh,
      child: logs.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(
                  icon: Icons.receipt_long_outlined,
                  title: 'No delivery logs',
                  message: 'Outbound notification attempts will appear here.',
                ),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: logs.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
              itemBuilder: (context, idx) {
                final l = logs[idx];
                final status = (l['status'] ?? 'UNKNOWN').toString().toUpperCase();
                final isSent = status == 'SENT' || status == 'DELIVERED' || status == 'OK';
                final isFailed = status == 'FAILED' || status == 'ERROR';
                final recipient = (l['recipient'] ?? l['target'] ?? l['channel'] ?? '--').toString();
                final ts = (l['created_at'] ?? l['sent_at'] ?? '--').toString();
                final reason = (l['error'] ?? l['error_message'] ?? l['failure_reason'] ?? '').toString();

                return StatusCard(
                  padding: const EdgeInsets.all(AppSpace.x3),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              recipient,
                              style: text.bodyMedium,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          StatusPill(
                            label: isSent ? 'SENT' : (isFailed ? 'FAILED' : status),
                            tone: isSent ? OrbiTone.ok : (isFailed ? OrbiTone.err : OrbiTone.neutral),
                            compact: true,
                          ),
                        ],
                      ),
                      const SizedBox(height: 2),
                      Text(ts, style: AppText.mono(context, size: 11, color: c.textMuted)),
                      if (isFailed && reason.isNotEmpty) ...[
                        const SizedBox(height: AppSpace.x2),
                        Text(
                          reason,
                          style: text.bodySmall?.copyWith(color: c.errText),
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
