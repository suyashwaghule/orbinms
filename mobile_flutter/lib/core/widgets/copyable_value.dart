import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import 'app_snack.dart';

/// Inline tap-to-copy field with checkmark swap, haptic confirmation, and echoed value snippet.
class CopyableValue extends StatefulWidget {
  const CopyableValue({
    super.key,
    required this.value,
    this.label,
    this.monospace = true,
  });

  final String value;
  final String? label;
  final bool monospace;

  @override
  State<CopyableValue> createState() => _CopyableValueState();
}

class _CopyableValueState extends State<CopyableValue> {
  bool _copied = false;

  Future<void> _copy() async {
    final text = widget.value.trim();
    if (text.isEmpty) return;
    await Clipboard.setData(ClipboardData(text: text));
    await HapticFeedback.lightImpact();
    if (!mounted) return;
    setState(() => _copied = true);
    final preview = text.length > 24 ? '${text.substring(0, 24)}...' : text;
    AppSnack.showSuccess(
      context,
      widget.label != null ? 'Copied ${widget.label}: $preview' : 'Copied $preview',
    );
    await Future<void>.delayed(const Duration(milliseconds: 1400));
    if (mounted) setState(() => _copied = false);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final style = widget.monospace
        ? AppText.mono(context, size: 13)
        : Theme.of(context).textTheme.bodyMedium?.copyWith(
              color: c.textPrimary,
              fontWeight: FontWeight.w500,
            );

    return Semantics(
      button: true,
      label: 'Copy ${widget.label ?? widget.value}',
      child: InkWell(
        onTap: _copy,
        borderRadius: AppRadius.smAll,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: AppSpace.tapMin),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AppSpace.x2, vertical: AppSpace.x2),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Flexible(
                  child: Text(
                    widget.value,
                    overflow: TextOverflow.ellipsis,
                    style: style,
                  ),
                ),
                const SizedBox(width: AppSpace.x2),
                Icon(
                  _copied ? Icons.check_rounded : Icons.copy_rounded,
                  size: 16,
                  color: _copied ? c.okText : c.textMuted,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
