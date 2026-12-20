import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Persisted haptic feedback preference (enabled by default).
class HapticsPreferenceNotifier extends Notifier<bool> {
  static const String _kPrefKey = 'orbi_haptics_enabled_v4';

  @override
  bool build() {
    _hydrate();
    return true;
  }

  Future<void> _hydrate() async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getBool(_kPrefKey);
    if (saved != null && ref.mounted) {
      state = saved;
    }
  }

  Future<void> setEnabled(bool enabled) async {
    state = enabled;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kPrefKey, enabled);
  }
}

final hapticsEnabledProvider = NotifierProvider<HapticsPreferenceNotifier, bool>(
  HapticsPreferenceNotifier.new,
);

/// Semantic haptic feedback wrapper gated by the user's Settings preference.
class AppHaptics {
  const AppHaptics(this._isEnabled);

  final bool Function() _isEnabled;

  Future<void> selection() async {
    if (!_isEnabled()) return;
    await HapticFeedback.selectionClick();
  }

  Future<void> impact() async {
    if (!_isEnabled()) return;
    await HapticFeedback.lightImpact();
  }

  Future<void> success() async {
    if (!_isEnabled()) return;
    await HapticFeedback.mediumImpact();
  }

  Future<void> warning() async {
    if (!_isEnabled()) return;
    await HapticFeedback.heavyImpact();
  }

  Future<void> error() async {
    if (!_isEnabled()) return;
    await HapticFeedback.vibrate();
  }
}

final appHapticsProvider = Provider<AppHaptics>((ref) {
  return AppHaptics(() => ref.read(hapticsEnabledProvider));
});
