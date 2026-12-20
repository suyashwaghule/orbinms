import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import '../utils/formatters.dart';
import 'chart_math.dart';

/// Gap-aware area chart for CPU / RAM / Latency / Throughput / PPS.
/// Supports unit formatting, optional Min-Max envelope ribbon, fixed 0..100%
/// scaling toggle, and interactive touch scrubbing.
class MetricAreaChart extends StatefulWidget {
  const MetricAreaChart({
    super.key,
    required this.series,
    required this.unit,
    this.color,
    this.isPercent = false,
    this.maxGap,
    this.height = 190,
    this.decimals = 1,
    this.enableHaptics = true,
  });

  final List<ChartPoint> series;
  final String unit;
  final Color? color;
  final bool isPercent;
  final Duration? maxGap;
  final double height;
  final int decimals;
  final bool enableHaptics;

  @override
  State<MetricAreaChart> createState() => _MetricAreaChartState();
}

class _MetricAreaChartState extends State<MetricAreaChart> {
  bool _lockZeroTo100 = true;
  int? _scrubIndex;

  void _updateScrub(double localDx, double plotW) {
    if (widget.series.isEmpty || plotW <= 0) return;
    final idx = ((localDx / plotW).clamp(0.0, 1.0) * (widget.series.length - 1))
        .round()
        .clamp(0, widget.series.length - 1);
    if (idx != _scrubIndex) {
      setState(() => _scrubIndex = idx);
      if (widget.enableHaptics) {
        unawaited(HapticFeedback.selectionClick());
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final stroke = widget.color ?? c.accentText;

    final activeIdx = _scrubIndex != null && _scrubIndex! < widget.series.length
        ? _scrubIndex!
        : _lastValidIndex(widget.series);
    final activePt = activeIdx != null ? widget.series[activeIdx] : null;
    final valText = activePt != null && activePt.isValid
        ? '${activePt.value!.toStringAsFixed(widget.decimals)}${widget.unit}'
        : Formatters.missing;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Text(
              valText,
              style: AppText.mono(context, size: 15, weight: FontWeight.w700, color: stroke),
            ),
            if (activePt != null) ...[
              const SizedBox(width: AppSpace.x2),
              Text(
                ChartMath.shortClock(activePt.timestamp),
                style: AppText.mono(context, size: 12, color: c.textMuted),
              ),
            ],
            const Spacer(),
            if (widget.isPercent)
              ChoiceChip(
                label: Text(
                  '0-100%',
                  style: text.labelMedium?.copyWith(
                    color: _lockZeroTo100 ? c.accentText : c.textSecondary,
                  ),
                ),
                selected: _lockZeroTo100,
                selectedColor: c.accentSoft,
                backgroundColor: c.bgSubtle,
                side: BorderSide(color: _lockZeroTo100 ? c.accentBorder : c.border),
                visualDensity: VisualDensity.compact,
                onSelected: (v) => setState(() => _lockZeroTo100 = v),
              ),
          ],
        ),
        const SizedBox(height: AppSpace.x2),
        SizedBox(
          height: widget.height,
          child: widget.series.isEmpty
              ? Center(
                  child: Text(
                    'No metric samples available',
                    style: text.bodyMedium?.copyWith(color: c.textMuted),
                  ),
                )
              : LayoutBuilder(
                  builder: (context, constraints) {
                    const leftPad = 46.0;
                    const rightPad = 8.0;
                    const topPad = 10.0;
                    const bottomPad = 22.0;
                    final plotW = math.max(1.0, constraints.maxWidth - leftPad - rightPad);
                    return GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onHorizontalDragUpdate: (d) =>
                          _updateScrub(d.localPosition.dx - leftPad, plotW),
                      onHorizontalDragEnd: (_) => setState(() => _scrubIndex = null),
                      onTapDown: (d) => _updateScrub(d.localPosition.dx - leftPad, plotW),
                      onTapUp: (_) => setState(() => _scrubIndex = null),
                      child: CustomPaint(
                        painter: _MetricAreaPainter(
                          series: widget.series,
                          forceZeroTo100: widget.isPercent && _lockZeroTo100,
                          maxGap: widget.maxGap,
                          scrubIndex: _scrubIndex,
                          strokeColor: stroke,
                          gridColor: c.border,
                          labelColor: c.textMuted,
                          gapBand: c.bgSubtle.withValues(alpha: 0.7),
                          crosshairColor: c.textSecondary,
                          decimals: widget.decimals,
                          unit: widget.unit,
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

  int? _lastValidIndex(List<ChartPoint> list) {
    for (var i = list.length - 1; i >= 0; i--) {
      if (list[i].isValid) return i;
    }
    return null;
  }
}

class _MetricAreaPainter extends CustomPainter {
  _MetricAreaPainter({
    required this.series,
    required this.forceZeroTo100,
    required this.maxGap,
    required this.scrubIndex,
    required this.strokeColor,
    required this.gridColor,
    required this.labelColor,
    required this.gapBand,
    required this.crosshairColor,
    required this.decimals,
    required this.unit,
    required this.leftPad,
    required this.rightPad,
    required this.topPad,
    required this.bottomPad,
  });

  final List<ChartPoint> series;
  final bool forceZeroTo100;
  final Duration? maxGap;
  final int? scrubIndex;
  final Color strokeColor;
  final Color gridColor;
  final Color labelColor;
  final Color gapBand;
  final Color crosshairColor;
  final int decimals;
  final String unit;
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

    final values = <double>[
      for (final p in series)
        if (p.isValid) p.value!,
      for (final p in series)
        if (p.minValue != null && p.minValue!.isFinite) p.minValue!,
      for (final p in series)
        if (p.maxValue != null && p.maxValue!.isFinite) p.maxValue!,
    ];
    final range = ChartMath.computeYRange(
      values,
      forceZeroTo100: forceZeroTo100,
      startAtZero: true,
      minSpan: forceZeroTo100 ? 100.0 : 4.0,
    );

    double yOf(double v) =>
        plot.bottom - ((v - range.min) / (range.max - range.min)).clamp(0.0, 1.0) * plot.height;
    double xOf(int i) =>
        series.length <= 1 ? plot.center.dx : plot.left + (i / (series.length - 1)) * plot.width;

    // Gridlines + unit-formatted labels
    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 0.8;
    for (var s = 0; s <= 3; s++) {
      final v = range.min + (range.max - range.min) * s / 3;
      final y = yOf(v);
      canvas.drawLine(Offset(plot.left, y), Offset(plot.right, y), gridPaint);
      _paintText(
        canvas,
        '${v.toStringAsFixed(v >= 10 ? 0 : decimals)}$unit',
        Offset(leftPad - 5, y - 7),
        labelColor,
        right: true,
      );
    }

    final split = ChartMath.splitGapAware(series, maxGap: maxGap);
    for (final gap in split.gaps) {
      final r = Rect.fromLTRB(xOf(gap.startIndex), plot.top, xOf(gap.endIndex), plot.bottom);
      canvas.drawRect(r, Paint()..color = gapBand);
    }

    final linePaint = Paint()
      ..color = strokeColor
      ..strokeWidth = 2.1
      ..style = PaintingStyle.stroke
      ..strokeJoin = StrokeJoin.round
      ..strokeCap = StrokeCap.round;

    for (final seg in split.segments) {
      if (seg.isEmpty) continue;

      // Optional Min-Max envelope ribbon
      final hasBand = seg.every(
        (i) => series[i].minValue != null && series[i].maxValue != null,
      );
      if (hasBand && seg.length > 1) {
        final env = Path();
        for (var k = 0; k < seg.length; k++) {
          final i = seg[k];
          final pt = Offset(xOf(i), yOf(series[i].maxValue!));
          if (k == 0) {
            env.moveTo(pt.dx, pt.dy);
          } else {
            env.lineTo(pt.dx, pt.dy);
          }
        }
        for (var k = seg.length - 1; k >= 0; k--) {
          final i = seg[k];
          env.lineTo(xOf(i), yOf(series[i].minValue!));
        }
        env.close();
        canvas.drawPath(env, Paint()..color = strokeColor.withValues(alpha: 0.14));
      }

      if (seg.length == 1) {
        final i = seg.first;
        canvas.drawCircle(Offset(xOf(i), yOf(series[i].value!)), 3.5, Paint()..color = strokeColor);
        continue;
      }

      final path = Path();
      for (var k = 0; k < seg.length; k++) {
        final i = seg[k];
        final pt = Offset(xOf(i), yOf(series[i].value!));
        if (k == 0) {
          path.moveTo(pt.dx, pt.dy);
        } else {
          path.lineTo(pt.dx, pt.dy);
        }
      }
      final area = Path.from(path)
        ..lineTo(xOf(seg.last), plot.bottom)
        ..lineTo(xOf(seg.first), plot.bottom)
        ..close();
      canvas.drawPath(
        area,
        Paint()
          ..shader = LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: <Color>[
              strokeColor.withValues(alpha: 0.24),
              strokeColor.withValues(alpha: 0.01),
            ],
          ).createShader(plot),
      );
      canvas.drawPath(path, linePaint);
    }

    // X-axis first / last timestamps
    if (series.isNotEmpty) {
      _paintText(canvas, ChartMath.shortClock(series.first.timestamp), Offset(plot.left, plot.bottom + 5), labelColor);
      if (series.length > 1) {
        _paintText(
          canvas,
          ChartMath.shortClock(series.last.timestamp),
          Offset(plot.right, plot.bottom + 5),
          labelColor,
          right: true,
        );
      }
    }

    // Crosshair scrubber
    if (scrubIndex != null && scrubIndex! < series.length) {
      final x = xOf(scrubIndex!);
      canvas.drawLine(
        Offset(x, plot.top),
        Offset(x, plot.bottom),
        Paint()
          ..color = crosshairColor.withValues(alpha: 0.7)
          ..strokeWidth = 1.2,
      );
      final pt = series[scrubIndex!];
      if (pt.isValid) {
        final y = yOf(pt.value!);
        canvas.drawCircle(Offset(x, y), 5, Paint()..color = strokeColor);
        canvas.drawCircle(Offset(x, y), 2.5, Paint()..color = Colors.white);
      }
    }
  }

  void _paintText(
    Canvas canvas,
    String text,
    Offset pos,
    Color color, {
    bool right = false,
  }) {
    final tp = TextPainter(
      text: TextSpan(
        text: text,
        style: TextStyle(fontFamily: AppText.monoFamily, fontSize: 12, color: color),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    tp.paint(canvas, Offset(right ? pos.dx - tp.width : pos.dx, pos.dy));
  }

  @override
  bool shouldRepaint(covariant _MetricAreaPainter old) =>
      old.series != series ||
      old.scrubIndex != scrubIndex ||
      old.forceZeroTo100 != forceZeroTo100 ||
      old.strokeColor != strokeColor;
}
