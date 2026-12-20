import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import '../utils/formatters.dart';
import '../widgets/status_pill.dart';

/// Clean horizontal linear metric bar replacing misleading CPU/Temp/Latency circular mini-gauges.
class MetricLinearBar extends StatelessWidget {
  const MetricLinearBar({
    super.key,
    required this.label,
    required this.value,
    required this.max,
    required this.unit,
    this.warnThreshold,
    this.critThreshold,
    this.decimals = 0,
    this.height = 8,
  });

  final String label;
  final double? value;
  final double max;
  final String unit;
  final double? warnThreshold;
  final double? critThreshold;
  final int decimals;
  final double height;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final hasValue = value != null && value!.isFinite && max > 0;
    final clampedFraction = hasValue ? (value! / max).clamp(0.0, 1.0) : 0.0;

    final OrbiTone tone;
    if (!hasValue) {
      tone = OrbiTone.neutral;
    } else if (critThreshold != null && value! >= critThreshold!) {
      tone = OrbiTone.err;
    } else if (warnThreshold != null && value! >= warnThreshold!) {
      tone = OrbiTone.warn;
    } else {
      tone = OrbiTone.ok;
    }

    final fillColor = switch (tone) {
      OrbiTone.ok => c.ok,
      OrbiTone.warn => c.warn,
      OrbiTone.err => c.err,
      OrbiTone.info => c.info,
      OrbiTone.accent => c.accentFill,
      OrbiTone.neutral => c.borderStrong,
    };

    final valueText = hasValue
        ? '${value!.toStringAsFixed(decimals)}$unit'
        : Formatters.missing;
    final maxText = '${max.toStringAsFixed(decimals)}$unit max';

    return Semantics(
      label: '$label $valueText of $maxText',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  label,
                  style: text.labelMedium?.copyWith(color: c.textSecondary),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              Text(
                valueText,
                style: AppText.mono(
                  context,
                  size: 13,
                  weight: FontWeight.w700,
                  color: hasValue ? c.textPrimary : c.textMuted,
                ),
              ),
              const SizedBox(width: AppSpace.x1),
              Text(
                '/ $maxText',
                style: text.bodySmall?.copyWith(color: c.textMuted),
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x2),
          LayoutBuilder(
            builder: (context, constraints) {
              final w = constraints.maxWidth;
              return SizedBox(
                height: height + 2,
                child: Stack(
                  alignment: Alignment.centerLeft,
                  children: [
                    Container(
                      height: height,
                      width: w,
                      decoration: BoxDecoration(
                        color: c.bgSubtle,
                        borderRadius: AppRadius.pill,
                      ),
                    ),
                    if (hasValue && clampedFraction > 0)
                      Container(
                        height: height,
                        width: (w * clampedFraction).clamp(height, w),
                        decoration: BoxDecoration(
                          color: fillColor,
                          borderRadius: AppRadius.pill,
                        ),
                      ),
                    if (warnThreshold != null && max > 0)
                      Positioned(
                        left: ((warnThreshold! / max).clamp(0.0, 1.0) * w) - 0.75,
                        child: Container(
                          width: 1.5,
                          height: height + 2,
                          color: c.bgCanvas.withValues(alpha: 0.9),
                        ),
                      ),
                  ],
                ),
              );
            },
          ),
        ],
      ),
    );
  }
}
