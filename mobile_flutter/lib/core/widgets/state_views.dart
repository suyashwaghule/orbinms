import 'package:material_ui/material_ui.dart';

import '../errors/app_failure.dart';
import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import 'app_button.dart';

/// Unified empty state with optional contextual CTA (e.g. "Clear Filters").
class EmptyState extends StatelessWidget {
  const EmptyState({
    super.key,
    required this.icon,
    required this.title,
    this.message,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String title;
  final String? message;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Semantics(
      liveRegion: true,
      child: Center(
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x6),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 52,
                height: 52,
                decoration: BoxDecoration(
                  color: c.bgSubtle,
                  borderRadius: AppRadius.lgAll,
                  border: Border.all(color: c.border),
                ),
                child: Icon(icon, size: 24, color: c.textMuted),
              ),
              const SizedBox(height: AppSpace.x3),
              Text(
                title,
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              if (message != null && message!.isNotEmpty) ...[
                const SizedBox(height: AppSpace.x2),
                Text(
                  message!,
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: c.textMuted),
                ),
              ],
              if (actionLabel != null && onAction != null) ...[
                const SizedBox(height: AppSpace.x4),
                AppButton(
                  label: actionLabel!,
                  variant: AppButtonVariant.secondary,
                  onPressed: onAction,
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// Unified error state mapping typed AppFailure to honest copy, guaranteed Retry button,
/// and collapsible technical diagnostics.
class ErrorState extends StatefulWidget {
  const ErrorState({
    super.key,
    required this.message,
    this.technicalDetail,
    this.requestId,
    this.onRetry,
    this.retryLabel = 'Retry',
  });

  factory ErrorState.fromFailure(
    AppFailure failure, {
    Key? key,
    VoidCallback? onRetry,
    String retryLabel = 'Retry',
  }) {
    return ErrorState(
      key: key,
      message: failure.message,
      technicalDetail: failure.technicalDetail ??
          (failure.statusCode != null ? 'HTTP ${failure.statusCode}' : null),
      requestId: failure.requestId,
      onRetry: onRetry,
      retryLabel: retryLabel,
    );
  }

  final String message;
  final String? technicalDetail;
  final String? requestId;
  final VoidCallback? onRetry;
  final String retryLabel;

  @override
  State<ErrorState> createState() => _ErrorStateState();
}

class _ErrorStateState extends State<ErrorState> {
  bool _showDetails = false;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final hasTech = (widget.technicalDetail != null && widget.technicalDetail!.isNotEmpty) ||
        (widget.requestId != null && widget.requestId!.isNotEmpty);

    return Semantics(
      liveRegion: true,
      child: Center(
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x6),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 52,
                height: 52,
                decoration: BoxDecoration(
                  color: c.errSoft,
                  borderRadius: AppRadius.lgAll,
                  border: Border.all(color: c.errBorder),
                ),
                child: Icon(Icons.error_outline_rounded, size: 24, color: c.errText),
              ),
              const SizedBox(height: AppSpace.x3),
              Text(
                widget.message,
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.bodyLarge,
              ),
              if (hasTech) ...[
                const SizedBox(height: AppSpace.x2),
                AppButton(
                  label: _showDetails ? 'Hide details' : 'Show details',
                  variant: AppButtonVariant.ghost,
                  onPressed: () => setState(() => _showDetails = !_showDetails),
                ),
                if (_showDetails)
                  Container(
                    width: double.infinity,
                    margin: const EdgeInsets.only(top: AppSpace.x1),
                    padding: const EdgeInsets.all(AppSpace.x3),
                    decoration: BoxDecoration(
                      color: c.bgSubtle,
                      borderRadius: AppRadius.smAll,
                      border: Border.all(color: c.border),
                    ),
                    child: SelectableText(
                      [
                        if (widget.technicalDetail != null) widget.technicalDetail!,
                        if (widget.requestId != null) 'Request ID: ${widget.requestId}',
                      ].join('\n'),
                      style: AppText.mono(context, size: 12, color: c.textSecondary),
                    ),
                  ),
              ],
              if (widget.onRetry != null) ...[
                const SizedBox(height: AppSpace.x4),
                AppButton(
                  label: widget.retryLabel,
                  icon: Icons.refresh_rounded,
                  variant: AppButtonVariant.secondary,
                  onPressed: widget.onRetry,
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
