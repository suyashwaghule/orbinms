import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';
import 'status_pill.dart';

/// Semantic floating snackbar positioned cleanly above bottom nav with optional Undo action.
abstract final class AppSnack {
  static void show(
    BuildContext context,
    String message, {
    OrbiTone tone = OrbiTone.neutral,
    Duration duration = const Duration(seconds: 3),
    String? actionLabel,
    VoidCallback? onAction,
  }) {
    final c = context.orbi;
    final messenger = ScaffoldMessenger.maybeOf(context);
    if (messenger == null) return;

    final (IconData icon, Color iconColor, Color borderColor) = switch (tone) {
      OrbiTone.ok => (Icons.check_circle_outline_rounded, c.okText, c.okBorder),
      OrbiTone.warn => (Icons.warning_amber_rounded, c.warnText, c.warnBorder),
      OrbiTone.err => (Icons.error_outline_rounded, c.errText, c.errBorder),
      OrbiTone.info => (Icons.info_outline_rounded, c.infoText, c.infoBorder),
      OrbiTone.accent => (Icons.auto_awesome_outlined, c.accentText, c.accentBorder),
      OrbiTone.neutral => (Icons.info_outline_rounded, c.textSecondary, c.borderStrong),
    };

    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          duration: duration,
          behavior: SnackBarBehavior.floating,
          backgroundColor: c.bgElevated,
          shape: RoundedRectangleBorder(
            borderRadius: AppRadius.mdAll,
            side: BorderSide(color: borderColor, width: c.highContrast ? 1.5 : 1),
          ),
          content: Row(
            children: [
              Icon(icon, size: 18, color: iconColor),
              const SizedBox(width: AppSpace.x2),
              Expanded(
                child: Text(
                  message,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        color: c.textPrimary,
                        fontWeight: FontWeight.w500,
                      ),
                ),
              ),
            ],
          ),
          action: (actionLabel != null && onAction != null)
              ? SnackBarAction(
                  label: actionLabel,
                  textColor: c.accentText,
                  onPressed: onAction,
                )
              : null,
        ),
      );
  }

  static void showSuccess(BuildContext context, String message, {String? undoLabel, VoidCallback? onUndo}) {
    show(context, message, tone: OrbiTone.ok, actionLabel: undoLabel, onAction: onUndo);
  }

  static void showError(BuildContext context, String message) {
    show(context, message, tone: OrbiTone.err, duration: const Duration(seconds: 5));
  }

  static void showInfo(BuildContext context, String message) {
    show(context, message, tone: OrbiTone.info);
  }
}
