import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import '../utils/formatters.dart';
import 'chart_math.dart';

/// Gap-aware optical history chart focused on Rx (+ optional OLT Rx) so the Y-axis
/// zooms tightly to real 2-8 dB drift. Tx power is hidden behind a clean toggle pill.
/// Renders shaded warning/critical threshold bands, breaks lines on outage gaps,
/// and supports interactive touch-and-drag crosshair scrubbing with haptic ticks.
class OpticalTrendChart extends StatefulWidget {
  const OpticalTrendChart({
    super.key,
    required this.rxSeries,
    this.oltRxSeries = const <ChartPoint>[],
    this.txSeries = const <ChartPoint>[],
    this.opticalClass = 'B+',
    this.maxGap,
    this.height = 200,
    this.enableHaptics = true,
  });

  final List<ChartPoint> rxSeries;
  final List<ChartPoint> oltRxSeries;
  final List<ChartPoint> txSeries;
  final String opticalClass;
  final Duration? maxGap;
  final double height;
  final bool enableHaptics;

  @override
  State<OpticalTrendChart> createState() => _OpticalTrendChartState();
}

class _OpticalTrendChartState extends State<OpticalTrendChart> {
  bool _showTx = false;
  int? _scrubIndex;

  void _updateScrub(Offset localPos, double chartWidth) {
    final len = widget.rxSeries.length;
    if (len == 0 || chartWidth <= 0) return;
    final frac = (localPos.dx / chartWidth).clamp(0.0, 1.0);
    final idx = (frac * (len - 1)).round().clamp(0, len - 1);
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
    final thresholds = OpticalClassThresholds.fromClassName(widget.opticalClass);
    final hasTx = widget.txSeries.any((p) => p.isValid);

    final activeIdx = _scrubIndex != null && _scrubIndex! < widget.rxSeries.length
        ? _scrubIndex!
        : _lastValidIndex(widget.rxSeries);
    final activeRx = activeIdx != null ? widget.rxSeries[activeIdx] : null;
    final activeOltRx =
        activeIdx != null && activeIdx < widget.oltRxSeries.length ? widget.oltRxSeries[activeIdx] : null;
    final activeTx =
        _showTx && activeIdx != null && activeIdx < widget.txSeries.length ? widget.txSeries[activeIdx] : null;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        // Pinned readout header + Tx toggle pill
        Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Expanded(
              child: Wrap(
                spacing: AppSpace.x3,
                runSpacing: 2,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  _LegendReadout(
                    label: 'Rx',
                    value: Formatters.dbm(activeRx?.value),
                    color: c.okText,
                  ),
                  if (widget.oltRxSeries.any((p) => p.isValid))
                    _LegendReadout(
                      label: 'OLT Rx',
                      value: Formatters.dbm(activeOltRx?.value),
                      color: c.infoText,
                    ),
                  if (_showTx && hasTx)
                    _LegendReadout(
                      label: 'Tx',
                      value: Formatters.dbm(activeTx?.value),
                      color: c.accentText,
                    ),
                  if (activeRx != null)
                    Text(
                      ChartMath.shortClock(activeRx.timestamp),
                      style: AppText.mono(context, size: 12, color: c.textMuted),
                    ),
                ],
              ),
            ),
            if (hasTx)
              ChoiceChip(
                label: Text(
                  'Tx',
                  style: text.labelMedium?.copyWith(
                    color: _showTx ? c.accentText : c.textSecondary,
                  ),
                ),
                selected: _showTx,
                selectedColor: c.accentSoft,
                backgroundColor: c.bgSubtle,
                side: BorderSide(color: _showTx ? c.accentBorder : c.border),
                visualDensity: VisualDensity.compact,
                onSelected: (v) => setState(() => _showTx = v),
              ),
          ],
        ),
        const SizedBox(height: AppSpace.x2),
        SizedBox(
          height: widget.height,
          child: widget.rxSeries.isEmpty
              ? Center(
                  child: Text(
                    'No optical samples available',
                    style: text.bodyMedium?.copyWith(color: c.textMuted),
                  ),
                )
              : LayoutBuilder(
                  builder: (context, constraints) {
                    const leftPad = 44.0;
                    const rightPad = 8.0;
                    const topPad = 10.0;
                    const bottomPad = 22.0;
                    final plotW = math.max(1.0, constraints.maxWidth - leftPad - rightPad);

                    return GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onHorizontalDragStart: (d) =>
                          _updateScrub(Offset(d.localPosition.dx - leftPad, d.localPosition.dy), plotW),
                      onHorizontalDragUpdate: (d) =>
                          _updateScrub(Offset(d.localPosition.dx - leftPad, d.localPosition.dy), plotW),
                      onHorizontalDragEnd: (_) => setState(() => _scrubIndex = null),
                      onTapDown: (d) =>
                          _updateScrub(Offset(d.localPosition.dx - leftPad, d.localPosition.dy), plotW),
                      onTapUp: (_) => setState(() => _scrubIndex = null),
                      child: CustomPaint(
                        painter: _OpticalTrendPainter(
                          rxSeries: widget.rxSeries,
                          oltRxSeries: widget.oltRxSeries,
                          txSeries: _showTx ? widget.txSeries : const <ChartPoint>[],
                          thresholds: thresholds,
                          maxGap: widget.maxGap,
                          scrubIndex: _scrubIndex,
                          rxColor: c.ok,
                          oltRxColor: c.info,
                          txColor: c.accentText,
                          warnBand: c.warn.withValues(alpha: c.isDark ? 0.14 : 0.16),
                          critBand: c.err.withValues(alpha: c.isDark ? 0.16 : 0.14),
                          gapBand: c.bgSubtle.withValues(alpha: 0.72),
                          gridColor: c.border,
                          labelColor: c.textMuted,
                          crosshairColor: c.textSecondary,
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

class _LegendReadout extends StatelessWidget {
  const _LegendReadout({
    required this.label,
    required this.value,
    required this.color,
  });

  final String label;
  final String value;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 4),
        Text(
          '$label ',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        Text(
          value,
          style: AppText.mono(context, size: 12, weight: FontWeight.w700, color: color),
        ),
      ],
    );
  }
}

class _OpticalTrendPainter extends CustomPainter {
  _OpticalTrendPainter({
    required this.rxSeries,
    required this.oltRxSeries,
    required this.txSeries,
    required this.thresholds,
    required this.maxGap,
    required this.scrubIndex,
    required this.rxColor,
    required this.oltRxColor,
    required this.txColor,
    required this.warnBand,
    required this.critBand,
    required this.gapBand,
    required this.gridColor,
    required this.labelColor,
    required this.crosshairColor,
    required this.leftPad,
    required this.rightPad,
    required this.topPad,
    required this.bottomPad,
  });

  final List<ChartPoint> rxSeries;
  final List<ChartPoint> oltRxSeries;
  final List<ChartPoint> txSeries;
  final OpticalClassThresholds thresholds;
  final Duration? maxGap;
  final int? scrubIndex;
  final Color rxColor;
  final Color oltRxColor;
  final Color txColor;
  final Color warnBand;
  final Color critBand;
  final Color gapBand;
  final Color gridColor;
  final Color labelColor;
  final Color crosshairColor;
  final double leftPad;
  final double rightPad;
  final double topPad;
  final double bottomPad;

  @override
  void paint(Canvas canvas, Size size) {
    final plotRect = Rect.fromLTRB(
      leftPad,
      topPad,
      size.width - rightPad,
      size.height - bottomPad,
    );
    if (plotRect.width <= 10 || plotRect.height <= 10) return;

    final values = <double>[
      for (final p in rxSeries)
        if (p.isValid) p.value!,
      for (final p in oltRxSeries)
        if (p.isValid) p.value!,
      for (final p in txSeries)
        if (p.isValid) p.value!,
    ];

    final range = ChartMath.computeYRange(values, minSpan: 3.0, paddingFraction: 0.16);
    final yMin = range.min;
    final yMax = range.max;

    double yOf(double val) {
      final frac = ((val - yMin) / (yMax - yMin)).clamp(0.0, 1.0);
      return plotRect.bottom - frac * plotRect.height;
    }

    double xOfIndex(int i, int total) {
      if (total <= 1) return plotRect.center.dx;
      return plotRect.left + (i / (total - 1)) * plotRect.width;
    }

    // 1. Shaded GPON warning (-24..-27) & critical (<-27) threshold bands clipped to plotRect
    canvas.save();
    canvas.clipRect(plotRect);

    final yWarnTop = yOf(thresholds.warnLow);
    final yCritTop = yOf(thresholds.critLow);
    if (yCritTop > plotRect.top && yWarnTop < plotRect.bottom) {
      canvas.drawRect(
        Rect.fromLTRB(
          plotRect.left,
          yWarnTop.clamp(plotRect.top, plotRect.bottom),
          plotRect.right,
          yCritTop.clamp(plotRect.top, plotRect.bottom),
        ),
        Paint()..color = warnBand,
      );
    }
    if (yCritTop < plotRect.bottom) {
      canvas.drawRect(
        Rect.fromLTRB(
          plotRect.left,
          yCritTop.clamp(plotRect.top, plotRect.bottom),
          plotRect.right,
          plotRect.bottom,
        ),
        Paint()..color = critBand,
      );
    }

    // 2. Gap windows ("No data" shaded areas, zero fake interpolation)
    final rxSplit = ChartMath.splitGapAware(rxSeries, maxGap: maxGap);
    for (final gap in rxSplit.gaps) {
      final x1 = xOfIndex(gap.startIndex, rxSeries.length);
      final x2 = xOfIndex(gap.endIndex, rxSeries.length);
      final r = Rect.fromLTRB(x1, plotRect.top, x2, plotRect.bottom);
      canvas.drawRect(r, Paint()..color = gapBand);
      if (r.width >= 48) {
        _paintText(
          canvas,
          'No data',
          Offset(r.center.dx, r.center.dy),
          color: labelColor,
          size: 12,
          center: true,
        );
      }
    }
    canvas.restore();

    // 3. Horizontal gridlines & Y-axis labels
    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 0.8;
    const steps = 3;
    for (var s = 0; s <= steps; s++) {
      final v = yMin + ((yMax - yMin) * s / steps);
      final y = yOf(v);
      canvas.drawLine(Offset(plotRect.left, y), Offset(plotRect.right, y), gridPaint);
      _paintText(
        canvas,
        v.toStringAsFixed(1),
        Offset(leftPad - 6, y - 7),
        color: labelColor,
        size: 12,
        alignRight: true,
      );
    }

    // 4. Series lines (strictly monotone linear segments — zero cubic overshoot!)
    _paintSeries(canvas, plotRect, rxSeries, rxSplit, rxColor, yOf, xOfIndex, fillArea: true);
    if (oltRxSeries.any((p) => p.isValid)) {
      final oltSplit = ChartMath.splitGapAware(oltRxSeries, maxGap: maxGap);
      _paintSeries(canvas, plotRect, oltRxSeries, oltSplit, oltRxColor, yOf, xOfIndex);
    }
    if (txSeries.any((p) => p.isValid)) {
      final txSplit = ChartMath.splitGapAware(txSeries, maxGap: maxGap);
      _paintSeries(canvas, plotRect, txSeries, txSplit, txColor, yOf, xOfIndex, dashed: true);
    }

    // 5. X-axis first / middle / last timestamps
    if (rxSeries.isNotEmpty) {
      _paintText(
        canvas,
        ChartMath.shortClock(rxSeries.first.timestamp),
        Offset(plotRect.left, plotRect.bottom + 5),
        color: labelColor,
        size: 12,
      );
      if (rxSeries.length > 2) {
        final mid = rxSeries.length ~/ 2;
        _paintText(
          canvas,
          ChartMath.shortClock(rxSeries[mid].timestamp),
          Offset(plotRect.center.dx, plotRect.bottom + 5),
          color: labelColor,
          size: 12,
          centerXOnly: true,
        );
      }
      if (rxSeries.length > 1) {
        _paintText(
          canvas,
          ChartMath.shortClock(rxSeries.last.timestamp),
          Offset(plotRect.right, plotRect.bottom + 5),
          color: labelColor,
          size: 12,
          alignRight: true,
        );
      }
    }

    // 6. Active crosshair scrubber
    if (scrubIndex != null && scrubIndex! < rxSeries.length) {
      final x = xOfIndex(scrubIndex!, rxSeries.length);
      canvas.drawLine(
        Offset(x, plotRect.top),
        Offset(x, plotRect.bottom),
        Paint()
          ..color = crosshairColor.withValues(alpha: 0.7)
          ..strokeWidth = 1.2,
      );
      final pt = rxSeries[scrubIndex!];
      if (pt.isValid) {
        final y = yOf(pt.value!);
        canvas.drawCircle(Offset(x, y), 5, Paint()..color = rxColor);
        canvas.drawCircle(
          Offset(x, y),
          2.5,
          Paint()..color = Colors.white,
        );
      }
    }
  }

  void _paintSeries(
    Canvas canvas,
    Rect plotRect,
    List<ChartPoint> points,
    GapSplitResult split,
    Color color,
    double Function(double) yOf,
    double Function(int, int) xOfIndex, {
    bool fillArea = false,
    bool dashed = false,
  }) {
    final linePaint = Paint()
      ..color = color
      ..strokeWidth = 2.2
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;

    for (final seg in split.segments) {
      if (seg.isEmpty) continue;
      if (seg.length == 1) {
        final idx = seg.first;
        canvas.drawCircle(
          Offset(xOfIndex(idx, points.length), yOf(points[idx].value!)),
          3.6,
          Paint()..color = color,
        );
        continue;
      }

      final path = Path();
      for (var k = 0; k < seg.length; k++) {
        final idx = seg[k];
        final pt = Offset(xOfIndex(idx, points.length), yOf(points[idx].value!));
        if (k == 0) {
          path.moveTo(pt.dx, pt.dy);
        } else {
          path.lineTo(pt.dx, pt.dy);
        }
      }

      if (fillArea) {
        final firstX = xOfIndex(seg.first, points.length);
        final lastX = xOfIndex(seg.last, points.length);
        final area = Path.from(path)
          ..lineTo(lastX, plotRect.bottom)
          ..lineTo(firstX, plotRect.bottom)
          ..close();
        final grad = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: <Color>[
            color.withValues(alpha: 0.24),
            color.withValues(alpha: 0.01),
          ],
        );
        canvas.drawPath(area, Paint()..shader = grad.createShader(plotRect));
      }

      if (dashed) {
        final metrics = path.computeMetrics();
        for (final m in metrics) {
          var dist = 0.0;
          while (dist < m.length) {
            final segLen = math.min(5.0, m.length - dist);
            canvas.drawPath(m.extractPath(dist, dist + segLen), linePaint);
            dist += 9.0;
          }
        }
      } else {
        canvas.drawPath(path, linePaint);
      }
    }
  }

  void _paintText(
    Canvas canvas,
    String text,
    Offset anchor, {
    required Color color,
    required double size,
    bool alignRight = false,
    bool center = false,
    bool centerXOnly = false,
  }) {
    final tp = TextPainter(
      text: TextSpan(
        text: text,
        style: TextStyle(
          fontFamily: AppText.monoFamily,
          fontSize: size,
          color: color,
        ),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    var dx = anchor.dx;
    var dy = anchor.dy;
    if (alignRight) dx -= tp.width;
    if (center) {
      dx -= tp.width / 2;
      dy -= tp.height / 2;
    } else if (centerXOnly) {
      dx -= tp.width / 2;
    }
    tp.paint(canvas, Offset(dx, dy));
  }

  @override
  bool shouldRepaint(covariant _OpticalTrendPainter old) =>
      old.scrubIndex != scrubIndex ||
      old.rxSeries != rxSeries ||
      old.txSeries != txSeries ||
      old.oltRxSeries != oltRxSeries ||
      old.rxColor != rxColor ||
      old.warnBand != warnBand;
}
