import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import '../utils/formatters.dart';
import 'chart_math.dart';

/// Mathematically linear GPON / XGS-PON optical signal bar (-32 to -4 dBm default).
/// Solid distinct zone colors (zero muddy transitions), exact tick fractions,
/// optional PON Avg reference triangle, and explicit ONU Rx vs OLT Rx label.
class GponSignalBar extends StatelessWidget {
  const GponSignalBar({
    super.key,
    required this.rxDbm,
    this.ponAvgDbm,
    this.label = 'ONU Rx',
    this.opticalClass = 'B+',
    this.showTicks = true,
    this.height = 14,
  });

  final double? rxDbm;
  final double? ponAvgDbm;
  final String label;
  final String opticalClass;
  final bool showTicks;
  final double height;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final thresholds = OpticalClassThresholds.fromClassName(opticalClass);
    final zone = OpticalMath.classify(
      rxDbm,
      critLow: thresholds.critLow,
      warnLow: thresholds.warnLow,
      warnHigh: thresholds.warnHigh,
      critHigh: thresholds.critHigh,
    );

    final statusLabel = switch (zone) {
      OpticalZone.optimal => 'Optimal',
      OpticalZone.marginalLow => 'Marginal Low',
      OpticalZone.marginalHigh => 'Marginal High',
      OpticalZone.criticalLow => 'Critical Low',
      OpticalZone.criticalHigh => 'Overload',
      OpticalZone.noDdm => 'No DDM',
    };

    final valueColor = switch (zone) {
      OpticalZone.optimal => c.okText,
      OpticalZone.marginalLow || OpticalZone.marginalHigh => c.warnText,
      OpticalZone.criticalLow || OpticalZone.criticalHigh => c.errText,
      OpticalZone.noDdm => c.textMuted,
    };

    final semantic = '$label ${Formatters.dbm(rxDbm)}, $statusLabel'
        '${ponAvgDbm != null ? ', PON average ${Formatters.dbm(ponAvgDbm)}' : ''}';

    final tickValues = <double>[
      thresholds.critLow,
      thresholds.warnLow,
      -20.0,
      thresholds.warnHigh,
      thresholds.critHigh,
    ];

    return Semantics(
      label: semantic,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: AppSpace.x2,
            runSpacing: 2,
            children: [
              Text(
                '$label (${thresholds.className})',
                style: text.labelMedium?.copyWith(color: c.textSecondary),
              ),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (ponAvgDbm != null && ponAvgDbm!.isFinite) ...[
                    Text(
                      'PON avg ${Formatters.dbm(ponAvgDbm, decimals: 1)}',
                      style: text.bodySmall?.copyWith(color: c.textMuted),
                    ),
                    const SizedBox(width: AppSpace.x2),
                  ],
                  Text(
                    Formatters.dbm(rxDbm),
                    style: AppText.mono(context, size: 13, weight: FontWeight.w700, color: valueColor),
                  ),
                ],
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x2),
          SizedBox(
            height: height + 14,
            child: CustomPaint(
              painter: _GponSignalBarPainter(
                rxDbm: rxDbm,
                ponAvgDbm: ponAvgDbm,
                thresholds: thresholds,
                barHeight: height,
                critColor: c.err,
                warnColor: c.warn,
                okColor: c.ok,
                markerColor: c.textPrimary,
                markerOutline: c.bgCanvas,
                avgColor: c.infoText,
                trackBg: c.bgSubtle,
              ),
            ),
          ),
          if (showTicks)
            LayoutBuilder(
              builder: (context, constraints) {
                final w = constraints.maxWidth;
                return SizedBox(
                  height: 18,
                  child: Stack(
                    clipBehavior: Clip.none,
                    children: [
                      for (final tick in tickValues)
                        Positioned(
                          left: (thresholds.xOf(tick, w) - 19).clamp(0.0, math.max(0.0, w - 38)),
                          width: 38,
                          child: Text(
                            tick.round().toString(),
                            maxLines: 1,
                            softWrap: false,
                            textAlign: TextAlign.center,
                            style: AppText.mono(
                              context,
                              size: 12,
                              color: c.textMuted,
                            ),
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

class _GponSignalBarPainter extends CustomPainter {
  _GponSignalBarPainter({
    required this.rxDbm,
    required this.ponAvgDbm,
    required this.thresholds,
    required this.barHeight,
    required this.critColor,
    required this.warnColor,
    required this.okColor,
    required this.markerColor,
    required this.markerOutline,
    required this.avgColor,
    required this.trackBg,
  });

  final double? rxDbm;
  final double? ponAvgDbm;
  final OpticalClassThresholds thresholds;
  final double barHeight;
  final Color critColor;
  final Color warnColor;
  final Color okColor;
  final Color markerColor;
  final Color markerOutline;
  final Color avgColor;
  final Color trackBg;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    const top = 8.0;
    final rect = RRect.fromRectAndRadius(
      Rect.fromLTWH(0, top, w, barHeight),
      Radius.circular(barHeight / 2),
    );

    canvas.save();
    canvas.clipRRect(rect);

    final hasReading = rxDbm != null && rxDbm!.isFinite;
    if (!hasReading) {
      canvas.drawRect(Rect.fromLTWH(0, top, w, barHeight), Paint()..color = trackBg);
      canvas.restore();
      return;
    }

    // Solid distinct zones on exact linear scale (zero muddy blended browns).
    final xCritLow = thresholds.xOf(thresholds.critLow, w);
    final xWarnLow = thresholds.xOf(thresholds.warnLow, w);
    final xWarnHigh = thresholds.xOf(thresholds.warnHigh, w);
    final xCritHigh = thresholds.xOf(thresholds.critHigh, w);

    final zones = <(double, double, Color)>[
      (0, xCritLow, critColor),
      (xCritLow, xWarnLow, warnColor),
      (xWarnLow, xWarnHigh, okColor),
      (xWarnHigh, xCritHigh, warnColor),
      (xCritHigh, w, critColor),
    ];

    for (final (start, end, color) in zones) {
      if (end <= start) continue;
      canvas.drawRect(
        Rect.fromLTWH(start, top, end - start, barHeight),
        Paint()..color = color,
      );
    }

    // Subtle crisp 1px zone dividers
    final divPaint = Paint()
      ..color = markerOutline.withValues(alpha: 0.7)
      ..strokeWidth = 1;
    for (final x in <double>[xCritLow, xWarnLow, xWarnHigh, xCritHigh]) {
      canvas.drawLine(Offset(x, top), Offset(x, top + barHeight), divPaint);
    }
    canvas.restore();

    // Optional PON Avg reference triangle pointing down above bar.
    if (ponAvgDbm != null && ponAvgDbm!.isFinite) {
      final ax = thresholds.xOf(ponAvgDbm!, w);
      final tri = Path()
        ..moveTo(ax, top - 1)
        ..lineTo(ax - 5, 0)
        ..lineTo(ax + 5, 0)
        ..close();
      canvas.drawPath(tri, Paint()..color = avgColor);
    }

    // Active reading vertical needle + high-contrast halo dot.
    final rxX = thresholds.xOf(rxDbm!, w);
    final cy = top + barHeight / 2;
    canvas.drawCircle(
      Offset(rxX, cy),
      barHeight * 0.56,
      Paint()..color = markerOutline,
    );
    canvas.drawCircle(
      Offset(rxX, cy),
      barHeight * 0.36,
      Paint()..color = markerColor,
    );
  }

  @override
  bool shouldRepaint(covariant _GponSignalBarPainter old) =>
      old.rxDbm != rxDbm ||
      old.ponAvgDbm != ponAvgDbm ||
      old.thresholds.className != thresholds.className ||
      old.okColor != okColor ||
      old.markerColor != markerColor;
}
