import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

/// Reference-counted WakeLock controller used by Live Splice Mode.
/// Ensures nested screens do not accidentally allow the screen to sleep early.
class WakelockService {
  int _activeHolds = 0;

  bool get isHeld => _activeHolds > 0;

  Future<void> acquire() async {
    _activeHolds++;
    if (_activeHolds == 1) {
      await _setEnabled(true);
    }
  }

  Future<void> release() async {
    if (_activeHolds == 0) return;
    _activeHolds--;
    if (_activeHolds == 0) {
      await _setEnabled(false);
    }
  }

  Future<void> forceRelease() async {
    _activeHolds = 0;
    await _setEnabled(false);
  }

  Future<void> _setEnabled(bool enabled) async {
    if (kIsWeb) return;
    try {
      await WakelockPlus.toggle(enable: enabled);
    } catch (_) {
      // Safe no-op in headless widget tests or unsupported platforms.
    }
  }
}

final wakelockServiceProvider = Provider<WakelockService>((ref) {
  final svc = WakelockService();
  ref.onDispose(() {
    svc.forceRelease();
  });
  return svc;
});
