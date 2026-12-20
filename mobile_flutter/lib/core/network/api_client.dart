import 'dart:async';
import 'dart:io';
import 'dart:math';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/app_config.dart';
import '../errors/app_failure.dart';
import '../storage/secure_store.dart';
import 'connectivity_state.dart';

typedef SessionRevokedCallback = Future<void> Function(String reason);
typedef RefreshTokenCall = Future<String?> Function(String refreshToken);

/// In-memory access token holder so API requests stay decoupled from UI auth state.
class TokenSessionController extends Notifier<String?> {
  @override
  String? build() => null;

  void setAccessToken(String? token) => state = token;
}

final accessTokenProvider = NotifierProvider<TokenSessionController, String?>(
  TokenSessionController.new,
);

/// Production Dio API client:
/// - Bearer auth injection
/// - Single-flight 401 refresh lock (prevents stampede)
/// - Exponential backoff retry for transient 429/502/503/504 on GET/HEAD
/// - Never logs out on 403/500/offline (only explicit 401 + reauth_required)
/// - Detects captive-portal HTML responses masquerading as HTTP 200
class ApiClient {
  ApiClient({
    required this.dio,
    required this.secureStore,
    required this.getAccessToken,
    required this.setAccessToken,
    required this.onSessionRevoked,
    this.onHealthUpdate,
    this.maxRetries = 2,
    this.baseRetryDelay = const Duration(milliseconds: 350),
    this.defaultServerUrl = 'https://orbi.shyamsundarwaghule.online',
  });

  final Dio dio;
  final SecureStore secureStore;
  final String? Function() getAccessToken;
  final void Function(String? token) setAccessToken;
  final SessionRevokedCallback onSessionRevoked;
  final void Function(NetHealth health, {String? detail})? onHealthUpdate;
  final int maxRetries;
  final Duration baseRetryDelay;
  final String defaultServerUrl;

  Future<bool>? _inflightRefresh;

  Future<String> _resolveBaseUrl() async {
    final saved = await secureStore.readServerUrl();
    if (saved != null && saved.trim().isNotEmpty) {
      return saved.trim().replaceAll(RegExp(r'/+$'), '');
    }
    return defaultServerUrl;
  }

  Future<String> buildUrl(String path) async {
    if (RegExp(r'^https?://', caseSensitive: false).hasMatch(path)) return path;
    final base = await _resolveBaseUrl();
    final cleanPath = path.startsWith('/') ? path : '/$path';
    return '$base$cleanPath';
  }

  /// Single-flight access token refresh using persistent device_refresh_token.
  Future<bool> refreshAccessToken() {
    final existing = _inflightRefresh;
    if (existing != null) return existing;

    final future = _performRefresh();
    _inflightRefresh = future;
    return future.whenComplete(() {
      _inflightRefresh = null;
    });
  }

  Future<bool> _performRefresh() async {
    final refreshToken = await secureStore.readRefreshToken();
    if (refreshToken == null || refreshToken.isEmpty) return false;

    final url = await buildUrl('/api/mobile/auth/refresh');
    try {
      final resp = await dio.post<Object?>(
        url,
        data: <String, Object?>{'device_refresh_token': refreshToken},
        options: Options(
          headers: const <String, String>{'Content-Type': 'application/json'},
          extra: const <String, Object?>{'skipAuth': true, 'skipRetry': true},
          validateStatus: (_) => true,
        ),
      );
      final status = resp.statusCode ?? 0;
      final body = _asMap(resp.data);

      if (status >= 200 && status < 300 && body['success'] == true) {
        final nextAccess = body['access_token'];
        if (nextAccess is String && nextAccess.isNotEmpty) {
          setAccessToken(nextAccess);
          onHealthUpdate?.call(NetHealth.online);
          return true;
        }
      }

      // CRITICAL: ONLY revoke session on explicit 401/reauth_required — NEVER on 403/500/network drop!
      if (status == 401 || body['reauth_required'] == true) {
        setAccessToken(null);
        await secureStore.clearSession();
        final errText = body['error'] is String
            ? body['error']! as String
            : 'Session revoked. Activate this device again.';
        await onSessionRevoked(errText);
        return false;
      }

      if (status >= 500) {
        onHealthUpdate?.call(NetHealth.serverError, detail: 'HTTP $status');
      }
      return false;
    } on DioException catch (e) {
      if (e.type == DioExceptionType.connectionError ||
          e.type == DioExceptionType.connectionTimeout) {
        onHealthUpdate?.call(NetHealth.offline, detail: 'Offline mode');
      }
      return false;
    }
  }

  Future<Map<String, Object?>> getJson(
    String path, {
    Map<String, Object?>? query,
    CancelToken? cancelToken,
  }) =>
      _sendJson('GET', path, query: query, cancelToken: cancelToken);

  Future<Map<String, Object?>> postJson(
    String path, {
    Map<String, Object?>? body,
    CancelToken? cancelToken,
  }) =>
      _sendJson('POST', path, body: body, cancelToken: cancelToken);

  Future<Map<String, Object?>> putJson(
    String path, {
    Map<String, Object?>? body,
    CancelToken? cancelToken,
  }) =>
      _sendJson('PUT', path, body: body, cancelToken: cancelToken);

  Future<Map<String, Object?>> patchJson(
    String path, {
    Map<String, Object?>? body,
    CancelToken? cancelToken,
  }) =>
      _sendJson('PATCH', path, body: body, cancelToken: cancelToken);

  Future<Map<String, Object?>> deleteJson(
    String path, {
    CancelToken? cancelToken,
  }) =>
      _sendJson('DELETE', path, cancelToken: cancelToken);

  Future<Map<String, Object?>> _sendJson(
    String method,
    String path, {
    Map<String, Object?>? query,
    Map<String, Object?>? body,
    CancelToken? cancelToken,
    bool retriedAuth = false,
  }) async {
    final url = await buildUrl(path);
    var token = getAccessToken();
    if (token == null || token.isEmpty) {
      final hasRefresh = await secureStore.readRefreshToken();
      if (hasRefresh != null && hasRefresh.isNotEmpty) {
        final ok = await refreshAccessToken();
        if (!ok) {
          throw const OfflineFailure();
        }
        token = getAccessToken();
      }
    }

    final headers = <String, String>{
      'Accept': 'application/json',
      if (method != 'GET' && method != 'DELETE') 'Content-Type': 'application/json',
      if (token != null && token.isNotEmpty) 'Authorization': 'Bearer $token',
    };

    final canRetryTransient = method == 'GET';
    var attempt = 0;

    while (true) {
      try {
        final resp = await dio.request<Object?>(
          url,
          data: body,
          queryParameters: query,
          cancelToken: cancelToken,
          options: Options(
            method: method,
            headers: headers,
            validateStatus: (_) => true,
          ),
        );

        final status = resp.statusCode ?? 0;
        final contentType = (resp.headers.value('content-type') ?? '').toLowerCase();
        final reqId = resp.headers.value('x-request-id');

        // Detect Wi-Fi captive portal returning HTTP 200 HTML instead of JSON.
        if (status >= 200 &&
            status < 300 &&
            contentType.contains('text/html') &&
            resp.data is String) {
          onHealthUpdate?.call(NetHealth.captivePortal);
          throw CaptivePortalFailure(statusCode: status);
        }

        if (status == 401 && !retriedAuth) {
          final refreshed = await refreshAccessToken();
          if (refreshed) {
            return await _sendJson(
              method,
              path,
              query: query,
              body: body,
              cancelToken: cancelToken,
              retriedAuth: true,
            );
          }
          throw UnauthorizedFailure(reauthRequired: true, requestId: reqId);
        }

        final parsed = _asMap(resp.data);

        if (status >= 200 && status < 300) {
          if (parsed['success'] == false) {
            final msg = parsed['error'] ?? parsed['message'] ?? 'Request rejected by server.';
            throw ValidationFailure(
              message: msg.toString(),
              statusCode: status,
              requestId: reqId,
            );
          }
          onHealthUpdate?.call(NetHealth.online);
          return parsed;
        }

        // Transient retry with exponential backoff on GET only.
        if (canRetryTransient &&
            attempt < maxRetries &&
            (status == 429 || status == 502 || status == 503 || status == 504)) {
          attempt++;
          final delayMs = baseRetryDelay.inMilliseconds * pow(2, attempt - 1).toInt();
          await Future<void>.delayed(Duration(milliseconds: delayMs));
          continue;
        }

        if (status >= 500) {
          onHealthUpdate?.call(NetHealth.serverError, detail: 'HTTP $status');
        }
        throw _mapHttpFailure(status, parsed, reqId);
      } on DioException catch (e) {
        if (e.type == DioExceptionType.cancel) {
          throw const CancelledFailure();
        }
        if (e.type == DioExceptionType.connectionTimeout ||
            e.type == DioExceptionType.receiveTimeout ||
            e.type == DioExceptionType.sendTimeout) {
          if (canRetryTransient && attempt < maxRetries) {
            attempt++;
            final delayMs = baseRetryDelay.inMilliseconds * pow(2, attempt - 1).toInt();
            await Future<void>.delayed(Duration(milliseconds: delayMs));
            continue;
          }
          onHealthUpdate?.call(NetHealth.slow, detail: 'Request timed out');
          throw TimeoutFailure(technicalDetail: e.message);
        }
        if (e.type == DioExceptionType.badCertificate || e.error is HandshakeException) {
          throw TlsFailure(technicalDetail: e.message ?? e.error?.toString());
        }
        if (e.type == DioExceptionType.connectionError || e.error is SocketException) {
          onHealthUpdate?.call(NetHealth.offline, detail: 'Cannot reach server');
          throw OfflineFailure(technicalDetail: e.message ?? e.error?.toString());
        }
        throw UnknownFailure(technicalDetail: e.message);
      }
    }
  }

  AppFailure _mapHttpFailure(int status, Map<String, Object?> body, String? reqId) {
    final serverMsg = (body['error'] ?? body['message'])?.toString().trim();
    if (status == 400 || status == 422) {
      return ValidationFailure(
        message: (serverMsg != null && serverMsg.isNotEmpty)
            ? serverMsg
            : 'Invalid request parameters.',
        statusCode: status,
        requestId: reqId,
      );
    }
    if (status == 401) {
      return UnauthorizedFailure(
        message: serverMsg ?? 'Session expired. Activate this device again.',
        reauthRequired: body['reauth_required'] == true,
        statusCode: status,
        requestId: reqId,
      );
    }
    if (status == 403) {
      return ForbiddenFailure(
        message: serverMsg ?? 'You do not have permission for this action.',
        statusCode: status,
        requestId: reqId,
      );
    }
    if (status == 404) {
      return NotFoundFailure(
        message: serverMsg ?? 'The requested resource was not found.',
        statusCode: status,
        requestId: reqId,
      );
    }
    if (status == 429) {
      return RateLimitedFailure(
        message: serverMsg ?? 'Too many requests. Please wait a moment.',
        statusCode: status,
        requestId: reqId,
      );
    }
    if (status >= 500) {
      return ServerFailure(
        message: 'OrbiNMS server is temporarily unavailable (HTTP $status).',
        technicalDetail: serverMsg,
        statusCode: status,
        requestId: reqId,
      );
    }
    return UnknownFailure(
      message: serverMsg ?? 'Request failed (HTTP $status).',
      statusCode: status,
      requestId: reqId,
    );
  }

  Map<String, Object?> _asMap(Object? raw) {
    if (raw is Map<String, Object?>) return raw;
    if (raw is Map<Object?, Object?>) {
      return raw.map((k, v) => MapEntry(k.toString(), v));
    }
    // Preserve top-level JSON arrays (e.g. /api/network/ipam/pools, /api/network/services)
    // instead of silently flattening them to empty objects.
    if (raw is List<Object?>) {
      return <String, Object?>{'items': raw};
    }
    return <String, Object?>{};
  }
}

final dioProvider = Provider<Dio>((ref) {
  final cfg = ref.watch(appConfigProvider);
  return Dio(
    BaseOptions(
      connectTimeout: cfg.connectTimeout,
      receiveTimeout: cfg.receiveTimeout,
      sendTimeout: cfg.connectTimeout,
    ),
  );
});

/// Mutable callback hook so AuthController handles revocations without circular Riverpod deps.
class SessionRevokedHook {
  SessionRevokedCallback? callback;
}

final sessionRevokedHookProvider = Provider<SessionRevokedHook>(
  (ref) => SessionRevokedHook(),
);

final apiClientProvider = Provider<ApiClient>((ref) {
  final cfg = ref.watch(appConfigProvider);
  final dio = ref.watch(dioProvider);
  final secureStore = ref.watch(secureStoreProvider);
  final netCtrl = ref.read(connectivityProvider.notifier);
  final revokedHook = ref.watch(sessionRevokedHookProvider);

  return ApiClient(
    dio: dio,
    secureStore: secureStore,
    defaultServerUrl: cfg.defaultServerUrl,
    getAccessToken: () => ref.read(accessTokenProvider),
    setAccessToken: (t) => ref.read(accessTokenProvider.notifier).setAccessToken(t),
    onSessionRevoked: (reason) async {
      await revokedHook.callback?.call(reason);
    },
    onHealthUpdate: (health, {detail}) {
      switch (health) {
        case NetHealth.online:
          netCtrl.markOnline();
        case NetHealth.slow:
          netCtrl.markSlow();
        case NetHealth.offline:
          netCtrl.markOffline(detail);
        case NetHealth.serverError:
          netCtrl.markServerError(detail);
        case NetHealth.captivePortal:
          netCtrl.markCaptivePortal();
      }
    },
  );
});
