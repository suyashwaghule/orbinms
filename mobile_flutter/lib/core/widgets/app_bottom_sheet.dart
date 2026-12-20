import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';
import 'app_button.dart';

/// Real native draggable, stackable, keyboard-safe bottom sheet with sticky header & footer.
class AppBottomSheet {
  const AppBottomSheet._();

  static Future<T?> show<T>({
    required BuildContext context,
    required String title,
    String? subtitle,
    required Widget child,
    Widget? footer,
    bool isScrollControlled = true,
  }) {
    HapticFeedback.lightImpact();
    return showModalBottomSheet<T>(
      context: context,
      isScrollControlled: isScrollControlled,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      builder: (sheetContext) {
        final c = sheetContext.orbi;
        final bottomInset = MediaQuery.viewInsetsOf(sheetContext).bottom;
        final maxH = MediaQuery.sizeOf(sheetContext).height * 0.88;

        return Padding(
          padding: EdgeInsets.only(bottom: bottomInset),
          child: ConstrainedBox(
            constraints: BoxConstraints(
              maxHeight: maxH,
              maxWidth: AppSpace.maxContentW,
            ),
            child: Material(
              color: c.bgSurface,
              shape: RoundedRectangleBorder(
                borderRadius: AppRadius.sheetTop,
                side: BorderSide(color: c.border, width: 1),
              ),
              clipBehavior: Clip.antiAlias,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  // Grab handle
                  Padding(
                    padding: const EdgeInsets.only(top: 10, bottom: 4),
                    child: Container(
                      width: 38,
                      height: 4,
                      decoration: BoxDecoration(
                        color: c.borderStrong,
                        borderRadius: AppRadius.pill,
                      ),
                    ),
                  ),
                  // Sticky header with accessible Close button
                  Padding(
                    padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x1, AppSpace.x2, AppSpace.x2),
                    child: Row(
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                title,
                                style: Theme.of(sheetContext).textTheme.titleMedium,
                              ),
                              if (subtitle != null && subtitle.isNotEmpty) ...[
                                const SizedBox(height: 2),
                                Text(
                                  subtitle,
                                  style: Theme.of(sheetContext).textTheme.bodySmall,
                                ),
                              ],
                            ],
                          ),
                        ),
                        IconButton(
                          tooltip: 'Close',
                          constraints: const BoxConstraints(
                            minWidth: AppSpace.tapMin,
                            minHeight: AppSpace.tapMin,
                          ),
                          icon: Icon(Icons.close_rounded, color: c.textSecondary),
                          onPressed: () => Navigator.of(sheetContext).maybePop(),
                        ),
                      ],
                    ),
                  ),
                  Divider(color: c.border, height: 1),
                  // Scrollable body
                  Flexible(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.all(AppSpace.x4),
                      child: child,
                    ),
                  ),
                  // Optional sticky footer CTA
                  if (footer != null) ...[
                    Divider(color: c.border, height: 1),
                    Padding(
                      padding: const EdgeInsets.all(AppSpace.x4),
                      child: footer,
                    ),
                  ],
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  static Future<bool> confirm({
    required BuildContext context,
    required String title,
    required String message,
    String confirmLabel = 'Confirm',
    String cancelLabel = 'Cancel',
    bool danger = false,
  }) async {
    final result = await show<bool>(
      context: context,
      title: title,
      child: Text(
        message,
        style: Theme.of(context).textTheme.bodyMedium?.copyWith(
              color: context.orbi.textSecondary,
              height: 1.5,
            ),
      ),
      footer: Row(
        children: [
          Expanded(
            child: AppButton(
              label: cancelLabel,
              variant: AppButtonVariant.secondary,
              onPressed: () => Navigator.of(context).pop(false),
            ),
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: AppButton(
              label: confirmLabel,
              variant: danger ? AppButtonVariant.danger : AppButtonVariant.primary,
              onPressed: () => Navigator.of(context).pop(true),
            ),
          ),
        ],
      ),
    );
    return result ?? false;
  }
}
