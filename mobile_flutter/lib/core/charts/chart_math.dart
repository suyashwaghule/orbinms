import 'dart:math' as math;

/// GPON / XGS-PON optical sensitivity thresholds per transceiver class.
class OpticalClassThresholds {
  const OpticalClassThresholds({
    required this.className,
    required this.critLow,
    required this.warnLow,
    required this.warnHigh,
    required this.critHigh,
    this.scaleMin = -32.0,
    this.scaleMax = -4.0,
  });

  final String className;
  final double critLow;
  final double warnLow;
  final double warnHigh;
  final double critHigh;
  final double scaleMin;
  final double scaleMax;

  /// Standard ITU-T G.984 Class B+ (default OrbiNMS GPON class).
  static const OpticalClassThresholds gponBPlus = OpticalClassThresholds(
    className: 'B+',
    critLow: -27.0,
    warnLow: -24.0,
    warnHigh: -8.0,
    critHigh: -5.0,
  );

  /// Class C+ extends low sensitivity margin by ~3 dB.
  static const OpticalClassThresholds gponCPlus = OpticalClassThresholds(
    className: 'C+',
    critLow: -30.0,
    warnLow: -27.0,
    warnHigh: -8.0,
    critHigh: -5.0,
    scaleMin: -34.0,
  );

  /// XGS-PON N1 class typical Rx window.
  static const OpticalClassThresholds xgsPonN1 = OpticalClassThresholds(
    className: 'XGS-N1',
    critLow: -28.0,
    warnLow: -25.0,
    warnHigh: -9.0,
    critHigh: -6.0,
  );

  static OpticalClassThresholds fromClassName(String? name) {
    final v = (name ?? '').trim().toUpperCase();
    if (v.contains('C+') || v.contains('CPLUS')) return gponCPlus;
    if (v.contains('XGS')) return xgsPonN1;
    return gponBPlus;
  }

  double get span => scaleMax - scaleMin;

  /// Exact linear fraction [0.0..1.0] across [scaleMin..scaleMax].
  double fractionOf(double dbm) => ((dbm - scaleMin) / span).clamp(0.0, 1.0);

  /// Exact pixel X inside a chart bar of width [width].
  double xOf(double dbm, double width) => fractionOf(dbm) * width;
}

/// Single time-series sample. Null [value] explicitly marks missing/outage poll.
class ChartPoint {
  const ChartPoint({
    required this.timestamp,
    this.value,
    this.minValue,
    this.maxValue,
  });

  final DateTime timestamp;
  final double? value;
  final double? minValue;
  final double? maxValue;

  bool get isValid => value != null && value!.isFinite;
}

/// Index range inside a point list marking a missing-data / outage gap window.
class ChartGapWindow {
  const ChartGapWindow({
    required this.startIndex,
    required this.endIndex,
    required this.startTime,
    required this.endTime,
  });

  final int startIndex;
  final int endIndex;
  final DateTime startTime;
  final DateTime endTime;
}

/// Result of splitting a time series without interpolating across outages.
class GapSplitResult {
  const GapSplitResult({
    required this.segments,
    required this.gaps,
  });

  /// Each segment is a contiguous list of indices with finite non-null values.
  final List<List<int>> segments;

  /// Explicit outage / missing-data windows to shade as "No data".
  final List<ChartGapWindow> gaps;
}

class ChartMath {
  const ChartMath._();

  /// Splits [points] into contiguous valid index segments and gap windows.
  /// Breaks cleanly on:
  /// 1. Any null / NaN / infinite sample
  /// 2. Any time jump strictly greater than [maxGap] (when provided)
  static GapSplitResult splitGapAware(
    List<ChartPoint> points, {
    Duration? maxGap,
  }) {
    final segments = <List<int>>[];
    final gaps = <ChartGapWindow>[];
    if (points.isEmpty) {
      return GapSplitResult(segments: segments, gaps: gaps);
    }

    var current = <int>[];
    int? gapStart;

    for (var i = 0; i < points.length; i++) {
      final p = points[i];
      if (!p.isValid) {
        if (current.isNotEmpty) {
          segments.add(current);
          current = <int>[];
        }
        gapStart ??= (i > 0 ? i - 1 : i);
        continue;
      }

      if (gapStart != null) {
        gaps.add(
          ChartGapWindow(
            startIndex: gapStart,
            endIndex: i,
            startTime: points[gapStart].timestamp,
            endTime: p.timestamp,
          ),
        );
        gapStart = null;
      } else if (maxGap != null && current.isNotEmpty) {
        final prevIdx = current.last;
        final dt = p.timestamp.difference(points[prevIdx].timestamp);
        if (dt > maxGap) {
          segments.add(current);
          current = <int>[];
          gaps.add(
            ChartGapWindow(
              startIndex: prevIdx,
              endIndex: i,
              startTime: points[prevIdx].timestamp,
              endTime: p.timestamp,
            ),
          );
        }
      }

      current.add(i);
    }

    if (current.isNotEmpty) {
      segments.add(current);
    }
    if (gapStart != null) {
      gaps.add(
        ChartGapWindow(
          startIndex: gapStart,
          endIndex: points.length - 1,
          startTime: points[gapStart].timestamp,
          endTime: points.last.timestamp,
        ),
      );
    }

    return GapSplitResult(segments: segments, gaps: gaps);
  }

  /// Generates clean, evenly spaced integer Y-axis ticks for alert count charts.
  /// Never produces fractional ticks like 0.5 or 1.5 alerts.
  static List<int> niceIntegerTicks(int maxValue, {int targetIntervals = 4}) {
    final safeMax = maxValue <= 0 ? 4 : maxValue;
    if (safeMax <= targetIntervals) {
      return List<int>.generate(safeMax + 1, (i) => i);
    }
    final rawStep = safeMax / targetIntervals;
    final mag = math.pow(10, (math.log(rawStep) / math.ln10).floor()).toDouble();
    final norm = rawStep / mag;
    final double niceMult;
    if (norm <= 1) {
      niceMult = 1;
    } else if (norm <= 2) {
      niceMult = 2;
    } else if (norm <= 2.5 && mag >= 10) {
      niceMult = 2.5;
    } else if (norm <= 5) {
      niceMult = 5;
    } else {
      niceMult = 10;
    }
    final step = math.max(1, (niceMult * mag).round());
    final top = ((safeMax + step - 1) ~/ step) * step;
    final ticks = <int>[];
    for (var v = 0; v <= top; v += step) {
      ticks.add(v);
    }
    return ticks;
  }

  /// Computes a tight, truthful Y-axis range (prevents flattening 2-8 dB optical drift).
  static ({double min, double max}) computeYRange(
    Iterable<double> values, {
    bool forceZeroTo100 = false,
    bool startAtZero = false,
    double minSpan = 2.0,
    double paddingFraction = 0.14,
  }) {
    if (forceZeroTo100) return (min: 0.0, max: 100.0);

    final finite = values.where((v) => v.isFinite).toList();
    if (finite.isEmpty) {
      return startAtZero ? (min: 0.0, max: minSpan) : (min: -28.0, max: -16.0);
    }

    var lo = finite.reduce(math.min);
    var hi = finite.reduce(math.max);
    if (startAtZero && lo > 0) lo = 0.0;

    final rawSpan = hi - lo;
    if (rawSpan < minSpan) {
      final center = startAtZero ? lo + minSpan / 2 : (lo + hi) / 2;
      lo = startAtZero ? 0.0 : center - minSpan / 2;
      hi = startAtZero ? math.max(minSpan, hi + minSpan * paddingFraction) : center + minSpan / 2;
      return (min: lo, max: hi);
    }

    final pad = rawSpan * paddingFraction;
    return (
      min: startAtZero ? math.max(0.0, lo) : lo - pad,
      max: hi + pad,
    );
  }

  /// Exact linear X mapping across `[0..totalCount-1]` or timestamp range.
  static double timeFraction(DateTime t, DateTime start, DateTime end) {
    final totalMs = end.difference(start).inMilliseconds;
    if (totalMs <= 0) return 0.5;
    return (t.difference(start).inMilliseconds / totalMs).clamp(0.0, 1.0);
  }

  static String shortClock(DateTime dt) {
    final hh = dt.hour.toString().padLeft(2, '0');
    final mm = dt.minute.toString().padLeft(2, '0');
    return '$hh:$mm';
  }
}
