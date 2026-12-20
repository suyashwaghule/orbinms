import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:local_auth/local_auth.dart';
import 'package:material_ui/material_ui.dart';

import '../storage/secure_store.dart';
import '../theme/app_tokens.dart';
import '../widgets/app_button.dart';

/// Abstraction over platform biometrics for deterministic unit testing.
abstract class BiometricAuthenticator {
  Future<bool> isDeviceSupported();
  Future<bool> canCheckBiometrics();
  Future<bool> authenticate({
    required String localizedReason,
    bool biometricOnly = false,
  });
}

class PlatformBiometricAuthenticator implements BiometricAuthenticator {
  PlatformBiometricAuthenticator([LocalAuthentication? auth])
      : _auth = auth ?? LocalAuthentication();

  final LocalAuthentication _auth;

  @override
  Future<bool> isDeviceSupported() async {
    try {
      return await _auth.isDeviceSupported();
    } catch (_) {
      return false;
    }
  }

  @override
  Future<bool> canCheckBiometrics() async {
    try {
      return await _auth.canCheckBiometrics;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<bool> authenticate({
    required String localizedReason,
    bool biometricOnly = false,
  }) async {
    try {
      return await _auth.authenticate(
        localizedReason: localizedReason,
        biometricOnly: biometricOnly,
        sensitiveTransaction: true,
        persistAcrossBackgrounding: true,
      );
    } on PlatformException {
      return false;
    } catch (_) {
      return false;
    }
  }
}

/// Grace-window options exposed in Settings.
enum BiometricGrace {
  immediate(0, 'Immediate'),
  oneMinute(60, '1 minute'),
  fiveMinutes(300, '5 minutes');

  const BiometricGrace(this.seconds, this.label);
  final int seconds;
  final String label;

  static BiometricGrace fromSeconds(int seconds) {
    if (seconds >= 300) return BiometricGrace.fiveMinutes;
    if (seconds >= 60) return BiometricGrace.oneMinute;
    return BiometricGrace.immediate;
  }
}

class BiometricGuardState {
  const BiometricGuardState({
    this.isEnabled = false,
    this.isLocked = false,
    this.isAuthenticating = false,
    this.graceSeconds = 0,
    this.errorMessage,
    this.hydrated = false,
  });

  final bool isEnabled;
  final bool isLocked;
  final bool isAuthenticating;
  final int graceSeconds;
  final String? errorMessage;
  final bool hydrated;

  BiometricGuardState copyWith({
    bool? isEnabled,
    bool? isLocked,
    bool? isAuthenticating,
    int? graceSeconds,
    String? errorMessage,
    bool clearError = false,
    bool? hydrated,
  }) {
    return BiometricGuardState(
      isEnabled: isEnabled ?? this.isEnabled,
      isLocked: isLocked ?? this.isLocked,
      isAuthenticating: isAuthenticating ?? this.isAuthenticating,
      graceSeconds: graceSeconds ?? this.graceSeconds,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      hydrated: hydrated ?? this.hydrated,
    );
  }
}

/// Fail-closed biometric lock controller protecting:
/// - Cold start (locks immediately if enabled)
/// - Warm resume (locks if elapsed background duration >= grace OR clock rolled backward)
/// - Sensitive SNMP RW writes via [confirmSensitiveWrite] (always re-prompts)
class BiometricGuardController extends Notifier<BiometricGuardState> {
  BiometricAuthenticator get _auth => ref.read(biometricAuthenticatorProvider);
  SecureStore get _store => ref.read(secureStoreProvider);
  int Function() get _nowEpochMs => ref.read(clockEpochMsProvider);

  /// Suppresses Activity pause/resume events triggered by the OS BiometricPrompt
  /// dialog itself (Android often dispatches `resumed` *after* `authenticate()` resolves).
  static const int _postAuthCooldownMs = 3000;
  int _ignoreLifecycleUntilEpochMs = 0;

  bool get _inPostAuthCooldown => _nowEpochMs() < _ignoreLifecycleUntilEpochMs;

  @override
  BiometricGuardState build() {
    unawaited(_hydrateColdStart());
    return const BiometricGuardState();
  }

  Future<void> _hydrateColdStart() async {
    final enabled = await _store.readBiometricEnabled();
    final grace = await _store.readBiometricGraceSeconds();
    if (!ref.mounted) return;
    state = BiometricGuardState(
      isEnabled: enabled,
      // Fail-closed: whenever enabled, cold start ALWAYS enters locked state.
      isLocked: enabled,
      graceSeconds: grace,
      hydrated: true,
    );
  }

  Future<bool> isAvailable() async {
    final supported = await _auth.isDeviceSupported();
    if (supported) return true;
    return _auth.canCheckBiometrics();
  }

  Future<void> setEnabled(bool enabled) async {
    if (enabled) {
      state = state.copyWith(isAuthenticating: true, clearError: true);
      final ok = await _auth.authenticate(
        localizedReason: 'Confirm your identity to enable OrbiNMS App Lock.',
      );
      _ignoreLifecycleUntilEpochMs = _nowEpochMs() + _postAuthCooldownMs;
      if (!ok) {
        if (!ref.mounted) return;
        state = state.copyWith(
          isAuthenticating: false,
          errorMessage: 'Verification canceled. App Lock was not enabled.',
        );
        return;
      }
      await _store.saveLastBackgroundEpochMs(_nowEpochMs());
    }
    await _store.saveBiometricEnabled(enabled);
    if (!ref.mounted) return;
    state = state.copyWith(
      isEnabled: enabled,
      isLocked: false,
      isAuthenticating: false,
      clearError: true,
    );
  }

  Future<void> setGrace(BiometricGrace grace) async {
    await _store.saveBiometricGraceSeconds(grace.seconds);
    if (!ref.mounted) return;
    state = state.copyWith(graceSeconds: grace.seconds);
  }

  Future<void> onAppPaused() async {
    if (!state.isEnabled || state.isAuthenticating || _inPostAuthCooldown) return;
    await _store.saveLastBackgroundEpochMs(_nowEpochMs());
  }

  Future<void> onAppResumed() async {
    if (!state.isEnabled || state.isAuthenticating || _inPostAuthCooldown) return;
    final lastBg = await _store.readLastBackgroundEpochMs();
    final now = _nowEpochMs();
    if (!ref.mounted) return;

    if (shouldLockAfterResume(
      isEnabled: state.isEnabled,
      lastBackgroundEpochMs: lastBg,
      nowEpochMs: now,
      graceSeconds: state.graceSeconds,
    )) {
      state = state.copyWith(isLocked: true, clearError: true);
    }
  }

  /// Pure policy check for resume lock (unit-tested directly).
  /// Fail-closed on missing timestamp or backward clock jump.
  static bool shouldLockAfterResume({
    required bool isEnabled,
    required int? lastBackgroundEpochMs,
    required int nowEpochMs,
    required int graceSeconds,
  }) {
    if (!isEnabled) return false;
    if (lastBackgroundEpochMs == null) return true;
    final elapsedMs = nowEpochMs - lastBackgroundEpochMs;
    if (elapsedMs < 0) return true;
    return elapsedMs >= graceSeconds * 1000;
  }

  /// Unlocks the app via biometrics with device-PIN fallback.
  /// Remains fail-closed on failure or cancellation.
  Future<bool> unlock() async {
    if (!state.isLocked) return true;
    if (state.isAuthenticating) return false;

    state = state.copyWith(isAuthenticating: true, clearError: true);
    final ok = await _auth.authenticate(
      localizedReason: 'Unlock OrbiNMS to access network operations.',
    );
    _ignoreLifecycleUntilEpochMs = _nowEpochMs() + _postAuthCooldownMs;
    if (!ref.mounted) return ok;

    if (ok) {
      await _store.saveLastBackgroundEpochMs(_nowEpochMs());
      state = state.copyWith(
        isLocked: false,
        isAuthenticating: false,
        clearError: true,
      );
      return true;
    }

    state = state.copyWith(
      isLocked: true,
      isAuthenticating: false,
      errorMessage: 'Authentication required to continue.',
    );
    return false;
  }

  /// Forces a fresh biometric / device-PIN prompt before any SNMP RW mutation
  /// (`AGENTS.md` Rule 6). Never skips prompt even if app was just unlocked.
  Future<bool> confirmSensitiveWrite(String actionDescription) async {
    final available = await isAvailable();
    if (!available) {
      // Fail-closed only if biometric lock is explicitly enabled; otherwise
      // caller still requires an explicit typed/sheet confirmation + audit reason.
      return !state.isEnabled;
    }
    final wasAuth = state.isAuthenticating;
    state = state.copyWith(isAuthenticating: true);
    try {
      return await _auth.authenticate(
        localizedReason: 'Authorize device change: $actionDescription',
      );
    } finally {
      _ignoreLifecycleUntilEpochMs = _nowEpochMs() + _postAuthCooldownMs;
      if (ref.mounted) {
        state = state.copyWith(isAuthenticating: wasAuth);
      }
    }
  }
}

final biometricAuthenticatorProvider = Provider<BiometricAuthenticator>(
  (ref) => PlatformBiometricAuthenticator(),
);

final clockEpochMsProvider = Provider<int Function()>(
  (ref) => () => DateTime.now().millisecondsSinceEpoch,
);

final biometricGuardProvider =
    NotifierProvider<BiometricGuardController, BiometricGuardState>(
  BiometricGuardController.new,
);

/// Full-screen fail-closed lock overlay wrapped around the app shell.
class BiometricLockHost extends ConsumerStatefulWidget {
  const BiometricLockHost({super.key, required this.child});

  final Widget child;

  @override
  ConsumerState<BiometricLockHost> createState() => _BiometricLockHostState();
}

class _BiometricLockHostState extends ConsumerState<BiometricLockHost>
    with WidgetsBindingObserver {
  bool _autoPromptedForCurrentLock = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final guardState = ref.read(biometricGuardProvider);
    final guard = ref.read(biometricGuardProvider.notifier);
    if (guardState.isAuthenticating) return;

    if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden) {
      unawaited(guard.onAppPaused());
    } else if (state == AppLifecycleState.resumed) {
      unawaited(guard.onAppResumed());
    }
  }

  @override
  Widget build(BuildContext context) {
    final lockState = ref.watch(biometricGuardProvider);

    // Only auto-prompt once per lock session; failed/cancelled attempts leave the
    // manual Unlock button visible instead of looping the system dialog endlessly.
    if (lockState.isLocked &&
        !_autoPromptedForCurrentLock &&
        lockState.errorMessage == null &&
        !lockState.isAuthenticating) {
      _autoPromptedForCurrentLock = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) {
          unawaited(ref.read(biometricGuardProvider.notifier).unlock());
        }
      });
    } else if (!lockState.isLocked) {
      _autoPromptedForCurrentLock = false;
    }

    return Stack(
      children: [
        IgnorePointer(
          ignoring: lockState.isLocked,
          child: widget.child,
        ),
        if (lockState.isLocked)
          Positioned.fill(
            child: _BiometricLockScreen(
              errorMessage: lockState.errorMessage,
              isAuthenticating: lockState.isAuthenticating,
              onUnlock: () => ref.read(biometricGuardProvider.notifier).unlock(),
            ),
          ),
      ],
    );
  }
}

class _BiometricLockScreen extends StatelessWidget {
  const _BiometricLockScreen({
    required this.errorMessage,
    required this.isAuthenticating,
    required this.onUnlock,
  });

  final String? errorMessage;
  final bool isAuthenticating;
  final VoidCallback onUnlock;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    return Material(
      color: c.bgCanvas,
      child: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x6),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Container(
                width: 68,
                height: 68,
                decoration: BoxDecoration(
                  color: c.accentSoft,
                  borderRadius: const BorderRadius.all(Radius.circular(AppRadius.xl)),
                  border: Border.all(color: c.accentFill.withValues(alpha: 0.4)),
                ),
                child: Icon(Icons.lock_outline_rounded, size: 32, color: c.accentText),
              ),
              const SizedBox(height: AppSpace.x5),
              Text('OrbiNMS Locked', style: text.headlineSmall),
              const SizedBox(height: AppSpace.x2),
              Text(
                errorMessage ?? 'Verify your identity to access live network operations.',
                style: text.bodyMedium?.copyWith(color: c.textSecondary),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: AppSpace.x6),
              AppButton(
                label: 'Unlock',
                icon: Icons.fingerprint_rounded,
                loading: isAuthenticating,
                expand: true,
                onPressed: onUnlock,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
