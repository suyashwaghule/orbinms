import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';
import '../utils/formatters.dart';

/// Standard safe-area aware scaffold with optional stale/offline banner and tablet content clamp.
class AppScaffold extends StatelessWidget {
  const AppScaffold({
    super.key,
    this.title,
    this.titleWidget,
    this.actions,
    this.leading,
    required this.body,
    this.floatingActionButton,
    this.isOffline = false,
    this.staleSyncedAt,
    this.onRetryBanner,
    this.bottomBar,
    this.maxWidth = AppSpace.maxContentW,
  });

  final String? title;
  final Widget? titleWidget;
  final List<Widget>? actions;
  final Widget? leading;
  final Widget body;
  final Widget? floatingActionButton;
  final bool isOffline;
  final DateTime? staleSyncedAt;
  final VoidCallback? onRetryBanner;
  final Widget? bottomBar;
  final double? maxWidth;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final showBanner = isOffline || staleSyncedAt != null;
    final bannerText = isOffline
        ? (staleSyncedAt != null
            ? 'Offline -- showing saved data (${Formatters.relativeTime(staleSyncedAt)})'
            : 'Offline -- waiting to reconnect')
        : 'Saved snapshot from ${Formatters.relativeTime(staleSyncedAt)}';

    final bodyContent = maxWidth != null
        ? Center(
            child: ConstrainedBox(
              constraints: BoxConstraints(maxWidth: maxWidth!),
              child: body,
            ),
          )
        : body;

    return Scaffold(
      appBar: (title != null || titleWidget != null)
          ? AppBar(
              leading: leading,
              title: titleWidget ?? Text(title!),
              actions: actions,
            )
          : null,
      body: SafeArea(
        child: Column(
          children: [
            if (showBanner)
              Semantics(
                liveRegion: true,
                child: Container(
                  width: double.infinity,
                  padding: const EdgeInsets.symmetric(
                    horizontal: AppSpace.x4,
                    vertical: AppSpace.x2,
                  ),
                  decoration: BoxDecoration(
                    color: isOffline ? c.warnSoft : c.infoSoft,
                    border: Border(
                      bottom: BorderSide(
                        color: isOffline ? c.warnBorder : c.infoBorder,
                      ),
                    ),
                  ),
                  child: Row(
                    children: [
                      Icon(
                        isOffline ? Icons.wifi_off_rounded : Icons.schedule_rounded,
                        size: 16,
                        color: isOffline ? c.warnText : c.infoText,
                      ),
                      const SizedBox(width: AppSpace.x2),
                      Expanded(
                        child: Text(
                          bannerText,
                          style: Theme.of(context).textTheme.labelMedium?.copyWith(
                                color: isOffline ? c.warnText : c.infoText,
                              ),
                        ),
                      ),
                      if (onRetryBanner != null)
                        TextButton(
                          onPressed: onRetryBanner,
                          style: TextButton.styleFrom(
                            minimumSize: const Size(AppSpace.tapMin, 36),
                            foregroundColor: isOffline ? c.warnText : c.infoText,
                          ),
                          child: const Text('Retry'),
                        ),
                    ],
                  ),
                ),
              ),
            Expanded(child: bodyContent),
          ],
        ),
      ),
      bottomNavigationBar: bottomBar,
      floatingActionButton: floatingActionButton,
    );
  }
}
