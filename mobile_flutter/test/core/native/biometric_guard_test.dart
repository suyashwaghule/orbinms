import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/native/biometric_guard.dart';
import 'package:orbinms_mobile/core/storage/secure_store.dart';

class _MemKv implements SecureKeyValue {
  final Map<String, String> data = <String, String>{};

  @override
  Future<void> delete(String key) async => data.remove(key);

  @override
  Future<void> deleteAll() async => data.clear();

  @override
  Future<String?> read(String key) async => data[key];

  @override
  Future<void> write(String key, String value) async => data[key] = value;
}

class _FakeAuth implements BiometricAuthenticator {
  bool supported = true;
  bool canCheck = true;
  bool nextResult = true;
  int promptCount = 0;

  @override
  Future<bool> authenticate({
    required String localizedReason,
    bool biometricOnly = false,
  }) async {
    promptCount++;
    return nextResult;
  }

  @override
  Future<bool> canCheckBiometrics() async => canCheck;

  @override
  Future<bool> isDeviceSupported() async => supported;
}

void main() {
  test('shouldLockAfterResume enforces grace window and fails closed on clock issues', () {
    expect(
      BiometricGuardController.shouldLockAfterResume(
        isEnabled: false,
        lastBackgroundEpochMs: null,
        nowEpochMs: 1000,
        graceSeconds: 0,
      ),
      isFalse,
    );
    // Missing timestamp -> fail-closed
    expect(
      BiometricGuardController.shouldLockAfterResume(
        isEnabled: true,
        lastBackgroundEpochMs: null,
        nowEpochMs: 1000,
        graceSeconds: 300,
      ),
      isTrue,
    );
    // Backward clock jump -> fail-closed
    expect(
      BiometricGuardController.shouldLockAfterResume(
        isEnabled: true,
        lastBackgroundEpochMs: 5000,
        nowEpochMs: 4000,
        graceSeconds: 300,
      ),
      isTrue,
    );
    // Within 60s grace
    expect(
      BiometricGuardController.shouldLockAfterResume(
        isEnabled: true,
        lastBackgroundEpochMs: 10000,
        nowEpochMs: 69999,
        graceSeconds: 60,
      ),
      isFalse,
    );
    // At exact 60s boundary -> lock
    expect(
      BiometricGuardController.shouldLockAfterResume(
        isEnabled: true,
        lastBackgroundEpochMs: 10000,
        nowEpochMs: 70000,
        graceSeconds: 60,
      ),
      isTrue,
    );
  });

  test('BiometricGuardController locks cold start, stays locked on failure, and re-prompts RW', () async {
    final kv = _MemKv();
    final store = SecureStore(kv);
    await store.saveBiometricEnabled(true);
    await store.saveBiometricGraceSeconds(60);

    final auth = _FakeAuth()..nextResult = false;
    var nowMs = 100000;

    final container = ProviderContainer(
      overrides: [
        secureStoreProvider.overrideWithValue(store),
        biometricAuthenticatorProvider.overrideWithValue(auth),
        clockEpochMsProvider.overrideWithValue(() => nowMs),
      ],
    );
    addTearDown(container.dispose);

    // Wait for async cold start hydration.
    container.read(biometricGuardProvider);
    await Future<void>.delayed(Duration.zero);
    await Future<void>.delayed(Duration.zero);

    final cold = container.read(biometricGuardProvider);
    expect(cold.hydrated, isTrue);
    expect(cold.isEnabled, isTrue);
    expect(cold.isLocked, isTrue);

    // Failed unlock must remain fail-closed.
    final unlockedFail = await container.read(biometricGuardProvider.notifier).unlock();
    expect(unlockedFail, isFalse);
    expect(container.read(biometricGuardProvider).isLocked, isTrue);

    // Successful unlock clears lock.
    auth.nextResult = true;
    final unlockedOk = await container.read(biometricGuardProvider.notifier).unlock();
    expect(unlockedOk, isTrue);
    expect(container.read(biometricGuardProvider).isLocked, isFalse);

    // Pause + short resume within 60s stays unlocked.
    await container.read(biometricGuardProvider.notifier).onAppPaused();
    nowMs += 30000;
    await container.read(biometricGuardProvider.notifier).onAppResumed();
    expect(container.read(biometricGuardProvider).isLocked, isFalse);

    // Resume past 60s re-locks.
    nowMs += 35000;
    await container.read(biometricGuardProvider.notifier).onAppResumed();
    expect(container.read(biometricGuardProvider).isLocked, isTrue);

    // Sensitive write ALWAYS forces prompt even after unlocking.
    await container.read(biometricGuardProvider.notifier).unlock();
    final promptsBefore = auth.promptCount;
    final rwOk = await container
        .read(biometricGuardProvider.notifier)
        .confirmSensitiveWrite('Reboot OLT port');
    expect(rwOk, isTrue);
    expect(auth.promptCount, promptsBefore + 1);
  });

  test('BiometricGuardController ignores immediate resume right after unlock or enable (no prompt loop)', () async {
    final kv = _MemKv();
    final store = SecureStore(kv);
    await store.saveBiometricGraceSeconds(0); // Immediate mode — previously caused infinite loop!

    final auth = _FakeAuth()..nextResult = true;
    var nowMs = 500000;

    final container = ProviderContainer(
      overrides: [
        secureStoreProvider.overrideWithValue(store),
        biometricAuthenticatorProvider.overrideWithValue(auth),
        clockEpochMsProvider.overrideWithValue(() => nowMs),
      ],
    );
    addTearDown(container.dispose);

    container.read(biometricGuardProvider);
    await Future<void>.delayed(Duration.zero);
    await Future<void>.delayed(Duration.zero);

    // Enable with grace=0 -> immediate Activity resume after OS prompt must NOT lock.
    await container.read(biometricGuardProvider.notifier).setEnabled(true);
    expect(container.read(biometricGuardProvider).isEnabled, isTrue);
    expect(container.read(biometricGuardProvider).isLocked, isFalse);

    nowMs += 400; // Dialog closes and Activity fires resumed
    await container.read(biometricGuardProvider.notifier).onAppResumed();
    expect(container.read(biometricGuardProvider).isLocked, isFalse);

    // Genuine backgrounding AFTER cooldown -> must lock (fail-closed).
    nowMs += 5000;
    await container.read(biometricGuardProvider.notifier).onAppPaused();
    nowMs += 1000;
    await container.read(biometricGuardProvider.notifier).onAppResumed();
    expect(container.read(biometricGuardProvider).isLocked, isTrue);

    // Unlock -> immediate resumed callback from BiometricPrompt dismissal must NOT re-lock!
    final unlocked = await container.read(biometricGuardProvider.notifier).unlock();
    expect(unlocked, isTrue);
    expect(container.read(biometricGuardProvider).isLocked, isFalse);

    nowMs += 250;
    await container.read(biometricGuardProvider.notifier).onAppResumed();
    expect(container.read(biometricGuardProvider).isLocked, isFalse);
  });
}
