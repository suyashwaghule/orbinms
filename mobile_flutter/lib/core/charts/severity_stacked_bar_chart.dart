import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import 'chart_math.dart';

class SeverityBucket {
  const SeverityBucket({
    required this.label,
    required this.critical,
    required this.warning,
    required this.info,
  });

  final String label;
  final int critical;
  final int warning;
  final int info;

  int get total => critical + warning + info;
}

/// Stacked Critical / Warning / Info bar chart with strictly integer Y-axis ticks,
/// top-corner rounding only, peak count annotation, and tap-bar-to-filter support.
class SeverityStackedBarChart extends StatelessWidget {
  const SeverityStackedBarChart({
    super.key,
    required this.buckets,
    this.selectedIndex,
    this.onBarTap,
    this.height = 180,
  });

  final List<SeverityBucket> buckets;
  final int? selectedIndex;
  final ValueChanged<int>? onBarTap;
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
            'No alert activity recorded',
            style: text.bodyMedium?.copyWith(color: c.textMuted),
          ),
        ),
      );
    }

    final maxTotal = buckets.map((b) => b.total).reduce(math.max);
    final ticks = ChartMath.niceIntegerTicks(maxTotal, targetIntervals: 4);
    final yMax = ticks.last.toDouble();
    final peakIdx = maxTotal > 0
        ? buckets.indexWhere((b) => b.total == maxTotal)
        : -1;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        // Calm legend row
        Wrap(
          spacing: AppSpace.x4,
          runSpacing: 4,
          children: [
            _Swatch(color: c.err, label: 'Critical'),
            _Swatch(color: c.warn, label: 'Warning'),
            _Swatch(color: c.info, label: 'Info'),
          ],
        ),
        const SizedBox(height: AppSpace.x2),
        SizedBox(
          height: height,
          child: LayoutBuilder(
            builder: (context, constraints) {
              const leftPad = 32.0;
              const rightPad = 6.0;
              const topPad = 18.0;
              const bottomPad = 22.0;
              final plotW = math.max(1.0, constraints.maxWidth - leftPad - rightPad);

              return GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTapUp: onBarTap == null
                    ? null
                    : (d) {
                        final dx = d.localPosition.dx - leftPad;
                        if (dx < 0 || dx > plotW) return;
                        final idx = ((dx / plotW) * buckets.length)
                            .floor()
                            .clamp(0, buckets.length - 1);
                        onBarTap!(idx);
                      },
                child: CustomPaint(
                  painter: _SeverityStackedBarPainter(
                    buckets: buckets,
                    ticks: ticks,
                    yMax: yMax,
                    peakIndex: peakIdx,
                    selectedIndex: selectedIndex,
                    critColor: c.err,
                    warnColor: c.warn,
                    infoColor: c.info,
                    gridColor: c.border,
                    labelColor: c.textMuted,
                    highlightColor: c.accentFill.withValues(alpha: 0.14),
                    peakColor: c.textPrimary,
                    leftPad: leftPad,
                    rightPad: rightPad,
                    topPad: topPad,
                    bottomPad: bottomPad,
                  ),
                ),
              );
            },
          ),
        ),
      ],
    );
  }
}

class _Swatch extends StatelessWidget {
  const _Swatch({required this.color, required this.label});
  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(2)),
        ),
        const SizedBox(width: 5),
        Text(label, style: Theme.of(context).textTheme.bodySmall),
      ],
    );
  }
}

class _SeverityStackedBarPainter extends CustomPainter {
  _SeverityStackedBarPainter({
    required this.buckets,
    required this.ticks,
    required this.yMax,
    required this.peakIndex,
    required this.selectedIndex,
    required this.critColor,
    required this.warnColor,
    required this.infoColor,
    required this.gridColor,
    required this.labelColor,
    required this.highlightColor,
    required this.peakColor,
    required this.leftPad,
    required this.rightPad,
    required this.topPad,
    required this.bottomPad,
  });

  final List<SeverityBucket> buckets;
  final List<int> ticks;
  final double yMax;
  final int peakIndex;
  final int? selectedIndex;
  final Color critColor;
  final Color warnColor;
  final Color infoColor;
  final Color gridColor;
  final Color labelColor;
  final Color highlightColor;
  final Color peakColor;
  final double leftPad;
  final double rightPad;
  final double topPad;
  final double bottomPad;

  @override
  void paint(Canvas canvas, Size size) {
    final plot = Rect.fromLTRB(
      leftPad,
      topPad,
      size.width - rightPad,
      size.height - bottomPad,
    );
    if (plot.width <= 10 || plot.height <= 10) return;

    // 1. Integer Y-axis ticks & gridlines
    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 0.8;
    for (final tick in ticks) {
      final frac = yMax <= 0 ? 0.0 : tick / yMax;
      final y = plot.bottom - frac * plot.height;
      canvas.drawLine(Offset(plot.left, y), Offset(plot.right, y), gridPaint);
      _paintText(canvas, tick.toString(), Offset(leftPad - 6, y - 7), labelColor, right: true);
    }

    // 2. Stacked bars (top-corner rounding ONLY on topmost non-zero segment)
    final slotW = plot.width / buckets.length;
    final barW = (slotW * 0.72).clamp(5.0, 22.0);
    final labelStep = math.max(1, (buckets.length / 5).ceil());
    final trackPaint = Paint()..color = gridColor.withValues(alpha: 0.25);
    double lastLabelRight = double.negativeInfinity;

    for (var i = 0; i < buckets.length; i++) {
      final b = buckets[i];
      final cx = plot.left + slotW * i + slotW / 2;
      final left = cx - barW / 2;

      // Subtle slot track so sparse alerts still feel structured
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromLTRB(left, plot.top, left + barW, plot.bottom),
          Radius.circular(math.min(4.0, barW / 2)),
        ),
        trackPaint,
      );

      if (selectedIndex == i) {
        canvas.drawRect(
          Rect.fromLTWH(plot.left + slotW * i, plot.top, slotW, plot.height),
          Paint()..color = highlightColor,
        );
      }

      var curBottom = plot.bottom;
      final segments = <(int, Color)>[
        if (b.info > 0) (b.info, infoColor),
        if (b.warning > 0) (b.warning, warnColor),
        if (b.critical > 0) (b.critical, critColor),
      ];

      for (var s = 0; s < segments.length; s++) {
        final (count, color) = segments[s];
        final h = (count / yMax) * plot.height;
        final top = curBottom - h;
        final isTop = s == segments.length - 1;
        final r = math.min(4.0, barW / 2);

        if (isTop) {
          canvas.drawRRect(
            RRect.fromRectAndCorners(
              Rect.fromLTRB(left, top, left + barW, curBottom),
              topLeft: Radius.circular(r),
              topRight: Radius.circular(r),
            ),
            Paint()..color = color,
          );
        } else {
          canvas.drawRect(
            Rect.fromLTRB(left, top, left + barW, curBottom),
            Paint()..color = color,
          );
        }
        curBottom = top;
      }

      if (i == peakIndex && b.total > 0) {
        _paintText(
          canvas,
          b.total.toString(),
          Offset(cx, curBottom - 16),
          peakColor,
          centerX: true,
          bold: true,
        );
      }

      // Collision-free X-axis labels (never overlap like "16:0019:00")
      final wantsLabel = i == 0 || i == buckets.length - 1 || i % labelStep == 0;
      if (wantsLabel) {
        const estHalfW = 24.0;
        final labelLeft = (cx - estHalfW).clamp(plot.left, plot.right - estHalfW * 2);
        if (labelLeft >= lastLabelRight + 8.0) {
          final drawX = (i == 0)
              ? plot.left + estHalfW
              : (i == buckets.length - 1 ? plot.right - estHalfW : cx);
          _paintText(
            canvas,
            b.label,
            Offset(drawX, plot.bottom + 5),
            labelColor,
            centerX: true,
          );
          lastLabelRight = drawX + estHalfW;
        }
      }
    }
  }

  void _paintText(
    Canvas canvas,
    String value,
    Offset pos,
    Color color, {
    bool right = false,
    bool centerX = false,
    bool bold = false,
  }) {
    final tp = TextPainter(
      text: TextSpan(
        text: value,
        style: TextStyle(
          fontFamily: AppText.monoFamily,
          fontSize: 12,
          fontWeight: bold ? FontWeight.w700 : FontWeight.w400,
          color: color,
        ),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    var dx = pos.dx;
    if (right) dx -= tp.width;
    if (centerX) dx -= tp.width / 2;
    tp.paint(canvas, Offset(dx, pos.dy));
  }

  @override
  bool shouldRepaint(covariant _SeverityStackedBarPainter old) =>
      old.buckets != buckets ||
      old.selectedIndex != selectedIndex ||
      old.critColor != critColor;
}
