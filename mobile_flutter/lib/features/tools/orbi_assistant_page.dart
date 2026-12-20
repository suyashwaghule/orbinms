import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/errors/app_failure.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'tools_repository.dart';

class _ChatMessage {
  const _ChatMessage({
    required this.id,
    required this.role,
    required this.text,
    this.interactionId,
    this.suggestions = const <String>[],
    this.feedback,
    this.isError = false,
  });

  final String id;
  /// 'user' or 'assistant'
  final String role;
  final String text;
  final String? interactionId;
  final List<String> suggestions;
  /// true = helpful, false = not helpful, null = unset
  final bool? feedback;
  final bool isError;

  _ChatMessage copyWith({bool? feedback}) => _ChatMessage(
        id: id,
        role: role,
        text: text,
        interactionId: interactionId,
        suggestions: suggestions,
        feedback: feedback ?? this.feedback,
        isError: isError,
      );

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'role': role,
        'text': text,
        'interaction_id': interactionId,
        'suggestions': suggestions,
        'feedback': feedback,
        'is_error': isError,
      };

  static _ChatMessage fromJson(Map<String, Object?> m) {
    final rawSugs = m['suggestions'];
    return _ChatMessage(
      id: (m['id'] ?? '').toString(),
      role: (m['role'] ?? 'assistant').toString(),
      text: (m['text'] ?? '').toString(),
      interactionId: m['interaction_id']?.toString(),
      suggestions: rawSugs is List<Object?>
          ? rawSugs.map((e) => e.toString()).toList()
          : const <String>[],
      feedback: m['feedback'] is bool ? m['feedback']! as bool : null,
      isError: m['is_error'] == true,
    );
  }
}

class OrbiAssistantPage extends ConsumerStatefulWidget {
  const OrbiAssistantPage({super.key});

  @override
  ConsumerState<OrbiAssistantPage> createState() => _OrbiAssistantPageState();
}

class _OrbiAssistantPageState extends ConsumerState<OrbiAssistantPage> {
  static const String _historyKey = 'orbi_assistant_history_v1';
  static const List<String> _quickPrompts = <String>[
    'Check offline OLTs',
    'Weak RX ONUs below -27 dBm',
    'Show BGP peer flap triage CLI',
    'Explain LOS vs Dying Gasp',
  ];

  final TextEditingController _inputCtrl = TextEditingController();
  final ScrollController _scrollCtrl = ScrollController();
  final List<_ChatMessage> _messages = <_ChatMessage>[];
  CancelToken? _cancelToken;
  bool _sending = false;
  bool _hydrated = false;

  @override
  void initState() {
    super.initState();
    unawaited(_loadHistory());
  }

  @override
  void dispose() {
    _cancelToken?.cancel('Screen closed');
    _inputCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadHistory() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(_historyKey);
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
      if (mounted) setState(() => _hydrated = true);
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
    });
    await _saveHistory();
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
            cancelToken: cancelToken,
          );
      if (!mounted) return;
      setState(() {
        _messages.add(
          _ChatMessage(
            id: 'a_${DateTime.now().microsecondsSinceEpoch}',
            role: 'assistant',
            text: res.answer.isNotEmpty ? res.answer : 'No response text returned.',
            interactionId: res.interactionId,
            suggestions: res.suggestions,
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

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      resizeToAvoidBottomInset: true,
      appBar: AppBar(
        title: const Text('Orbi AI Assistant'),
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
            Expanded(
              child: !_hydrated
                  ? const Center(child: CircularProgressIndicator())
                  : _messages.isEmpty
                      ? ListView(
                          padding: const EdgeInsets.all(AppSpace.x6),
                          children: [
                            const SizedBox(height: AppSpace.x8),
                            Icon(Icons.auto_awesome_outlined, size: 42, color: c.accentText),
                            const SizedBox(height: AppSpace.x3),
                            Text(
                              'Ask Orbi about your network',
                              style: text.titleMedium,
                              textAlign: TextAlign.center,
                            ),
                            const SizedBox(height: AppSpace.x2),
                            Text(
                              'Query OLT health, optical drift, alert triage, or vendor CLI templates. Always verify generated commands before running on live gear.',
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
                              onFeedback: (helpful) => unawaited(_sendFeedback(idx, helpful)),
                              onSuggestionTap: (s) => unawaited(_send(s)),
                            );
                          },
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
              opacity: Tween<double>(begin: 0.35, end: 1.0).animate(_ctrl),
              child: Icon(Icons.auto_awesome_rounded, size: 16, color: c.accentText),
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
    required this.onFeedback,
    required this.onSuggestionTap,
  });

  final _ChatMessage message;
  final ValueChanged<bool> onFeedback;
  final ValueChanged<String> onSuggestionTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final segments = _parseMarkdownBlocks(message.text);

    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.only(bottom: AppSpace.x3, right: AppSpace.x6),
        padding: const EdgeInsets.all(AppSpace.x3),
        decoration: BoxDecoration(
          color: message.isError ? c.errSoft : c.bgSurface,
          borderRadius: AppRadius.lgAll,
          border: Border.all(color: message.isError ? c.errBorder : c.border),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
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
            if (!message.isError) ...[
              Row(
                children: [
                  IconButton(
                    tooltip: 'Copy response',
                    constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                    padding: EdgeInsets.zero,
                    icon: Icon(Icons.copy_rounded, size: 16, color: c.textMuted),
                    onPressed: () async {
                      await Clipboard.setData(ClipboardData(text: message.text));
                      if (context.mounted) AppSnack.showSuccess(context, 'Copied response');
                    },
                  ),
                  IconButton(
                    tooltip: 'Share response',
                    constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                    padding: EdgeInsets.zero,
                    icon: Icon(Icons.share_outlined, size: 16, color: c.textMuted),
                    onPressed: () => unawaited(
                      SharePlus.instance.share(ShareParams(text: message.text)),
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
