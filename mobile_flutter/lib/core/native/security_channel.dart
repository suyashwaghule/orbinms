import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../storage/secure_store.dart';

/// Platform bridge to toggle Android WindowManager.LayoutParams.FLAG_SECURE
/// (prevents screenshots & app-switcher previews when enabled in Settings).
class SecurityChannel {
  static const MethodChannel _channel = MethodChannel('orbinms/security');

  Future<bool> setFlagSecure(bool enabled) async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      return false;
    }
    try {
      final result = await _channel.invokeMethod<bool>(
        'setFlagSecure',
        <String, Object>{'enabled': enabled},
      );
      return result ?? false;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }
}

class FlagSecureController extends Notifier<bool> {
  @override
  bool build() {
    _hydrate();
    return false;
  }

  Future<void> _hydrate() async {
    final store = ref.read(secureStoreProvider);
    final saved = await store.readFlagSecure();
    if (!ref.mounted) return;
    state = saved;
    await ref.read(securityChannelProvider).setFlagSecure(saved);
  }

  Future<void> setEnabled(bool enabled) async {
    final store = ref.read(secureStoreProvider);
    await store.saveFlagSecure(enabled);
    if (!ref.mounted) return;
    state = enabled;
    await ref.read(securityChannelProvider).setFlagSecure(enabled);
  }
}

final securityChannelProvider = Provider<SecurityChannel>((ref) => SecurityChannel());

final flagSecureProvider = NotifierProvider<FlagSecureController, bool>(
  FlagSecureController.new,
);
