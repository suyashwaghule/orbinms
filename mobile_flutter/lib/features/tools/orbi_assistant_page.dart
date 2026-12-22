import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/errors/app_failure.dart';
import '../../core/native/biometric_guard.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'orbi_models.dart';
import 'tools_repository.dart';

class _ChatMessage {
  const _ChatMessage({
    required this.id,
    required this.role,
    required this.text,
    this.interactionId,
    this.state = 'idle',
    this.intent = '',
    this.cards = const <OrbiCard>[],
    this.actions = const <OrbiAction>[],
    this.suggestions = const <String>[],
    this.pagination,
    this.feedback,
    this.isError = false,
  });

  final String id;

  /// 'user' or 'assistant'
  final String role;
  final String text;
  final String? interactionId;
  final String state;
  final String intent;
  final List<OrbiCard> cards;
  final List<OrbiAction> actions;
  final List<String> suggestions;
  final OrbiPagination? pagination;

  /// true = helpful, false = not helpful, null = unset
  final bool? feedback;
  final bool isError;

  _ChatMessage copyWith({bool? feedback}) => _ChatMessage(
        id: id,
        role: role,
        text: text,
        interactionId: interactionId,
        state: state,
        intent: intent,
        cards: cards,
        actions: actions,
        suggestions: suggestions,
        pagination: pagination,
        feedback: feedback ?? this.feedback,
        isError: isError,
      );

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'role': role,
        'text': text,
        'interaction_id': interactionId,
        'state': state,
        'intent': intent,
        'cards': cards.map((c) => c.toJson()).toList(),
        'actions': actions.map((a) => a.toJson()).toList(),
        'suggestions': suggestions,
        if (pagination != null) 'pagination': pagination!.toJson(),
        'feedback': feedback,
        'is_error': isError,
      };

  static _ChatMessage fromJson(Map<String, Object?> m) {
    final rawSugs = m['suggestions'];
    final cards = <OrbiCard>[];
    final rawCards = m['cards'];
    if (rawCards is List<Object?>) {
      for (final raw in rawCards) {
        if (raw is Map<Object?, Object?>) {
          cards.add(OrbiCard.fromJson(raw.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    final actions = <OrbiAction>[];
    final rawActions = m['actions'];
    if (rawActions is List<Object?>) {
      for (final raw in rawActions) {
        if (raw is Map<Object?, Object?>) {
          actions.add(OrbiAction.fromJson(raw.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    return _ChatMessage(
      id: (m['id'] ?? '').toString(),
      role: (m['role'] ?? 'assistant').toString(),
      text: (m['text'] ?? '').toString(),
      interactionId: m['interaction_id']?.toString(),
      state: (m['state'] ?? 'idle').toString(),
      intent: (m['intent'] ?? '').toString(),
      cards: cards,
      actions: actions,
      suggestions: rawSugs is List<Object?>
          ? rawSugs.map((e) => e.toString()).toList()
          : const <String>[],
      pagination: OrbiPagination.fromJson(m['pagination']),
      feedback: m['feedback'] is bool ? m['feedback']! as bool : null,
      isError: m['is_error'] == true,
    );
  }
}

class OrbiAssistantPage extends ConsumerStatefulWidget {
  const OrbiAssistantPage({
    super.key,
    this.initialContext = const <String, Object?>{},
    this.initialPrompt,
  });

  final Map<String, Object?> initialContext;
  final String? initialPrompt;

  @override
  ConsumerState<OrbiAssistantPage> createState() => _OrbiAssistantPageState();
}

class _OrbiAssistantPageState extends ConsumerState<OrbiAssistantPage> {
  static const String _historyKey = 'orbi_assistant_history_v2';
  static const String _legacyHistoryKey = 'orbi_assistant_history_v1';
  static const List<String> _quickPrompts = <String>[
    'Show fleet overview',
    'Troubleshoot SNMP unreachable',
    'Run PON LOS triage',
    'Audit IPAM pools',
    'Check Auto-Discovery status',
  ];

  final TextEditingController _inputCtrl = TextEditingController();
  final ScrollController _scrollCtrl = ScrollController();
  final List<_ChatMessage> _messages = <_ChatMessage>[];
  CancelToken? _cancelToken;
  bool _sending = false;
  bool _hydrated = false;
  bool _autoPromptSent = false;

  OrbiPlaybookState? _playbookState;
  OrbiResolvedDevice? _resolvedDevice;
  OrbiResolvedOnu? _resolvedOnu;
  OrbiPagination? _lastPagination;
  Map<String, Object?> _serverSessionState = <String, Object?>{};
  late Map<String, Object?> _launchContext;

  @override
  void initState() {
    super.initState();
    _launchContext = Map<String, Object?>.from(widget.initialContext);
    unawaited(_loadHistory());
  }

  @override
  void dispose() {
    _cancelToken?.cancel('Screen closed');
    _inputCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  Map<String, Object?> _buildContextPayload() {
    final ctx = <String, Object?>{
      'screen': 'orbi_assistant',
      'client': 'mobile',
      ..._launchContext,
    };
    if (_resolvedDevice != null) {
      ctx['device_id'] = _resolvedDevice!.id;
    }
    if (_resolvedOnu != null) {
      ctx['onu_id'] = _resolvedOnu!.id;
      if (_resolvedOnu!.serialNumber.isNotEmpty) {
        ctx['onu_serial'] = _resolvedOnu!.serialNumber;
      }
    }
    return ctx;
  }

  Map<String, Object?> _buildSessionState() {
    return <String, Object?>{
      ..._serverSessionState,
      if (_playbookState != null) 'playbook_id': _playbookState!.playbookId,
      if (_playbookState != null) 'step': _playbookState!.step,
      if (_resolvedDevice != null) 'last_device_id': _resolvedDevice!.id,
      if (_resolvedOnu != null) 'last_onu_id': _resolvedOnu!.id,
      if (_lastPagination?.nextToken != null) 'pagination_cursor': _lastPagination!.nextToken,
    };
  }

  Future<void> _loadHistory() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(_historyKey) ?? prefs.getString(_legacyHistoryKey);
      if (raw != null && raw.isNotEmpty) {
        final decoded = jsonDecode(raw);
        if (decoded is List<Object?>) {
          final loaded = <_ChatMessage>[
            for (final e in decoded)
              if (e is Map<Object?, Object?>)
                _ChatMessage.fromJson(e.map((k, v) => MapEntry(k.toString(), v))),
          ];
          if (mounted) {
            setState(() {
              _messages
                ..clear()
                ..addAll(loaded);
            });
          }
        }
      }
    } catch (_) {
      // Corrupt history is safely ignored.
    } finally {
      if (mounted) {
        setState(() => _hydrated = true);
        final initPrompt = widget.initialPrompt?.trim();
        if (!_autoPromptSent && initPrompt != null && initPrompt.isNotEmpty) {
          _autoPromptSent = true;
          unawaited(_send(initPrompt));
        }
      }
    }
  }

  Future<void> _saveHistory() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final capped = _messages.length > 60
          ? _messages.sublist(_messages.length - 60)
          : _messages;
      await prefs.setString(
        _historyKey,
        jsonEncode(capped.map((m) => m.toJson()).toList()),
      );
    } catch (_) {
      // Non-fatal persistence failure.
    }
  }

  Future<void> _clearChat() async {
    final ok = await AppBottomSheet.confirm(
      context: context,
      title: 'Clear Chat History?',
      message: 'This removes the local Orbi AI conversation from this device.',
      confirmLabel: 'Clear',
      danger: true,
    );
    if (!ok || !mounted) return;
    _cancelToken?.cancel('Cleared');
    setState(() {
      _messages.clear();
      _sending = false;
      _playbookState = null;
      _resolvedDevice = null;
      _resolvedOnu = null;
      _lastPagination = null;
      _serverSessionState = <String, Object?>{};
      _launchContext = Map<String, Object?>.from(widget.initialContext);
    });
    await _saveHistory();
  }

  void _clearTargetContext() {
    setState(() {
      _resolvedDevice = null;
      _resolvedOnu = null;
      _launchContext.remove('device_id');
      _launchContext.remove('olt_id');
      _launchContext.remove('onu_id');
      _launchContext.remove('onu_serial');
    });
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scrollCtrl.hasClients) return;
      unawaited(
        _scrollCtrl.animateTo(
          _scrollCtrl.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        ),
      );
    });
  }

  Future<void> _send([String? overridePrompt]) async {
    final prompt = (overridePrompt ?? _inputCtrl.text).trim();
    if (prompt.isEmpty || _sending) return;
    if (overridePrompt == null) _inputCtrl.clear();

    final cancelToken = CancelToken();
    _cancelToken = cancelToken;

    setState(() {
      _sending = true;
      _messages.add(
        _ChatMessage(
          id: 'u_${DateTime.now().microsecondsSinceEpoch}',
          role: 'user',
          text: prompt,
        ),
      );
    });
    _scrollToBottom();
    unawaited(_saveHistory());

    try {
      final res = await ref.read(toolsRepositoryProvider).askOrbi(
            prompt,
            context: _buildContextPayload(),
            sessionState: _buildSessionState(),
            cancelToken: cancelToken,
          );
      if (!mounted) return;
      setState(() {
        _playbookState = res.playbookState;
        if (res.resolvedDevice != null) {
          _resolvedDevice = res.resolvedDevice;
        }
        if (res.resolvedOnu != null) {
          _resolvedOnu = res.resolvedOnu;
        }
        _lastPagination = res.pagination;
        if (res.sessionState.isNotEmpty) {
          _serverSessionState = Map<String, Object?>.from(res.sessionState);
        }
        _messages.add(
          _ChatMessage(
            id: 'a_${DateTime.now().microsecondsSinceEpoch}',
            role: 'assistant',
            text: res.answer.isNotEmpty ? res.answer : 'No response text returned.',
            interactionId: res.interactionId,
            state: res.state,
            intent: res.intent,
            cards: res.cards,
            actions: res.actions,
            suggestions: res.suggestions,
            pagination: res.pagination,
          ),
        );
        _sending = false;
      });
    } on DioException catch (e) {
      if (e.type == DioExceptionType.cancel) {
        if (mounted) {
          setState(() => _sending = false);
          AppSnack.showInfo(context, 'Request cancelled');
        }
      } else if (mounted) {
        setState(() {
          _messages.add(
            _ChatMessage(
              id: 'e_${DateTime.now().microsecondsSinceEpoch}',
              role: 'assistant',
              text: 'Unable to reach Orbi AI. Check connectivity and try again.',
              isError: true,
            ),
          );
          _sending = false;
        });
      }
    } on AppFailure catch (e) {
      if (mounted) {
        setState(() {
          _messages.add(
            _ChatMessage(
              id: 'e_${DateTime.now().microsecondsSinceEpoch}',
              role: 'assistant',
              text: e.message,
              isError: true,
            ),
          );
          _sending = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _messages.add(
            _ChatMessage(
              id: 'e_${DateTime.now().microsecondsSinceEpoch}',
              role: 'assistant',
              text: 'Unexpected error while querying Orbi AI.',
              isError: true,
            ),
          );
          _sending = false;
        });
      }
    } finally {
      _cancelToken = null;
      _scrollToBottom();
      unawaited(_saveHistory());
    }
  }

  Future<void> _handleAction(OrbiAction action) async {
    if (action.isExecutable) {
      final confirmMessage = action.confirmText.isNotEmpty
          ? action.confirmText
          : 'Execute "${action.label}" on the target device?';
      final ok = await AppBottomSheet.confirm(
        context: context,
        title: action.label,
        message: confirmMessage,
        confirmLabel: 'Execute',
        danger: action.isSensitiveWrite,
      );
      if (!ok || !mounted) return;

      if (action.isSensitiveWrite) {
        final authed = await ref
            .read(biometricGuardProvider.notifier)
            .confirmSensitiveWrite(action.label);
        if (!authed) {
          if (mounted) AppSnack.showError(context, 'Biometric authorization cancelled.');
          return;
        }
      }

      if (!mounted) return;
      setState(() => _sending = true);
      try {
        final res = await ref.read(toolsRepositoryProvider).executeOrbiAction(
              actionId: action.actionId,
              deviceId: action.deviceId!,
              onuId: action.onuId,
            );
        if (!mounted) return;
        setState(() {
          _messages.add(
            _ChatMessage(
              id: 'act_${DateTime.now().microsecondsSinceEpoch}',
              role: 'assistant',
              text: res.answer.isNotEmpty ? res.answer : '${action.label} completed.',
              state: res.state,
              cards: res.cards,
            ),
          );
          _sending = false;
        });
      } on AppFailure catch (e) {
        if (mounted) {
          setState(() {
            _messages.add(
              _ChatMessage(
                id: 'acte_${DateTime.now().microsecondsSinceEpoch}',
                role: 'assistant',
                text: e.message,
                isError: true,
              ),
            );
            _sending = false;
          });
        }
      } catch (_) {
        if (mounted) {
          setState(() {
            _messages.add(
              _ChatMessage(
                id: 'acte_${DateTime.now().microsecondsSinceEpoch}',
                role: 'assistant',
                text: 'Action "${action.label}" failed. Check permissions and device state.',
                isError: true,
              ),
            );
            _sending = false;
          });
        }
      } finally {
        _scrollToBottom();
        unawaited(_saveHistory());
      }
      return;
    }

    // Deep-link navigation action from backend portal href
    final route = _mapHrefToMobileRoute(action.href);
    if (route != null && mounted) {
      unawaited(context.push(route));
      return;
    }
    if (mounted) {
      AppSnack.showInfo(context, '${action.label} is available on the desktop web portal.');
    }
  }

  String? _mapHrefToMobileRoute(String href) {
    final low = href.toLowerCase();
    if (low.contains('olt-details')) {
      return _resolvedDevice != null
          ? '${AppRoutes.network}/olt/${_resolvedDevice!.id}'
          : AppRoutes.network;
    }
    if (low.contains('onu-operations')) {
      return _resolvedOnu != null
          ? '${AppRoutes.network}/onus/${_resolvedOnu!.id}'
          : AppRoutes.network;
    }
    if (low.contains('alerts')) return AppRoutes.alerts;
    if (low.contains('downtime')) return AppRoutes.downtime;
    if (low.contains('gis-map')) return AppRoutes.map;
    if (low.contains('auto-discovery')) return AppRoutes.discovery;
    if (low.contains('ip-management')) return AppRoutes.ipam;
    if (low.contains('services')) return AppRoutes.services;
    if (low.contains('leased-lines')) return AppRoutes.network;
    if (low.contains('switches') ||
        low.contains('routers') ||
        low.contains('firewalls') ||
        low.contains('servers')) {
      return _resolvedDevice != null
          ? '${AppRoutes.network}/device/${_resolvedDevice!.id}'
          : AppRoutes.network;
    }
    if (low.contains('dashboard')) return AppRoutes.pulse;
    return null;
  }

  Future<void> _sendFeedback(int idx, bool helpful) async {
    final msg = _messages[idx];
    if (msg.interactionId == null || msg.interactionId!.isEmpty) return;
    setState(() => _messages[idx] = msg.copyWith(feedback: helpful));
    unawaited(_saveHistory());
    try {
      await ref.read(toolsRepositoryProvider).sendOrbiFeedback(msg.interactionId!, helpful);
      if (mounted) AppSnack.showSuccess(context, 'Feedback recorded');
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Could not submit feedback.');
    }
  }

  String _formatCopyText(_ChatMessage msg) {
    final buf = StringBuffer(msg.text);
    for (final card in msg.cards) {
      buf.writeln('\n\n[${card.title}]');
      for (final item in card.items) {
        buf.writeln('- ${item.label}: ${item.value}');
      }
      for (final item in card.listItems) {
        buf.writeln('- ${item.title}${item.meta.isNotEmpty ? ' | ${item.meta}' : ''}');
      }
      for (var i = 0; i < card.steps.length; i++) {
        buf.writeln('${i + 1}. ${card.steps[i]}');
      }
      if (card.code.isNotEmpty) {
        buf.writeln('```\n${card.code}\n```');
      }
      if (card.columns.isNotEmpty && card.rows.isNotEmpty) {
        buf.writeln(card.columns.join(' | '));
        for (final r in card.rows) {
          buf.writeln(r.join(' | '));
        }
      }
    }
    return buf.toString();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final hasTargetChip = _resolvedDevice != null || _resolvedOnu != null;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      resizeToAvoidBottomInset: true,
      appBar: AppBar(
        titleSpacing: 0,
        title: const Row(
          children: [
            OrbiMascotLogo(size: 28, showBorder: true),
            SizedBox(width: AppSpace.x2),
            Text('Orbi AI Assistant'),
          ],
        ),
        actions: [
          if (_messages.isNotEmpty)
            IconButton(
              tooltip: 'Clear chat',
              constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
              icon: const Icon(Icons.delete_outline_rounded),
              onPressed: () => unawaited(_clearChat()),
            ),
        ],
      ),
      body: SafeArea(
        top: false,
        child: Column(
          children: [
            if (hasTargetChip)
              Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(horizontal: AppSpace.x3, vertical: AppSpace.x1),
                decoration: BoxDecoration(
                  color: c.bgSubtle,
                  border: Border(bottom: BorderSide(color: c.border)),
                ),
                child: Row(
                  children: [
                    Icon(Icons.track_changes_rounded, size: 14, color: c.accentText),
                    const SizedBox(width: AppSpace.x2),
                    Expanded(
                      child: Text(
                        _resolvedOnu != null
                            ? 'Context: ONU ${_resolvedOnu!.serialNumber}${_resolvedDevice != null ? ' on ${_resolvedDevice!.name}' : ''}'
                            : 'Context: ${_resolvedDevice!.name}${_resolvedDevice!.ipAddress.isNotEmpty ? ' (${_resolvedDevice!.ipAddress})' : ''}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: text.labelSmall?.copyWith(color: c.textSecondary),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Clear context',
                      constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                      padding: EdgeInsets.zero,
                      icon: Icon(Icons.close_rounded, size: 16, color: c.textMuted),
                      onPressed: _clearTargetContext,
                    ),
                  ],
                ),
              ),
            Expanded(
              child: !_hydrated
                  ? const Center(child: CircularProgressIndicator())
                  : _messages.isEmpty
                      ? ListView(
                          padding: const EdgeInsets.all(AppSpace.x6),
                          children: [
                            const SizedBox(height: AppSpace.x8),
                            const Center(child: OrbiMascotLogo(size: 64, showBorder: true)),
                            const SizedBox(height: AppSpace.x3),
                            Text(
                              'Ask Orbi about your network',
                              style: text.titleMedium,
                              textAlign: TextAlign.center,
                            ),
                            const SizedBox(height: AppSpace.x2),
                            Text(
                              'Diagnose OLTs, ONUs, switches, routers, IPAM, and Auto-Discovery using live OrbiNMS telemetry. Ask directly for detailed tables or CLI snippets whenever you need them.',
                              style: text.bodySmall,
                              textAlign: TextAlign.center,
                            ),
                          ],
                        )
                      : ListView.builder(
                          controller: _scrollCtrl,
                          padding: const EdgeInsets.all(AppSpace.x4),
                          itemCount: _messages.length + (_sending ? 1 : 0),
                          itemBuilder: (context, idx) {
                            if (idx >= _messages.length) {
                              return _ThinkingBubble(
                                onCancel: () => _cancelToken?.cancel('User cancelled'),
                              );
                            }
                            final msg = _messages[idx];
                            if (msg.role == 'user') {
                              return _UserBubble(text: msg.text);
                            }
                            return _AssistantBubble(
                              message: msg,
                              copyText: _formatCopyText(msg),
                              onFeedback: (helpful) => unawaited(_sendFeedback(idx, helpful)),
                              onSuggestionTap: (s) => unawaited(_send(s)),
                              onActionTap: (a) => unawaited(_handleAction(a)),
                              onShowMoreTap: () => unawaited(_send('Show next 20')),
                            );
                          },
                        ),
            ),

            if (_playbookState != null)
              Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(horizontal: AppSpace.x3, vertical: AppSpace.x2),
                decoration: BoxDecoration(
                  color: c.accentSoft,
                  border: Border(top: BorderSide(color: c.accentBorder)),
                ),
                child: Row(
                  children: [
                    Icon(Icons.account_tree_outlined, size: 16, color: c.accentText),
                    const SizedBox(width: AppSpace.x2),
                    Expanded(
                      child: Text(
                        '${_playbookState!.title} - Step ${_playbookState!.stepNum} of ${_playbookState!.totalSteps}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: text.labelMedium?.copyWith(color: c.accentText),
                      ),
                    ),
                    TextButton(
                      onPressed: _sending ? null : () => unawaited(_send('Exit playbook')),
                      child: const Text('Exit'),
                    ),
                  ],
                ),
              ),

            // Sticky quick prompts
            AppFilterChips<String>(
              selected: '',
              onSelected: (prompt) => unawaited(_send(prompt)),
              items: [
                for (final p in _quickPrompts)
                  AppChipItem(value: p, label: p),
              ],
            ),
            Divider(color: c.border, height: 1),
            Padding(
              padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x3, AppSpace.x2),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _inputCtrl,
                      minLines: 1,
                      maxLines: 4,
                      textInputAction: TextInputAction.send,
                      onSubmitted: (_) => unawaited(_send()),
                      decoration: const InputDecoration(
                        hintText: 'Ask Orbi AI...',
                        contentPadding: EdgeInsets.symmetric(horizontal: AppSpace.x3, vertical: AppSpace.x2),
                      ),
                    ),
                  ),
                  const SizedBox(width: AppSpace.x2),
                  if (_sending)
                    IconButton.filled(
                      tooltip: 'Cancel request',
                      constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
                      style: IconButton.styleFrom(backgroundColor: c.errSoft, foregroundColor: c.errText),
                      icon: const Icon(Icons.stop_rounded),
                      onPressed: () => _cancelToken?.cancel('User cancelled'),
                    )
                  else
                    IconButton.filled(
                      tooltip: 'Send prompt',
                      constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
                      style: IconButton.styleFrom(backgroundColor: c.accentFill, foregroundColor: Colors.white),
                      icon: const Icon(Icons.arrow_upward_rounded),
                      onPressed: () => unawaited(_send()),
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

class _UserBubble extends StatelessWidget {
  const _UserBubble({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Align(
      alignment: Alignment.centerRight,
      child: Container(
        margin: const EdgeInsets.only(bottom: AppSpace.x3, left: AppSpace.x10),
        padding: const EdgeInsets.symmetric(horizontal: AppSpace.x4, vertical: AppSpace.x3),
        decoration: BoxDecoration(
          color: c.accentSoft,
          borderRadius: AppRadius.lgAll,
          border: Border.all(color: c.accentBorder),
        ),
        child: Text(
          text,
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: c.textPrimary),
        ),
      ),
    );
  }
}

class _ThinkingBubble extends StatefulWidget {
  const _ThinkingBubble({required this.onCancel});
  final VoidCallback onCancel;

  @override
  State<_ThinkingBubble> createState() => _ThinkingBubbleState();
}

class _ThinkingBubbleState extends State<_ThinkingBubble>
    with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl;

  @override
  void initState() {
    super.initState();
    _ctrl = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 900),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.only(bottom: AppSpace.x3),
        padding: const EdgeInsets.symmetric(horizontal: AppSpace.x3, vertical: AppSpace.x2),
        decoration: BoxDecoration(
          color: c.bgSurface,
          borderRadius: AppRadius.lgAll,
          border: Border.all(color: c.border),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            FadeTransition(
              opacity: Tween<double>(begin: 0.45, end: 1.0).animate(_ctrl),
              child: const OrbiMascotLogo(size: 20),
            ),
            const SizedBox(width: AppSpace.x2),
            Text('Orbi is thinking...', style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(width: AppSpace.x2),
            TextButton(
              onPressed: widget.onCancel,
              child: const Text('Cancel'),
            ),
          ],
        ),
      ),
    );
  }
}

class _AssistantBubble extends StatelessWidget {
  const _AssistantBubble({
    required this.message,
    required this.copyText,
    required this.onFeedback,
    required this.onSuggestionTap,
    required this.onActionTap,
    required this.onShowMoreTap,
  });

  final _ChatMessage message;
  final String copyText;
  final ValueChanged<bool> onFeedback;
  final ValueChanged<String> onSuggestionTap;
  final ValueChanged<OrbiAction> onActionTap;
  final VoidCallback onShowMoreTap;

  Color _stateBorderColor(OrbiColors c) {
    if (message.isError || message.state == 'critical') return c.errBorder;
    if (message.state == 'warning') return c.warnBorder;
    if (message.state == 'healthy') return c.okBorder;
    return c.border;
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final segments = _parseMarkdownBlocks(message.text);
    final pg = message.pagination;

    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.only(bottom: AppSpace.x3, right: AppSpace.x4),
        padding: const EdgeInsets.all(AppSpace.x3),
        decoration: BoxDecoration(
          color: message.isError ? c.errSoft : c.bgSurface,
          borderRadius: AppRadius.lgAll,
          border: Border.all(color: _stateBorderColor(c)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (!message.isError &&
                (message.state == 'critical' || message.state == 'warning' || message.state == 'healthy'))
              Padding(
                padding: const EdgeInsets.only(bottom: AppSpace.x2),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: StatusPill(
                    label: message.state.toUpperCase(),
                    tone: message.state == 'critical'
                        ? OrbiTone.err
                        : (message.state == 'warning' ? OrbiTone.warn : OrbiTone.ok),
                    compact: true,
                  ),
                ),
              ),
            for (final seg in segments)
              if (seg.isCode)
                _CliCodeBlock(code: seg.content, language: seg.language)
              else
                Padding(
                  padding: const EdgeInsets.only(bottom: AppSpace.x2),
                  child: SelectableText(
                    seg.content,
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                          color: message.isError ? c.errText : c.textPrimary,
                          height: 1.45,
                        ),
                  ),
                ),
            for (final card in message.cards) _OrbiCardView(card: card),
            if (pg != null && pg.total > 0) ...[
              Padding(
                padding: const EdgeInsets.only(top: AppSpace.x1, bottom: AppSpace.x2),
                child: Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x1,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      'Showing ${pg.offset + 1}-${(pg.offset + pg.limit).clamp(0, pg.total)} of ${pg.total}',
                      style: Theme.of(context).textTheme.labelSmall?.copyWith(color: c.textMuted),
                    ),
                    if (pg.hasMore)
                      ActionChip(
                        avatar: const Icon(Icons.expand_more_rounded, size: 16),
                        label: Text('Show next ${pg.limit}'),
                        onPressed: onShowMoreTap,
                      ),
                  ],
                ),
              ),
            ],
            if (message.actions.isNotEmpty) ...[
              const SizedBox(height: AppSpace.x1),
              Wrap(
                spacing: AppSpace.x2,
                runSpacing: AppSpace.x1,
                children: [
                  for (final act in message.actions)
                    act.isExecutable
                        ? OutlinedButton.icon(
                            style: OutlinedButton.styleFrom(
                              foregroundColor: act.isSensitiveWrite ? c.warnText : c.accentText,
                              side: BorderSide(
                                color: act.isSensitiveWrite ? c.warnBorder : c.accentBorder,
                              ),
                              padding: const EdgeInsets.symmetric(
                                horizontal: AppSpace.x3,
                                vertical: AppSpace.x1,
                              ),
                              visualDensity: VisualDensity.compact,
                            ),
                            icon: Icon(
                              act.isSensitiveWrite
                                  ? Icons.shield_outlined
                                  : Icons.play_arrow_rounded,
                              size: 16,
                            ),
                            label: Text(act.label),
                            onPressed: () => onActionTap(act),
                          )
                        : TextButton.icon(
                            style: TextButton.styleFrom(
                              padding: const EdgeInsets.symmetric(
                                horizontal: AppSpace.x2,
                                vertical: AppSpace.x1,
                              ),
                              visualDensity: VisualDensity.compact,
                            ),
                            icon: const Icon(Icons.open_in_new_rounded, size: 14),
                            label: Text(act.label),
                            onPressed: () => onActionTap(act),
                          ),
                ],
              ),
            ],
            if (!message.isError) ...[
              Row(
                children: [
                  IconButton(
                    tooltip: 'Copy response',
                    constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                    padding: EdgeInsets.zero,
                    icon: Icon(Icons.copy_rounded, size: 16, color: c.textMuted),
                    onPressed: () async {
                      await Clipboard.setData(ClipboardData(text: copyText));
                      if (context.mounted) AppSnack.showSuccess(context, 'Copied response');
                    },
                  ),
                  IconButton(
                    tooltip: 'Share response',
                    constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                    padding: EdgeInsets.zero,
                    icon: Icon(Icons.share_outlined, size: 16, color: c.textMuted),
                    onPressed: () => unawaited(
                      SharePlus.instance.share(ShareParams(text: copyText)),
                    ),
                  ),
                  if (message.interactionId != null && message.interactionId!.isNotEmpty) ...[
                    const SizedBox(width: AppSpace.x2),
                    IconButton(
                      tooltip: 'Helpful',
                      constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                      padding: EdgeInsets.zero,
                      icon: Icon(
                        message.feedback == true ? Icons.thumb_up_rounded : Icons.thumb_up_outlined,
                        size: 16,
                        color: message.feedback == true ? c.okText : c.textMuted,
                      ),
                      onPressed: () => onFeedback(true),
                    ),
                    IconButton(
                      tooltip: 'Not helpful',
                      constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                      padding: EdgeInsets.zero,
                      icon: Icon(
                        message.feedback == false ? Icons.thumb_down_rounded : Icons.thumb_down_outlined,
                        size: 16,
                        color: message.feedback == false ? c.errText : c.textMuted,
                      ),
                      onPressed: () => onFeedback(false),
                    ),
                  ],
                ],
              ),
            ],
            if (message.suggestions.isNotEmpty) ...[
              const SizedBox(height: AppSpace.x1),
              Wrap(
                spacing: AppSpace.x2,
                runSpacing: AppSpace.x1,
                children: [
                  for (final s in message.suggestions)
                    ActionChip(
                      label: Text(s),
                      onPressed: () => onSuggestionTap(s),
                    ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _OrbiCardView extends StatelessWidget {
  const _OrbiCardView({required this.card});
  final OrbiCard card;

  Color _toneColor(OrbiColors c, String tone) => switch (tone.toLowerCase()) {
        'success' || 'ok' => c.okText,
        'warning' || 'warn' => c.warnText,
        'danger' || 'error' || 'err' || 'critical' => c.errText,
        'brand' || 'accent' => c.accentText,
        _ => c.textPrimary,
      };

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    if (card.type == 'cli' && card.code.isNotEmpty) {
      return _CliCodeBlock(code: card.code, language: card.title);
    }

    return Container(
      margin: const EdgeInsets.only(bottom: AppSpace.x2),
      padding: const EdgeInsets.all(AppSpace.x3),
      decoration: BoxDecoration(
        color: c.bgSubtle,
        borderRadius: AppRadius.mdAll,
        border: Border.all(color: c.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (card.title.isNotEmpty) ...[
            Text(
              card.title,
              style: text.labelLarge?.copyWith(color: c.textPrimary),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
          if (card.type == 'metrics' && card.items.isNotEmpty)
            Wrap(
              spacing: AppSpace.x2,
              runSpacing: AppSpace.x2,
              children: [
                for (final item in card.items)
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpace.x3,
                      vertical: AppSpace.x2,
                    ),
                    decoration: BoxDecoration(
                      color: c.bgSurface,
                      borderRadius: AppRadius.smAll,
                      border: Border.all(color: c.border),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          item.label,
                          style: text.labelSmall?.copyWith(color: c.textMuted),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          item.value,
                          style: text.bodyMedium?.copyWith(
                            color: _toneColor(c, item.tone),
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            )
          else if ((card.type == 'list' || card.type == 'timeline') && card.listItems.isNotEmpty)
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var i = 0; i < card.listItems.length; i++) ...[
                  if (i > 0) Divider(color: c.border, height: AppSpace.x3),
                  Text(
                    card.listItems[i].title,
                    style: text.bodySmall?.copyWith(
                      color: c.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  if (card.listItems[i].meta.isNotEmpty) ...[
                    const SizedBox(height: 2),
                    Text(
                      card.listItems[i].meta,
                      style: text.bodySmall?.copyWith(color: c.textSecondary),
                    ),
                  ],
                ],
              ],
            )
          else if (card.type == 'steps')
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var i = 0; i < card.steps.length; i++)
                  Padding(
                    padding: const EdgeInsets.only(bottom: AppSpace.x1),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        SizedBox(
                          width: 22,
                          child: Text(
                            '${i + 1}.',
                            style: text.bodySmall?.copyWith(
                              color: c.accentText,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                        Expanded(
                          child: Text(
                            card.steps[i],
                            style: text.bodySmall?.copyWith(color: c.textPrimary),
                          ),
                        ),
                      ],
                    ),
                  ),
                if (card.tips.isNotEmpty) ...[
                  const SizedBox(height: AppSpace.x1),
                  Divider(color: c.border, height: AppSpace.x2),
                  for (final tip in card.tips)
                    Padding(
                      padding: const EdgeInsets.only(bottom: AppSpace.x1),
                      child: Text(
                        'Tip: $tip',
                        style: text.bodySmall?.copyWith(color: c.textSecondary),
                      ),
                    ),
                ],
              ],
            )
          else if (card.type == 'table' && card.columns.isNotEmpty)
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: DataTable(
                headingRowHeight: 34,
                dataRowMinHeight: 32,
                dataRowMaxHeight: 52,
                columnSpacing: AppSpace.x4,
                columns: [
                  for (final col in card.columns)
                    DataColumn(
                      label: Text(
                        col,
                        style: text.labelSmall?.copyWith(
                          color: c.textSecondary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                ],
                rows: [
                  for (final row in card.rows)
                    DataRow(
                      cells: [
                        for (var i = 0; i < card.columns.length; i++)
                          DataCell(
                            Text(
                              i < row.length ? row[i] : '',
                              style: AppText.mono(context, size: 11, color: c.textPrimary),
                            ),
                          ),
                      ],
                    ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _CliCodeBlock extends StatelessWidget {
  const _CliCodeBlock({required this.code, required this.language});
  final String code;
  final String language;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Container(
      margin: const EdgeInsets.only(bottom: AppSpace.x2),
      decoration: BoxDecoration(
        color: c.bgSubtle,
        borderRadius: AppRadius.mdAll,
        border: Border.all(color: c.borderStrong),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x2, AppSpace.x1),
            child: Wrap(
              spacing: AppSpace.x2,
              runSpacing: AppSpace.x1,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x1,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      language.isNotEmpty ? language.toUpperCase() : 'CLI',
                      style: AppText.mono(context, size: 11, color: c.accentText),
                    ),
                    const StatusPill(
                      label: 'Verify before running on live gear',
                      tone: OrbiTone.warn,
                      compact: true,
                    ),
                  ],
                ),
                TextButton.icon(
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: code));
                    if (context.mounted) AppSnack.showSuccess(context, 'Copied CLI snippet');
                  },
                  icon: const Icon(Icons.copy_rounded, size: 14),
                  label: const Text('Copy'),
                ),
              ],
            ),
          ),
          Divider(color: c.border, height: 1),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.all(AppSpace.x3),
            child: SelectableText(
              code,
              style: AppText.mono(context, size: 12, color: c.textPrimary),
            ),
          ),
        ],
      ),
    );
  }
}

class _MdSegment {
  const _MdSegment({
    required this.content,
    required this.isCode,
    this.language = '',
  });
  final String content;
  final bool isCode;
  final String language;
}

List<_MdSegment> _parseMarkdownBlocks(String raw) {
  final regex = RegExp(r'```([a-zA-Z0-9_-]*)\r?\n([\s\S]*?)```');
  final segments = <_MdSegment>[];
  var cursor = 0;
  for (final match in regex.allMatches(raw)) {
    if (match.start > cursor) {
      final prose = raw.substring(cursor, match.start).trim();
      if (prose.isNotEmpty) {
        segments.add(_MdSegment(content: prose, isCode: false));
      }
    }
    final lang = (match.group(1) ?? '').trim();
    final code = (match.group(2) ?? '').trimRight();
    if (code.isNotEmpty) {
      segments.add(_MdSegment(content: code, isCode: true, language: lang));
    }
    cursor = match.end;
  }
  if (cursor < raw.length) {
    final tail = raw.substring(cursor).trim();
    if (tail.isNotEmpty) {
      segments.add(_MdSegment(content: tail, isCode: false));
    }
  }
  return segments.isEmpty ? <_MdSegment>[_MdSegment(content: raw, isCode: false)] : segments;
}
