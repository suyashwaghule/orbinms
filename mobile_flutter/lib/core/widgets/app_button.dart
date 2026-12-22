import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';

enum AppButtonVariant { primary, secondary, danger, ghost }

/// Unified 48dp minimum touch target button with built-in loading state preserving width.
class AppButton extends StatelessWidget {
  const AppButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.variant = AppButtonVariant.primary,
    this.icon,
    this.leading,
    this.loading = false,
    this.expand = false,
    this.enableHaptics = true,
  });

  final String label;
  final VoidCallback? onPressed;
  final AppButtonVariant variant;
  final IconData? icon;
  final Widget? leading;
  final bool loading;
  final bool expand;
  final bool enableHaptics;

  void _handleTap() {
    if (loading || onPressed == null) return;
    if (enableHaptics) {
      HapticFeedback.lightImpact();
    }
    onPressed!();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final enabled = onPressed != null && !loading;

    final (Color bg, Color fg, BorderSide side) = switch (variant) {
      AppButtonVariant.primary => (
          c.accentFill,
          c.onAccentFill,
          BorderSide.none,
        ),
      AppButtonVariant.secondary => (
          c.bgSubtle,
          c.textPrimary,
          BorderSide(color: c.borderStrong, width: c.highContrast ? 1.5 : 1),
        ),
      AppButtonVariant.danger => (
          c.errSoft,
          c.errText,
          BorderSide(color: c.errBorder, width: c.highContrast ? 1.5 : 1),
        ),
      AppButtonVariant.ghost => (
          Colors.transparent,
          c.accentText,
          BorderSide.none,
        ),
    };

    final child = Stack(
      alignment: Alignment.center,
      children: [
        Opacity(
          opacity: loading ? 0 : 1,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              if (leading != null) ...[
                leading!,
                const SizedBox(width: AppSpace.x2),
              ] else if (icon != null) ...[
                Icon(icon, size: 18, color: fg),
                const SizedBox(width: AppSpace.x2),
              ],
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.labelLarge?.copyWith(color: fg),
                ),
              ),
            ],
          ),
        ),
        if (loading)
          SizedBox(
            width: 18,
            height: 18,
            child: CircularProgressIndicator(
              strokeWidth: 2.2,
              valueColor: AlwaysStoppedAnimation<Color>(fg),
            ),
          ),
      ],
    );

    final button = Material(
      color: enabled ? bg : bg.withValues(alpha: variant == AppButtonVariant.ghost ? 0 : 0.65),
      shape: RoundedRectangleBorder(borderRadius: AppRadius.mdAll, side: side),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: enabled ? _handleTap : null,
        child: ConstrainedBox(
          constraints: const BoxConstraints(
            minHeight: AppSpace.tapMin,
            minWidth: AppSpace.tapMin,
          ),
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpace.x4,
              vertical: AppSpace.x3,
            ),
            child: Opacity(
              opacity: enabled || loading ? 1 : 0.72,
              child: child,
            ),
          ),
        ),
      ),
    );

    return expand ? SizedBox(width: double.infinity, child: button) : button;
  }
}
