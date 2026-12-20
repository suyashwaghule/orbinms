import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import '../utils/formatters.dart';
import 'chart_math.dart';

class PonOpticalRange {
  const PonOpticalRange({
    required this.ponName,
    required this.minRxDbm,
    required this.avgRxDbm,
    required this.maxRxDbm,
    this.txDbm,
    this.onuCount,
  });

  final String ponName;
  final double? minRxDbm;
  final double? avgRxDbm;
  final double? maxRxDbm;
  final double? txDbm;
  final int? onuCount;

  bool get hasRx =>
      minRxDbm != null && avgRxDbm != null && maxRxDbm != null && avgRxDbm!.isFinite;
}

/// Horizontal lollipop plot showing `[Lowest Rx -- Highest Rx]` whisker line
/// and `Avg Rx` dot directly over shaded GPON sensitivity zones, with `Tx` aligned right.
class PonRangeLollipopChart extends StatelessWidget {
  const PonRangeLollipopChart({
    super.key,
    required this.ports,
    this.opticalClass = 'B+',
    this.onPortTap,
  });

  final List<PonOpticalRange> ports;
  final String opticalClass;
  final ValueChanged<PonOpticalRange>? onPortTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final thresholds = OpticalClassThresholds.fromClassName(opticalClass);

    if (ports.isEmpty) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpace.x4),
        child: Text(
          'No PON optical data available',
          style: text.bodyMedium?.copyWith(color: c.textMuted),
          textAlign: TextAlign.center,
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        // Column header
        Padding(
          padding: const EdgeInsets.only(bottom: AppSpace.x2),
          child: Row(
            children: [
              SizedBox(
                width: 72,
                child: Text('PON', style: text.labelMedium),
              ),
              Expanded(
                child: Text(
                  'Rx range (min - avg - max dBm)',
                  style: text.labelMedium,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              SizedBox(
                width: 64,
                child: Text('Tx', textAlign: TextAlign.right, style: text.labelMedium),
              ),
            ],
          ),
        ),
        for (final port in ports)
          InkWell(
            borderRadius: AppRadius.smAll,
            onTap: onPortTap == null ? null : () => onPortTap!(port),
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: AppSpace.tapMin),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: AppSpace.x1),
                child: Row(
                  children: [
                    SizedBox(
                      width: 72,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Text(
                            port.ponName,
                            style: AppText.mono(
                              context,
                              size: 12,
                              weight: FontWeight.w700,
                              color: c.textPrimary,
                            ),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          if (port.onuCount != null)
                            Text(
                              '${port.onuCount} ONU',
                              style: text.bodySmall?.copyWith(color: c.textMuted),
                            ),
                        ],
                      ),
                    ),
                    Expanded(
                      child: SizedBox(
                        height: 28,
                        child: CustomPaint(
                          painter: _PonLollipopRowPainter(
                            port: port,
                            thresholds: thresholds,
                            critBand: c.err.withValues(alpha: 0.16),
                            warnBand: c.warn.withValues(alpha: 0.16),
                            okBand: c.ok.withValues(alpha: 0.14),
                            whiskerColor: c.textSecondary,
                            dotColor: _dotColorFor(c, port.avgRxDbm, thresholds),
                            outlineColor: c.bgSurface,
                          ),
                        ),
                      ),
                    ),
                    SizedBox(
                      width: 64,
                      child: Text(
                        port.txDbm != null ? port.txDbm!.toStringAsFixed(1) : Formatters.missing,
                        textAlign: TextAlign.right,
                        style: AppText.mono(
                          context,
                          size: 12,
                          color: port.txDbm != null ? c.textSecondary : c.textMuted,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        // Bottom scale ticks
        Padding(
          padding: const EdgeInsets.only(left: 72, right: 64, top: AppSpace.x1),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                thresholds.scaleMin.round().toString(),
                style: AppText.mono(context, size: 12, color: c.textMuted),
              ),
              Text(
                thresholds.critLow.round().toString(),
                style: AppText.mono(context, size: 12, color: c.errText),
              ),
              Text(
                thresholds.warnLow.round().toString(),
                style: AppText.mono(context, size: 12, color: c.warnText),
              ),
              Text(
                thresholds.warnHigh.round().toString(),
                style: AppText.mono(context, size: 12, color: c.okText),
              ),
              Text(
                thresholds.scaleMax.round().toString(),
                style: AppText.mono(context, size: 12, color: c.textMuted),
              ),
            ],
          ),
        ),
      ],
    );
  }

  static Color _dotColorFor(
    OrbiColors c,
    double? dbm,
    OpticalClassThresholds thresholds,
  ) {
    final zone = OpticalMath.classify(
      dbm,
      critLow: thresholds.critLow,
      warnLow: thresholds.warnLow,
      warnHigh: thresholds.warnHigh,
      critHigh: thresholds.critHigh,
    );
    return switch (zone) {
      OpticalZone.optimal => c.ok,
      OpticalZone.marginalLow || OpticalZone.marginalHigh => c.warn,
      OpticalZone.criticalLow || OpticalZone.criticalHigh => c.err,
      OpticalZone.noDdm => c.textMuted,
    };
  }
}

class _PonLollipopRowPainter extends CustomPainter {
  _PonLollipopRowPainter({
    required this.port,
    required this.thresholds,
    required this.critBand,
    required this.warnBand,
    required this.okBand,
    required this.whiskerColor,
    required this.dotColor,
    required this.outlineColor,
  });

  final PonOpticalRange port;
  final OpticalClassThresholds thresholds;
  final Color critBand;
  final Color warnBand;
  final Color okBand;
  final Color whiskerColor;
  final Color dotColor;
  final Color outlineColor;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final cy = size.height / 2;
    final track = RRect.fromRectAndRadius(
      Rect.fromLTWH(0, cy - 8, w, 16),
      const Radius.circular(6),
    );

    canvas.save();
    canvas.clipRRect(track);
    final xCL = thresholds.xOf(thresholds.critLow, w);
    final xWL = thresholds.xOf(thresholds.warnLow, w);
    final xWH = thresholds.xOf(thresholds.warnHigh, w);
    final xCH = thresholds.xOf(thresholds.critHigh, w);
    canvas.drawRect(Rect.fromLTWH(0, cy - 8, xCL, 16), Paint()..color = critBand);
    canvas.drawRect(Rect.fromLTWH(xCL, cy - 8, xWL - xCL, 16), Paint()..color = warnBand);
    canvas.drawRect(Rect.fromLTWH(xWL, cy - 8, xWH - xWL, 16), Paint()..color = okBand);
    canvas.drawRect(Rect.fromLTWH(xWH, cy - 8, xCH - xWH, 16), Paint()..color = warnBand);
    canvas.drawRect(Rect.fromLTWH(xCH, cy - 8, w - xCH, 16), Paint()..color = critBand);
    canvas.restore();

    if (!port.hasRx) return;

    final xMin = thresholds.xOf(port.minRxDbm!, w);
    final xMax = thresholds.xOf(port.maxRxDbm!, w);
    final xAvg = thresholds.xOf(port.avgRxDbm!, w);

    // Whisker line + end caps
    final wPaint = Paint()
      ..color = whiskerColor
      ..strokeWidth = 2.0
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(Offset(xMin, cy), Offset(xMax, cy), wPaint);
    canvas.drawLine(Offset(xMin, cy - 4), Offset(xMin, cy + 4), wPaint);
    canvas.drawLine(Offset(xMax, cy - 4), Offset(xMax, cy + 4), wPaint);

    // Avg Rx dot
    canvas.drawCircle(Offset(xAvg, cy), 6, Paint()..color = outlineColor);
    canvas.drawCircle(Offset(xAvg, cy), 4.2, Paint()..color = dotColor);
  }

  @override
  bool shouldRepaint(covariant _PonLollipopRowPainter old) =>
      old.port != port || old.dotColor != dotColor || old.whiskerColor != whiskerColor;
}
