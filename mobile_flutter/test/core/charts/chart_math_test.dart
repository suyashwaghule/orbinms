import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/charts/chart_math.dart';

void main() {
  test('GPON Class B+ linear fractions match exact -32..-4 dBm spec', () {
    const t = OpticalClassThresholds.gponBPlus;
    expect(t.fractionOf(-32), closeTo(0.0, 0.001));
    expect(t.fractionOf(-27), closeTo(0.1786, 0.001)); // 5/28 = 17.9%
    expect(t.fractionOf(-24), closeTo(0.2857, 0.001)); // 8/28 = 28.6%
    expect(t.fractionOf(-20), closeTo(0.4286, 0.001)); // 12/28 = 42.9%
    expect(t.fractionOf(-8), closeTo(0.8571, 0.001));  // 24/28 = 85.7%
    expect(t.fractionOf(-5), closeTo(0.9643, 0.001));  // 27/28 = 96.4%
    expect(t.fractionOf(-4), closeTo(1.0, 0.001));

    // Pixel X calculation
    expect(t.xOf(-20, 280), closeTo(120.0, 0.01));
    // Clamping outside range
    expect(t.fractionOf(-40), 0.0);
    expect(t.fractionOf(2), 1.0);
  });

  test('OpticalClassThresholds selects B+, C+, and XGS-PON accurately', () {
    expect(OpticalClassThresholds.fromClassName('C+').critLow, -30.0);
    expect(OpticalClassThresholds.fromClassName('XGS-PON N1').critLow, -28.0);
    expect(OpticalClassThresholds.fromClassName(null).className, 'B+');
  });

  test('splitGapAware breaks lines cleanly on null values and large time gaps', () {
    final t0 = DateTime.utc(2026, 12, 20, 10, 0);
    final points = <ChartPoint>[
      ChartPoint(timestamp: t0, value: -20.1),
      ChartPoint(timestamp: t0.add(const Duration(minutes: 5)), value: -20.4),
      ChartPoint(timestamp: t0.add(const Duration(minutes: 10)), value: null), // outage poll
      ChartPoint(timestamp: t0.add(const Duration(minutes: 15)), value: null),
      ChartPoint(timestamp: t0.add(const Duration(minutes: 20)), value: -21.8),
      // Time jump of 40m (> maxGap 15m)
      ChartPoint(timestamp: t0.add(const Duration(minutes: 60)), value: -22.2),
      ChartPoint(timestamp: t0.add(const Duration(minutes: 65)), value: double.nan),
      ChartPoint(timestamp: t0.add(const Duration(minutes: 70)), value: -22.5),
    ];

    final res = ChartMath.splitGapAware(points, maxGap: const Duration(minutes: 15));
    expect(res.segments.length, 4);
    expect(res.segments[0], equals(<int>[0, 1]));
    expect(res.segments[1], equals(<int>[4]));
    expect(res.segments[2], equals(<int>[5]));
    expect(res.segments[3], equals(<int>[7]));
    expect(res.gaps.length, 3);
  });

  test('niceIntegerTicks always returns evenly spaced integers', () {
    expect(ChartMath.niceIntegerTicks(0), equals(<int>[0, 1, 2, 3, 4]));
    expect(ChartMath.niceIntegerTicks(3), equals(<int>[0, 1, 2, 3]));
    expect(ChartMath.niceIntegerTicks(7), equals(<int>[0, 2, 4, 6, 8]));
    expect(ChartMath.niceIntegerTicks(14), equals(<int>[0, 5, 10, 15]));
    expect(ChartMath.niceIntegerTicks(95), equals(<int>[0, 25, 50, 75, 100]));
  });

  test('computeYRange zooms tightly for optical drift and honors forceZeroTo100', () {
    final pct = ChartMath.computeYRange(<double>[12, 18], forceZeroTo100: true);
    expect(pct.min, 0.0);
    expect(pct.max, 100.0);

    final opt = ChartMath.computeYRange(<double>[-22.1, -21.5], minSpan: 3.0);
    expect(opt.max - opt.min, closeTo(3.0, 0.001));
  });
}
