import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';

class PairedDeviceItem {
  const PairedDeviceItem({
    required this.id,
    required this.deviceName,
    required this.platform,
    this.appVersion = '',
    this.ipAddress = '',
    this.lastActiveAt = '',
    this.isActive = true,
  });

  final int id;
  final String deviceName;
  final String platform;
  final String appVersion;
  final String ipAddress;
  final String lastActiveAt;
  final bool isActive;

  static PairedDeviceItem fromJson(Map<String, Object?> m) {
    final rawId = m['id'];
    return PairedDeviceItem(
      id: rawId is int ? rawId : (int.tryParse(rawId?.toString() ?? '') ?? 0),
      deviceName: (m['device_name'] ?? m['model'] ?? 'Mobile Device').toString(),
      platform: (m['platform'] ?? 'android').toString(),
      appVersion: (m['app_version'] ?? '').toString(),
      ipAddress: (m['last_ip'] ?? m['ip_address'] ?? '').toString(),
      lastActiveAt: (m['last_active_at'] ?? m['created_at'] ?? '').toString(),
      isActive: m['is_active'] != false,
    );
  }
}

class MobileAppInfo {
  const MobileAppInfo({
    required this.latestVersion,
    this.minSupportedVersion,
    this.downloadUrl,
    this.releaseNotes,
    this.sha256,
    this.apkSizeMb,
    this.apkConfigured = false,
  });

  final String latestVersion;
  final String? minSupportedVersion;
  final String? downloadUrl;
  final String? releaseNotes;
  final String? sha256;
  final double? apkSizeMb;
  final bool apkConfigured;

  bool get hasHttpsDownload {
    final url = downloadUrl?.trim() ?? '';
    final uri = Uri.tryParse(url);
    return uri != null && uri.scheme.toLowerCase() == 'https' && uri.host.isNotEmpty;
  }

  static MobileAppInfo fromJson(Map<String, Object?> m) {
    final rawSize = m['apk_size_mb'];
    return MobileAppInfo(
      latestVersion: (m['latest_version'] ?? m['version'] ?? '0.0.0').toString(),
      minSupportedVersion: m['min_version']?.toString() ?? m['min_supported_version']?.toString(),
      downloadUrl: m['download_url']?.toString(),
      releaseNotes: m['release_notes']?.toString(),
      sha256: m['sha256']?.toString() ?? m['apk_sha256']?.toString(),
      apkSizeMb: rawSize is num ? rawSize.toDouble() : double.tryParse(rawSize?.toString() ?? ''),
      apkConfigured: m['apk_configured'] == true,
    );
  }
}

class SettingsRepository {
  const SettingsRepository(this._api);
  final ApiClient _api;

  Future<List<PairedDeviceItem>> fetchPairedDevices() async {
    final data = await _api.getJson('/api/mobile/devices/paired');
    final raw = data['devices'];
    if (raw is! List<Object?>) return const <PairedDeviceItem>[];
    return <PairedDeviceItem>[
      for (final item in raw)
        if (item is Map<Object?, Object?>)
          PairedDeviceItem.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
    ];
  }

  Future<void> revokePairedDevice(int deviceId) async {
    await _api.postJson('/api/mobile/devices/paired/$deviceId/revoke');
  }

  Future<({int revoked, int failed})> revokeManyDevices(List<int> ids) async {
    var revoked = 0;
    var failed = 0;
    for (final id in ids) {
      try {
        await revokePairedDevice(id);
        revoked++;
      } catch (_) {
        failed++;
      }
    }
    return (revoked: revoked, failed: failed);
  }

  Future<MobileAppInfo> fetchAppInfo() async {
    final data = await _api.getJson('/api/mobile/app-info');
    return MobileAppInfo.fromJson(data);
  }

  Future<int> probeApiLatencyMs() async {
    final sw = Stopwatch()..start();
    await _api.getJson('/api/mobile/bootstrap');
    sw.stop();
    return sw.elapsedMilliseconds;
  }

  Future<bool?> checkNotificationPermission() async {
    if (kIsWeb) return null;
    try {
      final plugin = FlutterLocalNotificationsPlugin();
      final android = plugin
          .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      if (android == null) return null;
      return await android.areNotificationsEnabled();
    } catch (_) {
      return null;
    }
  }
}

final settingsRepositoryProvider = Provider<SettingsRepository>(
  (ref) => SettingsRepository(ref.watch(apiClientProvider)),
);
