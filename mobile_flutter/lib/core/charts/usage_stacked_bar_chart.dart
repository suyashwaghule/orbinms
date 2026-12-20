import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import '../utils/formatters.dart';
import '../widgets/status_pill.dart';

class UsageBucket {
  const UsageBucket({
    required this.label,
    required this.downGb,
    required this.upGb,
    this.isPartial = false,
  });

  final String label;
  final double downGb;
  final double upGb;
  final bool isPartial;

  double get totalGb => downGb + upGb;
}

/// Top-rounded stacked Down/Up GB consumption bar chart.
/// Displays ALL buckets (horizontally scrollable when > 14), paired with
/// Down | Up | Combined Total GB summary strip and Partial bucket badge.
class UsageStackedBarChart extends StatelessWidget {
  const UsageStackedBarChart({
    super.key,
    required this.buckets,
    this.height = 175,
  });

  final List<UsageBucket> buckets;
  final double height;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    if (buckets.isEmpty) {
      return SizedBox(
        height: height,
        child: Center(
          child: Text(
            'No usage records available',
            style: text.bodyMedium?.copyWith(color: c.textMuted),
          ),
        ),
      );
    }

    final totalDown = buckets.fold<double>(0, (sum, b) => sum + b.downGb);
    final totalUp = buckets.fold<double>(0, (sum, b) => sum + b.upGb);
    final combined = totalDown + totalUp;
    final hasPartial = buckets.any((b) => b.isPartial);
    final maxBucket = math.max(0.1, buckets.map((b) => b.totalGb).reduce(math.max));

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        // Down | Up | Total summary strip (responsive Wrap for narrow widths / 2x font scale)
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: AppSpace.x4,
          runSpacing: AppSpace.x2,
          children: [
            Wrap(
              spacing: AppSpace.x4,
              runSpacing: AppSpace.x1,
              children: [
                _UsageTotal(label: 'Down', value: Formatters.dataSizeGb(totalDown), color: c.infoText),
                _UsageTotal(label: 'Up', value: Formatters.dataSizeGb(totalUp), color: c.accentText),
                _UsageTotal(label: 'Total', value: Formatters.dataSizeGb(combined), color: c.textPrimary),
              ],
            ),
            if (hasPartial)
              const StatusPill(label: 'Partial', tone: OrbiTone.warn, compact: true),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        SizedBox(
          height: height,
          child: LayoutBuilder(
            builder: (context, constraints) {
              final scrollNeeded = buckets.length > 14;
              final canvasWidth = scrollNeeded
                  ? buckets.length * 30.0
                  : constraints.maxWidth;
              final chartWidget = SizedBox(
                width: canvasWidth,
                height: height,
                child: CustomPaint(
                  painter: _UsageBarPainter(
                    buckets: buckets,
                    maxBucket: maxBucket,
                    downColor: c.info,
                    upColor: c.accentFill,
                    partialStripe: c.warn,
                    gridColor: c.border,
                    labelColor: c.textMuted,
                  ),
                ),
              );
              if (!scrollNeeded) return chartWidget;
              return SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: chartWidget,
              );
            },
          ),
        ),
      ],
    );
  }
}

class _UsageTotal extends StatelessWidget {
  const _UsageTotal({required this.label, required this.value, required this.color});
  final String label;
  final String value;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: Theme.of(context).textTheme.bodySmall),
        Text(
          value,
          style: AppText.mono(context, size: 13, weight: FontWeight.w700, color: color),
        ),
      ],
    );
  }
}

class _UsageBarPainter extends CustomPainter {
  _UsageBarPainter({
    required this.buckets,
    required this.maxBucket,
    required this.downColor,
    required this.upColor,
    required this.partialStripe,
    required this.gridColor,
    required this.labelColor,
  });

  final List<UsageBucket> buckets;
  final double maxBucket;
  final Color downColor;
  final Color upColor;
  final Color partialStripe;
  final Color gridColor;
  final Color labelColor;

  @override
  void paint(Canvas canvas, Size size) {
    const topPad = 10.0;
    const bottomPad = 24.0;
    final plot = Rect.fromLTRB(0, topPad, size.width, size.height - bottomPad);
    if (plot.width <= 10 || plot.height <= 10) return;

    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 0.8;
    canvas.drawLine(Offset(plot.left, plot.top), Offset(plot.right, plot.top), gridPaint);
    canvas.drawLine(Offset(plot.left, plot.center.dy), Offset(plot.right, plot.center.dy), gridPaint);
    canvas.drawLine(Offset(plot.left, plot.bottom), Offset(plot.right, plot.bottom), gridPaint);

    final slotW = plot.width / buckets.length;
    final barW = (slotW * 0.62).clamp(6.0, 24.0);
    final labelStep = buckets.length > 14 ? 1 : math.max(1, (buckets.length / 7).ceil());

    for (var i = 0; i < buckets.length; i++) {
      final b = buckets[i];
      final cx = slotW * i + slotW / 2;
      final left = cx - barW / 2;

      final downH = (b.downGb / maxBucket) * plot.height;
      final upH = (b.upGb / maxBucket) * plot.height;
      final alpha = b.isPartial ? 0.55 : 1.0;

      if (downH > 0) {
        final rect = Rect.fromLTRB(left, plot.bottom - downH, left + barW, plot.bottom);
        if (upH <= 0) {
          canvas.drawRRect(
            RRect.fromRectAndCorners(
              rect,
              topLeft: const Radius.circular(4),
              topRight: const Radius.circular(4),
            ),
            Paint()..color = downColor.withValues(alpha: alpha),
          );
        } else {
          canvas.drawRect(rect, Paint()..color = downColor.withValues(alpha: alpha));
        }
      }

      if (upH > 0) {
        final top = plot.bottom - downH - upH;
        final rect = Rect.fromLTRB(left, top, left + barW, plot.bottom - downH);
        canvas.drawRRect(
          RRect.fromRectAndCorners(
            rect,
            topLeft: const Radius.circular(4),
            topRight: const Radius.circular(4),
          ),
          Paint()..color = upColor.withValues(alpha: alpha),
        );
      }

      if (b.isPartial) {
        canvas.drawCircle(
          Offset(cx, plot.bottom - downH - upH - 5),
          2.5,
          Paint()..color = partialStripe,
        );
      }

      if (i == 0 || i == buckets.length - 1 || i % labelStep == 0) {
        final tp = TextPainter(
          text: TextSpan(
            text: b.label,
            style: TextStyle(fontFamily: AppText.monoFamily, fontSize: 12, color: labelColor),
          ),
          textDirection: TextDirection.ltr,
        )..layout();
        tp.paint(canvas, Offset(cx - tp.width / 2, plot.bottom + 5));
      }
    }
  }

  @override
  bool shouldRepaint(covariant _UsageBarPainter old) =>
      old.buckets != buckets || old.downColor != downColor;
}
