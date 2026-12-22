import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/config/app_config.dart';
import '../../core/errors/app_failure.dart';
import '../../core/native/device_identity.dart';
import '../../core/native/push_service.dart';
import '../../core/network/api_client.dart';
import '../../core/storage/cache_store.dart';
import '../../core/storage/mutation_queue.dart';
import '../../core/storage/secure_store.dart';
import '../search/recent_entities_store.dart';
import 'auth_models.dart';

class AuthSessionResult {
  const AuthSessionResult({
    required this.accessToken,
    required this.user,
    required this.serverUrl,
    required this.mode,
    this.deviceName,
  });

  final String accessToken;
  final OrbiUser user;
  final String serverUrl;
  final AuthMode mode;
  final String? deviceName;
}

class AuthRepository {
  AuthRepository({
    required this.dio,
    required this.secureStore,
    required this.cacheStore,
    required this.mutationQueue,
    required this.recentStore,
    required this.deviceIdentity,
    required this.pushService,
    required this.defaultServerUrl,
    required this.appVersion,
  });

  static const String _kCachedUser = 'orbi_cached_user_v4';
  static const String _kAuthMode = 'orbi_auth_mode_v4';
  static const String _kDeviceName = 'orbi_paired_device_name_v4';

  final Dio dio;
  final SecureStore secureStore;
  final CacheStore cacheStore;
  final MutationQueue mutationQueue;
  final RecentEntitiesStore recentStore;
  final DeviceIdentityService deviceIdentity;
  final PushService pushService;
  final String defaultServerUrl;
  final String appVersion;

  Future<ServerCheckResult> checkServerReachability(
    String rawServerUrl, {
    bool allowHttp = false,
  }) async {
    final String normalized;
    try {
      normalized = AppConfig.normalizeServerUrl(rawServerUrl, allowHttp: allowHttp);
    } on FormatException catch (e) {
      return ServerCheckResult(
        ok: false,
        serverUrl: rawServerUrl.trim(),
        message: e.message,
      );
    }
    if (normalized.isEmpty) {
      return const ServerCheckResult(
        ok: false,
        serverUrl: '',
        message: 'Enter a server URL first.',
      );
    }

    final sw = Stopwatch()..start();
    try {
      final resp = await dio.get<Object?>(
        '$normalized/api/mobile/app-info',
        options: Options(
          receiveTimeout: const Duration(seconds: 8),
          sendTimeout: const Duration(seconds: 8),
          validateStatus: (_) => true,
        ),
      );
      sw.stop();
      final status = resp.statusCode ?? 0;
      if (status >= 200 && status < 300) {
        final body = _asMap(resp.data);
        final apiVer = body['api_version']?.toString();
        return ServerCheckResult(
          ok: true,
          serverUrl: normalized,
          latencyMs: sw.elapsedMilliseconds,
          apiVersion: apiVer,
          message: 'Server reachable (${sw.elapsedMilliseconds} ms, TLS OK).',
        );
      }
      if (status == 404) {
        return ServerCheckResult(
          ok: false,
          serverUrl: normalized,
          latencyMs: sw.elapsedMilliseconds,
          message: 'Reached host, but OrbiNMS mobile API was not found (HTTP 404).',
        );
      }
      return ServerCheckResult(
        ok: false,
        serverUrl: normalized,
        latencyMs: sw.elapsedMilliseconds,
        message: 'Server returned HTTP $status.',
      );
    } on DioException catch (e) {
      if (e.type == DioExceptionType.badCertificate || e.error is HandshakeException) {
        return ServerCheckResult(
          ok: false,
          serverUrl: normalized,
          message: 'TLS certificate validation failed. Check server HTTPS certificate.',
        );
      }
      if (e.type == DioExceptionType.connectionTimeout ||
          e.type == DioExceptionType.receiveTimeout) {
        return ServerCheckResult(
          ok: false,
          serverUrl: normalized,
          message: 'Connection timed out. Check VPN or network access.',
        );
      }
      return ServerCheckResult(
        ok: false,
        serverUrl: normalized,
        message: 'Could not reach server. Verify domain and internet connection.',
      );
    }
  }

  Future<AuthSessionResult> pairWithCode({
    required String serverUrl,
    required String code,
    required String deviceName,
    bool allowHttp = false,
  }) async {
    final normalized = AppConfig.normalizeServerUrl(serverUrl, allowHttp: allowHttp);
    final cleanCode = code.trim().toUpperCase();
    if (cleanCode.replaceAll('-', '').length < 8) {
      throw const ValidationFailure(message: 'Enter a valid ORBI-XXXX-XXXX activation code.');
    }
    final platform = await deviceIdentity.getPlatformKey();
    final resolvedName = deviceName.trim().length >= 2
        ? deviceName.trim()
        : await deviceIdentity.getReadableDeviceName();

    final resp = await _safePost(
      '$normalized/api/mobile/pairing/exchange',
      <String, Object?>{
        'code': cleanCode,
        'platform': platform,
        'device_name': resolvedName,
        'device_model': resolvedName,
        'app_version': appVersion,
      },
    );

    final access = resp['access_token']?.toString() ?? '';
    final refresh = resp['device_refresh_token']?.toString() ?? '';
    final user = OrbiUser.fromJson(_asMap(resp['user']));
    if (access.isEmpty || refresh.isEmpty || user == null) {
      throw const ServerFailure(message: 'Server returned an incomplete pairing response.');
    }

    final resolvedServer = _bestServerUrl(resp['server_url']?.toString(), normalized);
    await secureStore.saveServerUrl(resolvedServer);
    await secureStore.saveRefreshToken(refresh);
    await _persistUserMeta(user, AuthMode.pairedDevice, resolvedName);

    // Best-effort FCM registration after pairing (never blocks onboarding).
    unawaited(pushService.registerWithBackend());

    return AuthSessionResult(
      accessToken: access,
      user: user,
      serverUrl: resolvedServer,
      mode: AuthMode.pairedDevice,
      deviceName: resolvedName,
    );
  }

  Future<AuthSessionResult> emergencyLogin({
    required String serverUrl,
    required String email,
    required String password,
    String? totpCode,
    bool allowHttp = false,
  }) async {
    final normalized = AppConfig.normalizeServerUrl(serverUrl, allowHttp: allowHttp);
    final cleanEmail = email.trim().toLowerCase();
    if (cleanEmail.isEmpty || password.isEmpty) {
      throw const ValidationFailure(message: 'Email and password are required.');
    }

    final body = <String, Object?>{
      'email': cleanEmail,
      'password': password,
      if (totpCode != null && totpCode.trim().isNotEmpty)
        'totp_code': totpCode.trim(),
    };

    try {
      final resp = await dio.post<Object?>(
        '$normalized/api/auth/login',
        data: body,
        options: Options(
          headers: const <String, String>{'Content-Type': 'application/json'},
          validateStatus: (_) => true,
        ),
      );
      final status = resp.statusCode ?? 0;
      final data = _asMap(resp.data);

      if (data['requires_totp'] == true) {
        throw TotpRequiredException(
          data['message']?.toString() ?? 'Two-factor authentication code is required.',
        );
      }

      if (status < 200 || status >= 300 || data['success'] == false) {
        final msg = (data['message'] ?? data['error'])?.toString() ??
            'Sign-in failed (HTTP $status).';
        throw UnauthorizedFailure(message: msg, statusCode: status);
      }

      final access = data['access_token']?.toString() ?? '';
      final refresh = data['refresh_token']?.toString() ?? '';
      final user = OrbiUser.fromJson(_asMap(data['user']));
      if (access.isEmpty || user == null) {
        throw const ServerFailure(message: 'Server returned an incomplete login response.');
      }

      final deviceName = await deviceIdentity.getReadableDeviceName();
      await secureStore.saveServerUrl(normalized);
      if (refresh.isNotEmpty) {
        await secureStore.saveRefreshToken(refresh);
      }
      await _persistUserMeta(user, AuthMode.emergencyOperator, deviceName);

      return AuthSessionResult(
        accessToken: access,
        user: user,
        serverUrl: normalized,
        mode: AuthMode.emergencyOperator,
        deviceName: deviceName,
      );
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Reads locally cached session metadata without waiting on the network,
  /// so cold start opens directly into the app shell with zero splash screen.
  Future<AuthSessionResult?> readCachedSession() async {
    final savedUrl = (await secureStore.readServerUrl())?.trim();
    final serverUrl = (savedUrl != null && savedUrl.isNotEmpty) ? savedUrl : defaultServerUrl;
    final refreshToken = await secureStore.readRefreshToken();
    if (refreshToken == null || refreshToken.isEmpty) {
      return null;
    }
    final meta = await _readUserMeta();
    final user = meta.user;
    if (user == null) return null;
    return AuthSessionResult(
      accessToken: '',
      user: user,
      serverUrl: serverUrl,
      mode: meta.mode,
      deviceName: meta.deviceName,
    );
  }

  /// Restores an existing paired session at boot.
  /// Returns cached user with `isOfflineSession: true` if server is unreachable,
  /// so field engineers never get logged out in zero-signal basements.
  Future<({AuthSessionResult? session, bool isOffline, String? revokedMessage})>
      restoreSession() async {
    final savedUrl = (await secureStore.readServerUrl())?.trim();
    final serverUrl = (savedUrl != null && savedUrl.isNotEmpty) ? savedUrl : defaultServerUrl;
    final refreshToken = await secureStore.readRefreshToken();
    if (refreshToken == null || refreshToken.isEmpty) {
      return (session: null, isOffline: false, revokedMessage: null);
    }

    final meta = await _readUserMeta();
    if (meta.mode == AuthMode.emergencyOperator) {
      // Emergency operator JWTs use /api/auth/refresh; keep offline session if network down.
      try {
        final resp = await dio.post<Object?>(
          '$serverUrl/api/auth/refresh',
          options: Options(
            headers: <String, String>{'Authorization': 'Bearer $refreshToken'},
            validateStatus: (_) => true,
          ),
        );
        final status = resp.statusCode ?? 0;
        final data = _asMap(resp.data);
        if (status >= 200 && status < 300 && data['access_token'] is String) {
          final nextRefresh = data['refresh_token'];
          if (nextRefresh is String && nextRefresh.isNotEmpty) {
            await secureStore.saveRefreshToken(nextRefresh);
          }
          if (meta.user != null) {
            return (
              session: AuthSessionResult(
                accessToken: data['access_token']! as String,
                user: meta.user!,
                serverUrl: serverUrl,
                mode: AuthMode.emergencyOperator,
                deviceName: meta.deviceName,
              ),
              isOffline: false,
              revokedMessage: null,
            );
          }
        }
        if (status == 401 || status == 403) {
          await _wipeLocalSession();
          return (
            session: null,
            isOffline: false,
            revokedMessage: 'Operator session expired. Please activate or sign in again.',
          );
        }
      } on DioException {
        if (meta.user != null) {
          return (
            session: AuthSessionResult(
              accessToken: '',
              user: meta.user!,
              serverUrl: serverUrl,
              mode: AuthMode.emergencyOperator,
              deviceName: meta.deviceName,
            ),
            isOffline: true,
            revokedMessage: null,
          );
        }
      }
      return (session: null, isOffline: false, revokedMessage: null);
    }

    // Standard paired-device persistent refresh.
    try {
      final resp = await dio.post<Object?>(
        '$serverUrl/api/mobile/auth/refresh',
        data: <String, Object?>{
          'device_refresh_token': refreshToken,
          'app_version': appVersion,
        },
        options: Options(
          headers: const <String, String>{'Content-Type': 'application/json'},
          validateStatus: (_) => true,
        ),
      );
      final status = resp.statusCode ?? 0;
      final data = _asMap(resp.data);
      if (status >= 200 && status < 300 && data['success'] == true) {
        final access = data['access_token']?.toString() ?? '';
        final user = OrbiUser.fromJson(_asMap(data['user'])) ?? meta.user;
        if (access.isNotEmpty && user != null) {
          await _persistUserMeta(user, AuthMode.pairedDevice, meta.deviceName);
          return (
            session: AuthSessionResult(
              accessToken: access,
              user: user,
              serverUrl: serverUrl,
              mode: AuthMode.pairedDevice,
              deviceName: meta.deviceName,
            ),
            isOffline: false,
            revokedMessage: null,
          );
        }
      }
      if (status == 401 || data['reauth_required'] == true) {
        await _wipeLocalSession();
        return (
          session: null,
          isOffline: false,
          revokedMessage: data['error']?.toString() ??
              'This device was revoked. Scan QR or enter a new activation code.',
        );
      }
    } on DioException {
      // Offline cold start with valid stored device token -> stay signed in with cached state!
      if (meta.user != null) {
        return (
          session: AuthSessionResult(
            accessToken: '',
            user: meta.user!,
            serverUrl: serverUrl,
            mode: AuthMode.pairedDevice,
            deviceName: meta.deviceName,
          ),
          isOffline: true,
          revokedMessage: null,
        );
      }
    }

    if (meta.user != null) {
      return (
        session: AuthSessionResult(
          accessToken: '',
          user: meta.user!,
          serverUrl: serverUrl,
          mode: AuthMode.pairedDevice,
          deviceName: meta.deviceName,
        ),
        isOffline: true,
        revokedMessage: null,
      );
    }
    return (session: null, isOffline: false, revokedMessage: null);
  }

  /// Full clean logout: revokes push token, revokes paired session, wipes keystore & caches.
  Future<void> logout() async {
    final serverUrl = (await secureStore.readServerUrl())?.trim() ?? defaultServerUrl;
    final refreshToken = await secureStore.readRefreshToken();
    final meta = await _readUserMeta();
    final pushToken = pushService.currentToken;

    // 1. Unregister push token (bounded timeout so logout never hangs offline).
    unawaited(pushService.unregisterFromBackend(timeout: const Duration(seconds: 3)));

    // 2. Notify backend to revoke paired device token (best effort).
    try {
      if (meta.mode == AuthMode.pairedDevice && refreshToken != null && refreshToken.isNotEmpty) {
        await dio
            .post<Object?>(
              '$serverUrl/api/mobile/auth/logout',
              data: <String, Object?>{
                'device_refresh_token': refreshToken,
                if (pushToken != null && pushToken.isNotEmpty) 'push_token': pushToken,
              },
              options: Options(validateStatus: (_) => true),
            )
            .timeout(const Duration(seconds: 4));
      } else {
        await dio
            .post<Object?>(
              '$serverUrl/api/auth/logout',
              options: Options(validateStatus: (_) => true),
            )
            .timeout(const Duration(seconds: 4));
      }
    } catch (_) {
      // Proceed with local wipe even when offline.
    }

    // 3. Wipe ALL local session secrets, caches, mutation queue, and recent searches.
    await _wipeLocalSession();
  }

  Future<void> wipeLocalSession() => _wipeLocalSession();

  Future<void> _wipeLocalSession() async {
    await secureStore.clearSession();
    await cacheStore.clearAll();
    await mutationQueue.clear();
    await recentStore.clear();
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_kCachedUser);
    await prefs.remove(_kAuthMode);
    await prefs.remove(_kDeviceName);
  }

  Future<void> _persistUserMeta(OrbiUser user, AuthMode mode, String? deviceName) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kCachedUser, jsonEncode(user.toJson()));
    await prefs.setString(_kAuthMode, mode.name);
    if (deviceName != null && deviceName.isNotEmpty) {
      await prefs.setString(_kDeviceName, deviceName);
    }
  }

  Future<({OrbiUser? user, AuthMode mode, String? deviceName})> _readUserMeta() async {
    final prefs = await SharedPreferences.getInstance();
    final rawUser = prefs.getString(_kCachedUser);
    OrbiUser? user;
    if (rawUser != null && rawUser.isNotEmpty) {
      try {
        final decoded = jsonDecode(rawUser);
        if (decoded is Map<Object?, Object?>) {
          user = OrbiUser.fromJson(
            decoded.map((k, v) => MapEntry(k.toString(), v)),
          );
        }
      } catch (_) {}
    }
    final modeName = prefs.getString(_kAuthMode);
    final mode = modeName == AuthMode.emergencyOperator.name
        ? AuthMode.emergencyOperator
        : AuthMode.pairedDevice;
    return (user: user, mode: mode, deviceName: prefs.getString(_kDeviceName));
  }

  Future<Map<String, Object?>> _safePost(String url, Map<String, Object?> body) async {
    try {
      final resp = await dio.post<Object?>(
        url,
        data: body,
        options: Options(
          headers: const <String, String>{'Content-Type': 'application/json'},
          validateStatus: (_) => true,
        ),
      );
      final status = resp.statusCode ?? 0;
      final data = _asMap(resp.data);
      if (status >= 200 && status < 300 && data['success'] != false) {
        return data;
      }
      final msg = (data['error'] ?? data['message'])?.toString() ??
          'Request failed (HTTP $status).';
      if (status == 401) throw UnauthorizedFailure(message: msg, statusCode: status);
      if (status == 403) throw ForbiddenFailure(message: msg, statusCode: status);
      if (status == 400 || status == 422) {
        throw ValidationFailure(message: msg, statusCode: status);
      }
      if (status == 429) throw RateLimitedFailure(message: msg, statusCode: status);
      throw ServerFailure(message: msg, statusCode: status);
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  AppFailure _mapDioError(DioException e) {
    if (e.type == DioExceptionType.badCertificate || e.error is HandshakeException) {
      return const TlsFailure(
        message: 'TLS certificate check failed. Verify the server HTTPS certificate.',
      );
    }
    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.receiveTimeout ||
        e.type == DioExceptionType.sendTimeout) {
      return const TimeoutFailure(
        message: 'Server timed out. Check network or VPN connection.',
      );
    }
    if (e.type == DioExceptionType.connectionError || e.error is SocketException) {
      return const OfflineFailure(
        message: 'Cannot reach the server. Check your internet connection.',
      );
    }
    return UnknownFailure(technicalDetail: e.message);
  }

  String _bestServerUrl(String? returned, String fallback) {
    if (returned == null || returned.trim().isEmpty) return fallback;
    try {
      final norm = AppConfig.normalizeServerUrl(returned, allowHttp: true);
      if (norm.startsWith('https://')) return norm;
      return fallback;
    } catch (_) {
      return fallback;
    }
  }

  Map<String, Object?> _asMap(Object? raw) {
    if (raw is Map<String, Object?>) return raw;
    if (raw is Map<Object?, Object?>) {
      return raw.map((k, v) => MapEntry(k.toString(), v));
    }
    return <String, Object?>{};
  }
}

final authRepositoryProvider = Provider<AuthRepository>((ref) {
  final cfg = ref.read(appConfigProvider);
  return AuthRepository(
    dio: ref.watch(dioProvider),
    secureStore: ref.watch(secureStoreProvider),
    cacheStore: ref.watch(cacheStoreProvider),
    mutationQueue: ref.watch(mutationQueueProvider),
    recentStore: ref.watch(recentEntitiesStoreProvider),
    deviceIdentity: ref.watch(deviceIdentityProvider),
    pushService: ref.watch(pushServiceProvider),
    defaultServerUrl: cfg.defaultServerUrl,
    appVersion: cfg.fullVersion,
  );
});
