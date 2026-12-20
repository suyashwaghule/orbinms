import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import 'status_pill.dart';

class MetricStripItem {
  const MetricStripItem({
    required this.label,
    required this.value,
    this.tone = OrbiTone.neutral,
    this.onTap,
  });

  final String label;
  final String value;
  final OrbiTone tone;
  final VoidCallback? onTap;
}

/// Compact horizontal tabular KPI row — replaces redundant boxed 2x2 KPI tiles and fake sparklines.
class MetricStrip extends StatelessWidget {
  const MetricStrip({
    super.key,
    required this.items,
    this.wrapOnSmall = false,
  });

  final List<MetricStripItem> items;
  final bool wrapOnSmall;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final theme = Theme.of(context);

    Widget buildCell(MetricStripItem item) {
      final valueColor = switch (item.tone) {
        OrbiTone.ok => c.okText,
        OrbiTone.warn => c.warnText,
        OrbiTone.err => c.errText,
        OrbiTone.info => c.infoText,
        OrbiTone.accent => c.accentText,
        OrbiTone.neutral => c.textPrimary,
      };
      final content = Padding(
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpace.x1,
          vertical: AppSpace.x2,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              item.value,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: AppText.tabular(
                (theme.textTheme.headlineSmall ?? const TextStyle()).copyWith(
                  fontSize: 20,
                  color: valueColor,
                ),
              ),
            ),
            const SizedBox(height: 2),
            Text(
              item.label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.labelMedium?.copyWith(color: c.textMuted),
            ),
          ],
        ),
      );

      if (item.onTap == null) return content;
      return Semantics(
        button: true,
        label: '${item.label}: ${item.value}',
        child: InkWell(
          onTap: item.onTap,
          borderRadius: AppRadius.smAll,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: AppSpace.tapMin),
            child: Center(child: content),
          ),
        ),
      );
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: AppSpace.x2, vertical: AppSpace.x1),
      decoration: BoxDecoration(
        color: c.bgSurface,
        borderRadius: AppRadius.lgAll,
        border: Border.all(color: c.border, width: c.highContrast ? 1.5 : 1),
      ),
      child: Row(
        children: [
          for (var i = 0; i < items.length; i++) ...[
            Expanded(child: buildCell(items[i])),
            if (i < items.length - 1)
              Container(width: 1, height: 28, color: c.border),
          ],
        ],
      ),
    );
  }
}
