import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';
import 'status_pill.dart';

class AppChipItem<T> {
  const AppChipItem({
    required this.value,
    required this.label,
    this.count,
    this.tone = OrbiTone.accent,
  });

  final T value;
  final String label;
  final int? count;
  final OrbiTone tone;
}

/// Horizontal scrollable filter chips with 48dp hit target, optional counts, and subtle edge fade.
class AppFilterChips<T> extends StatelessWidget {
  const AppFilterChips({
    super.key,
    required this.items,
    required this.selected,
    required this.onSelected,
    this.padding = const EdgeInsets.symmetric(horizontal: AppSpace.x4),
  });

  final List<AppChipItem<T>> items;
  final T selected;
  final ValueChanged<T> onSelected;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;

    return SizedBox(
      height: AppSpace.tapMin,
      child: ShaderMask(
        blendMode: BlendMode.dstIn,
        shaderCallback: (bounds) => const LinearGradient(
          begin: Alignment.centerLeft,
          end: Alignment.centerRight,
          stops: [0.0, 0.02, 0.94, 1.0],
          colors: [Colors.transparent, Colors.black, Colors.black, Colors.transparent],
        ).createShader(bounds),
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          padding: padding,
          itemCount: items.length,
          separatorBuilder: (_, _) => const SizedBox(width: AppSpace.x2),
          itemBuilder: (context, index) {
            final item = items[index];
            final isOn = item.value == selected;
            final (Color bg, Color fg, Color bd) = isOn
                ? switch (item.tone) {
                    OrbiTone.err => (c.errSoft, c.errText, c.errBorder),
                    OrbiTone.warn => (c.warnSoft, c.warnText, c.warnBorder),
                    OrbiTone.ok => (c.okSoft, c.okText, c.okBorder),
                    OrbiTone.info => (c.infoSoft, c.infoText, c.infoBorder),
                    _ => (c.accentSoft, c.accentText, c.accentBorder),
                  }
                : (c.bgSurface, c.textSecondary, c.border);

            final label = item.count != null ? '${item.label} ${item.count}' : item.label;
            return Semantics(
              button: true,
              selected: isOn,
              label: item.count != null ? '${item.label}, ${item.count}' : item.label,
              child: Center(
                child: Material(
                  color: bg,
                  shape: RoundedRectangleBorder(
                    borderRadius: AppRadius.pill,
                    side: BorderSide(color: bd, width: c.highContrast ? 1.5 : 1),
                  ),
                  clipBehavior: Clip.antiAlias,
                  child: InkWell(
                    onTap: () {
                      HapticFeedback.selectionClick();
                      onSelected(item.value);
                    },
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 40),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: AppSpace.x3,
                          vertical: AppSpace.x2,
                        ),
                        child: Text(
                          label,
                          style: Theme.of(context).textTheme.labelMedium?.copyWith(
                                color: fg,
                                fontWeight: isOn ? FontWeight.w700 : FontWeight.w600,
                                fontFeatures: const [FontFeature.tabularFigures()],
                              ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            );
          },
        ),
      ),
    );
  }
}
