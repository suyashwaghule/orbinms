import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:package_info_plus/package_info_plus.dart';

/// Central application configuration — single source of truth for defaults and version.
class AppConfig {
  const AppConfig({
    this.defaultServerUrl = 'https://orbi.shyamsundarwaghule.online',
    this.appName = 'OrbiNMS',
    this.appVersion = '4.0.0',
    this.buildNumber = '1',
    this.connectTimeout = const Duration(seconds: 10),
    this.receiveTimeout = const Duration(seconds: 15),
    this.slowRequestThreshold = const Duration(seconds: 3),
    this.maxCacheEntries = 120,
    this.maxCacheBytes = 4 * 1024 * 1024,
  });

  final String defaultServerUrl;
  final String appName;
  final String appVersion;
  final String buildNumber;
  final Duration connectTimeout;
  final Duration receiveTimeout;
  final Duration slowRequestThreshold;
  final int maxCacheEntries;
  final int maxCacheBytes;

  String get fullVersion => '$appVersion+$buildNumber';

  /// Cache TTL policy by data volatility.
  static const Duration ttlAlerts = Duration(seconds: 30);
  static const Duration ttlFleet = Duration(seconds: 60);
  static const Duration ttlAnalytics = Duration(minutes: 2);
  static const Duration ttlDeviceDetail = Duration(minutes: 5);
  static const Duration ttlDeviceSpecs = Duration(hours: 1);

  /// Normalize user-entered server URL strictly enforcing HTTPS unless explicitly allowed.
  static String normalizeServerUrl(String raw, {bool allowHttp = false}) {
    var v = raw.trim().replaceAll(RegExp(r'/+$'), '');
    if (v.isEmpty) return '';
    if (!RegExp(r'^https?://', caseSensitive: false).hasMatch(v)) {
      v = 'https://$v';
    }
    final uri = Uri.tryParse(v);
    if (uri == null || uri.host.isEmpty) {
      throw const FormatException('Enter a valid server domain or URL.');
    }
    if (!allowHttp && uri.scheme.toLowerCase() != 'https') {
      throw const FormatException('HTTPS is required for secure connections.');
    }
    return uri.toString().replaceAll(RegExp(r'/+$'), '');
  }
}

final packageInfoProvider = FutureProvider<PackageInfo>((ref) {
  return PackageInfo.fromPlatform();
});

final appConfigProvider = Provider<AppConfig>((ref) {
  final pkgAsync = ref.watch(packageInfoProvider);
  return pkgAsync.maybeWhen(
    data: (pkg) => AppConfig(
      appVersion: pkg.version.isNotEmpty ? pkg.version : '4.0.0',
      buildNumber: pkg.buildNumber.isNotEmpty ? pkg.buildNumber : '1',
    ),
    orElse: () => const AppConfig(),
  );
});
