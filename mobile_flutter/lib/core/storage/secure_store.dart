import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Abstraction over platform keystore/keychain for clean unit testing.
abstract class SecureKeyValue {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
  Future<void> deleteAll();
}

class PlatformSecureKeyValue implements SecureKeyValue {
  PlatformSecureKeyValue([FlutterSecureStorage? storage])
      : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  @override
  Future<String?> read(String key) => _storage.read(key: key);

  @override
  Future<void> write(String key, String value) =>
      _storage.write(key: key, value: value);

  @override
  Future<void> delete(String key) => _storage.delete(key: key);

  @override
  Future<void> deleteAll() => _storage.deleteAll();
}

/// Hardware-backed secure store (Android Keystore / iOS Keychain).
/// Never stores refresh tokens or biometric lock flags in plaintext SharedPreferences.
class SecureStore {
  SecureStore(this._kv);

  final SecureKeyValue _kv;

  static const String _kRefreshToken = 'orbi_refresh_token_v4';
  static const String _kServerUrl = 'orbi_server_url_v4';
  static const String _kBiometricEnabled = 'orbi_biometric_enabled_v4';
  static const String _kBiometricGraceSec = 'orbi_biometric_grace_sec_v4';
  static const String _kLastBackgroundTs = 'orbi_last_bg_ts_v4';
  static const String _kFlagSecure = 'orbi_flag_secure_v4';

  Future<String?> readRefreshToken() => _kv.read(_kRefreshToken);
  Future<void> saveRefreshToken(String token) => _kv.write(_kRefreshToken, token);
  Future<void> clearRefreshToken() => _kv.delete(_kRefreshToken);

  Future<String?> readServerUrl() => _kv.read(_kServerUrl);
  Future<void> saveServerUrl(String url) => _kv.write(_kServerUrl, url);

  Future<bool> readBiometricEnabled() async =>
      (await _kv.read(_kBiometricEnabled)) == '1';
  Future<void> saveBiometricEnabled(bool enabled) =>
      _kv.write(_kBiometricEnabled, enabled ? '1' : '0');

  Future<int> readBiometricGraceSeconds() async {
    final raw = await _kv.read(_kBiometricGraceSec);
    return int.tryParse(raw ?? '') ?? 0;
  }

  Future<void> saveBiometricGraceSeconds(int seconds) =>
      _kv.write(_kBiometricGraceSec, seconds.toString());

  Future<int?> readLastBackgroundEpochMs() async {
    final raw = await _kv.read(_kLastBackgroundTs);
    return int.tryParse(raw ?? '');
  }

  Future<void> saveLastBackgroundEpochMs(int epochMs) =>
      _kv.write(_kLastBackgroundTs, epochMs.toString());

  Future<bool> readFlagSecure() async =>
      (await _kv.read(_kFlagSecure)) == '1';
  Future<void> saveFlagSecure(bool enabled) =>
      _kv.write(_kFlagSecure, enabled ? '1' : '0');

  /// Clears session secrets on logout while keeping server URL intact for easy re-pairing.
  Future<void> clearSession() async {
    await _kv.delete(_kRefreshToken);
    await _kv.delete(_kBiometricEnabled);
    await _kv.delete(_kBiometricGraceSec);
    await _kv.delete(_kLastBackgroundTs);
  }
}

final secureStoreProvider = Provider<SecureStore>((ref) {
  return SecureStore(PlatformSecureKeyValue());
});
