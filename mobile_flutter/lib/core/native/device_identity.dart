import 'dart:io';

import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Produces a clean, human-readable device name for pairing & push registration.
/// Never falls back to truncated garbage strings (e.g. "K").
class DeviceIdentityService {
  const DeviceIdentityService();

  Future<String> getReadableDeviceName() async {
    if (kIsWeb) return 'OrbiNMS Web Client';
    try {
      final plugin = DeviceInfoPlugin();
      if (Platform.isAndroid) {
        final info = await plugin.androidInfo;
        final brand = info.brand.trim();
        final model = info.model.trim();
        final combined = _cleanAndroidName(brand, model);
        return combined.isNotEmpty ? combined : 'Android Field Device';
      }
      if (Platform.isIOS) {
        final info = await plugin.iosInfo;
        final name = info.utsname.machine.trim();
        return name.length >= 2 ? name : 'iPhone Field Device';
      }
      return 'OrbiNMS Field Device';
    } catch (_) {
      return Platform.isIOS ? 'iPhone Field Device' : 'Android Field Device';
    }
  }

  Future<String> getPlatformKey() async {
    if (kIsWeb) return 'web';
    return Platform.isIOS ? 'ios' : 'android';
  }

  static String _cleanAndroidName(String brand, String model) {
    if (model.length < 2 && brand.length < 2) return '';
    if (model.isEmpty) return _titleCase(brand);
    if (brand.isEmpty) return model;
    if (model.toLowerCase().startsWith(brand.toLowerCase())) {
      return model;
    }
    return '${_titleCase(brand)} $model';
  }

  static String _titleCase(String value) {
    if (value.isEmpty) return value;
    return value[0].toUpperCase() + value.substring(1);
  }
}

final deviceIdentityProvider = Provider<DeviceIdentityService>(
  (ref) => const DeviceIdentityService(),
);
