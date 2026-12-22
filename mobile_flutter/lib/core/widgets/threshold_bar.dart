import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import 'status_pill.dart';

/// Honest linear metric bar (replaces misleading circular Temp/Latency mini-gauges).
class ThresholdBar extends StatelessWidget {
  const ThresholdBar({
    super.key,
    required this.label,
    required this.valueText,
    required this.fraction,
    this.tone = OrbiTone.ok,
    this.height = 6,
    this.semanticLabel,
  });

  final String label;
  final String valueText;
  final double fraction;
  final OrbiTone tone;
  final double height;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final clamped = fraction.isFinite ? fraction.clamp(0.0, 1.0) : 0.0;
    final fillColor = switch (tone) {
      OrbiTone.ok => c.ok,
      OrbiTone.warn => c.warn,
      OrbiTone.err => c.err,
      OrbiTone.info => c.info,
      OrbiTone.accent => c.accentFill,
      OrbiTone.neutral => c.textMuted,
    };

    return Semantics(
      label: semanticLabel ?? '$label: $valueText',
      value: '${(clamped * 100).round()}%',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.labelMedium?.copyWith(color: c.textMuted),
                ),
              ),
              const SizedBox(width: AppSpace.x2),
              Text(
                valueText,
                style: AppText.tabular(
                  (Theme.of(context).textTheme.labelMedium ?? const TextStyle()).copyWith(
                    color: c.textPrimary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          ClipRRect(
            borderRadius: AppRadius.pill,
            child: Container(
              height: height,
              color: c.bgSubtle,
              alignment: Alignment.centerLeft,
              child: FractionallySizedBox(
                widthFactor: clamped,
                child: Container(color: fillColor),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class ProportionalSegment {
  const ProportionalSegment({
    required this.count,
    required this.color,
    required this.label,
  });

  final int count;
  final Color color;
  final String label;
}

/// Multi-segment horizontal proportion bar with rounded gaps (Optical Fleet, IPAM capacity, ONU state).
class ProportionalBar extends StatelessWidget {
  const ProportionalBar({
    super.key,
    required this.segments,
    this.height = 8,
    this.semanticLabel,
  });

  final List<ProportionalSegment> segments;
  final double height;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final visible = segments.where((s) => s.count > 0).toList();
    final total = visible.fold<int>(0, (sum, s) => sum + s.count);
    final label = semanticLabel ??
        visible.map((s) => '${s.label}: ${s.count}').join(', ');

    return Semantics(
      label: label.isEmpty ? 'No data' : label,
      child: SizedBox(
        height: height,
        child: total <= 0
            ? DecoratedBox(
                decoration: BoxDecoration(
                  color: c.bgSubtle,
                  borderRadius: AppRadius.pill,
                ),
              )
            : Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (var i = 0; i < visible.length; i++) ...[
                    Expanded(
                      flex: visible[i].count,
                      child: SizedBox(
                        height: height,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            color: visible[i].color,
                            borderRadius: AppRadius.pill,
                          ),
                        ),
                      ),
                    ),
                    if (i < visible.length - 1) const SizedBox(width: 2),
                  ],
                ],
              ),
      ),
    );
  }
}
