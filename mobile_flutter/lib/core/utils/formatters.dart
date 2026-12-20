/// Strict, unit-tested domain formatters for telecom telemetry.
/// Never turns missing/null data into fake "0 ms" or "0%" readouts.
class Formatters {
  const Formatters._();

  static const String missing = '--';

  static String dbm(num? value, {int decimals = 2}) {
    if (value == null || !value.isFinite) return missing;
    return '${value.toStringAsFixed(decimals)} dBm';
  }

  static String deltaDb(num? value, {int decimals = 1}) {
    if (value == null || !value.isFinite) return missing;
    final prefix = value > 0 ? '+' : '';
    return '$prefix${value.toStringAsFixed(decimals)} dB';
  }

  static String temp(num? celsius, {bool fahrenheit = false, int decimals = 1}) {
    if (celsius == null || !celsius.isFinite) return missing;
    final v = fahrenheit ? (celsius * 9 / 5) + 32 : celsius;
    final unit = fahrenheit ? '°F' : '°C';
    return '${v.toStringAsFixed(decimals)}$unit';
  }

  static String latencyMs(num? ms, {required bool isOnline}) {
    if (!isOnline || ms == null || !ms.isFinite) return missing;
    if (ms < 10) return '${ms.toStringAsFixed(1)} ms';
    return '${ms.round()} ms';
  }

  static String percent(num? value, {int decimals = 0}) {
    if (value == null || !value.isFinite) return missing;
    return '${value.clamp(0, 100).toStringAsFixed(decimals)}%';
  }

  static String mbps(num? value, {int decimals = 1}) {
    if (value == null || !value.isFinite) return missing;
    if (value >= 1000) return '${(value / 1000).toStringAsFixed(2)} Gbps';
    if (value > 0 && value < 1) return '${(value * 1000).round()} Kbps';
    return '${value.toStringAsFixed(decimals)} Mbps';
  }

  static String bytesPerSecToRate(num? bytesPerSec) {
    if (bytesPerSec == null || !bytesPerSec.isFinite) return missing;
    final mbpsVal = (bytesPerSec * 8) / 1e6;
    return mbps(mbpsVal);
  }

  static String pps(num? value) {
    if (value == null || !value.isFinite) return missing;
    if (value >= 1e6) return '${(value / 1e6).toStringAsFixed(2)}M pps';
    if (value >= 1e3) return '${(value / 1e3).toStringAsFixed(1)}k pps';
    return '${value.round()} pps';
  }

  static String dataSizeGb(num? gb, {int decimals = 2}) {
    if (gb == null || !gb.isFinite) return missing;
    if (gb >= 1024) return '${(gb / 1024).toStringAsFixed(decimals)} TB';
    if (gb > 0 && gb < 1) return '${(gb * 1024).round()} MB';
    return '${gb.toStringAsFixed(decimals)} GB';
  }

  static String linkSpeedMbps(num? speedMbps) {
    if (speedMbps == null || !speedMbps.isFinite || speedMbps <= 0) return missing;
    if (speedMbps >= 1000) {
      final g = speedMbps / 1000;
      return g == g.roundToDouble() ? '${g.round()}G' : '${g.toStringAsFixed(1)}G';
    }
    return '${speedMbps.round()}M';
  }

  static String uptime(num? seconds, {bool treatZeroAsUnknown = false}) {
    if (seconds == null || !seconds.isFinite || seconds < 0) return missing;
    final s = seconds.floor();
    if (s == 0 && treatZeroAsUnknown) return missing;
    if (s < 60) return '${s}s';
    final years = s ~/ (365 * 86400);
    final days = (s % (365 * 86400)) ~/ 86400;
    final hours = (s % 86400) ~/ 3600;
    final mins = (s % 3600) ~/ 60;
    if (years > 0) return '${years}y ${days}d';
    if (days > 0) return '${days}d ${hours}h';
    if (hours > 0) return '${hours}h ${mins}m';
    return '${mins}m';
  }

  static String relativeTime(DateTime? dt, {DateTime? now}) {
    if (dt == null) return missing;
    final ref = now ?? DateTime.now();
    final diff = ref.difference(dt);
    // Handle minor clock skew gracefully instead of showing "-2s ago" or fake "1s ago".
    if (diff.inSeconds <= 5) return 'just now';
    if (diff.inSeconds < 60) return '${diff.inSeconds}s ago';
    if (diff.inMinutes < 60) return '${diff.inMinutes}m ago';
    if (diff.inHours < 24) return '${diff.inHours}h ago';
    if (diff.inDays < 30) return '${diff.inDays}d ago';
    if (diff.inDays < 365) return '${diff.inDays ~/ 30}mo ago';
    return '${diff.inDays ~/ 365}y ago';
  }

  static String pluralize(int count, String singular, {String? plural}) {
    final word = count == 1 ? singular : (plural ?? '${singular}s');
    return '$count $word';
  }

  static String normalizeMac(String raw) {
    return raw.toLowerCase().replaceAll(RegExp(r'[:\-\.\s]'), '');
  }

  static String formatPairingCode(String raw) {
    final clean = raw.toUpperCase().replaceAll(RegExp(r'[^A-Z0-9]'), '');
    final capped = clean.length > 12 ? clean.substring(0, 12) : clean;
    final parts = <String>[];
    for (var i = 0; i < capped.length; i += 4) {
      final end = (i + 4 < capped.length) ? i + 4 : capped.length;
      parts.add(capped.substring(i, end));
    }
    return parts.join('-');
  }
}

/// Canonical GPON optical classification math shared across widgets and charts.
enum OpticalZone { criticalLow, marginalLow, optimal, marginalHigh, criticalHigh, noDdm }

class OpticalMath {
  const OpticalMath._();

  static const double scaleMinDbm = -32.0;
  static const double scaleMaxDbm = -4.0;

  static OpticalZone classify(
    num? dbm, {
    double critLow = -27.0,
    double warnLow = -24.0,
    double warnHigh = -8.0,
    double critHigh = -5.0,
  }) {
    if (dbm == null || !dbm.isFinite || dbm <= -45 || dbm >= 0) {
      return OpticalZone.noDdm;
    }
    if (dbm < critLow) return OpticalZone.criticalLow;
    if (dbm < warnLow) return OpticalZone.marginalLow;
    if (dbm <= warnHigh) return OpticalZone.optimal;
    if (dbm <= critHigh) return OpticalZone.marginalHigh;
    return OpticalZone.criticalHigh;
  }

  /// Exact linear fraction [0.0..1.0] across [scaleMinDbm..scaleMaxDbm].
  static double linearPosition(num dbm) {
    const span = scaleMaxDbm - scaleMinDbm;
    return ((dbm - scaleMinDbm) / span).clamp(0.0, 1.0);
  }
}
