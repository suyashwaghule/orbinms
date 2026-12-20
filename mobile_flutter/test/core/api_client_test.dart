import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/errors/app_failure.dart';
import 'package:orbinms_mobile/core/network/api_client.dart';
import 'package:orbinms_mobile/core/storage/secure_store.dart';

class _MemSecureKv implements SecureKeyValue {
  final Map<String, String> _m = {};
  @override
  Future<void> delete(String key) async => _m.remove(key);
  @override
  Future<void> deleteAll() async => _m.clear();
  @override
  Future<String?> read(String key) async => _m[key];
  @override
  Future<void> write(String key, String value) async => _m[key] = value;
}

class _FakeAdapter implements HttpClientAdapter {
  _FakeAdapter(this.handler);
  final Future<ResponseBody> Function(RequestOptions options) handler;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) =>
      handler(options);

  @override
  void close({bool force = false}) {}
}

ResponseBody _jsonBody(Map<String, Object?> data, int status, {Map<String, List<String>>? headers}) {
  return ResponseBody.fromString(
    jsonEncode(data),
    status,
    headers: headers ?? {Headers.contentTypeHeader: ['application/json']},
  );
}

void main() {
  test('ApiClient performs single-flight refresh on concurrent 401 responses', () async {
    var refreshCalls = 0;
    String? accessToken = 'stale_tok';
    var revoked = false;
    final kv = _MemSecureKv();
    final secure = SecureStore(kv);
    await secure.saveRefreshToken('rt_valid');

    final dio = Dio();
    dio.httpClientAdapter = _FakeAdapter((opts) async {
      if (opts.path.endsWith('/auth/refresh')) {
        refreshCalls++;
        await Future<void>.delayed(const Duration(milliseconds: 30));
        return _jsonBody({'success': true, 'access_token': 'fresh_tok'}, 200);
      }
      if (opts.headers['Authorization'] == 'Bearer stale_tok') {
        return _jsonBody({'error': 'expired'}, 401);
      }
      return _jsonBody({'success': true, 'ok': true}, 200);
    });

    final client = ApiClient(
      dio: dio,
      secureStore: secure,
      getAccessToken: () => accessToken,
      setAccessToken: (t) => accessToken = t,
      onSessionRevoked: (_) async => revoked = true,
      baseRetryDelay: const Duration(milliseconds: 1),
    );

    final results = await Future.wait([
      client.getJson('/api/mobile/bootstrap'),
      client.getJson('/api/mobile/alerts'),
    ]);
    expect(results[0]['ok'], isTrue);
    expect(results[1]['ok'], isTrue);
    expect(refreshCalls, 1);
    expect(revoked, isFalse);
    expect(accessToken, 'fresh_tok');
  });

  test('ApiClient NEVER logs out on 403 or 500 during refresh', () async {
    String? accessToken = 'tok';
    var revoked = false;
    final kv = _MemSecureKv();
    final secure = SecureStore(kv);
    await secure.saveRefreshToken('rt_valid');

    final dio = Dio();
    dio.httpClientAdapter = _FakeAdapter((_) async => _jsonBody({'error': 'waf block'}, 403));

    final client = ApiClient(
      dio: dio,
      secureStore: secure,
      getAccessToken: () => accessToken,
      setAccessToken: (t) => accessToken = t,
      onSessionRevoked: (_) async => revoked = true,
      baseRetryDelay: const Duration(milliseconds: 1),
    );

    final ok = await client.refreshAccessToken();
    expect(ok, isFalse);
    expect(revoked, isFalse);
    expect(await secure.readRefreshToken(), 'rt_valid');
  });

  test('ApiClient revokes session on explicit 401 from refresh', () async {
    String? accessToken = 'tok';
    var revokedReason = '';
    final kv = _MemSecureKv();
    final secure = SecureStore(kv);
    await secure.saveRefreshToken('rt_revoked');

    final dio = Dio();
    dio.httpClientAdapter = _FakeAdapter(
      (_) async => _jsonBody({'error': 'Device revoked', 'reauth_required': true}, 401),
    );

    final client = ApiClient(
      dio: dio,
      secureStore: secure,
      getAccessToken: () => accessToken,
      setAccessToken: (t) => accessToken = t,
      onSessionRevoked: (r) async => revokedReason = r,
    );

    final ok = await client.refreshAccessToken();
    expect(ok, isFalse);
    expect(revokedReason, 'Device revoked');
    expect(await secure.readRefreshToken(), isNull);
  });

  test('ApiClient retries transient 502 on GET and detects captive portal HTML', () async {
    var attempts = 0;
    final secure = SecureStore(_MemSecureKv());
    final dio = Dio();
    dio.httpClientAdapter = _FakeAdapter((opts) async {
      if (opts.path.endsWith('/portal')) {
        return ResponseBody.fromString(
          '<html>login</html>',
          200,
          headers: {Headers.contentTypeHeader: ['text/html; charset=utf-8']},
        );
      }
      attempts++;
      if (attempts == 1) return _jsonBody({'error': 'bad gateway'}, 502);
      return _jsonBody({'success': true, 'recovered': true}, 200);
    });

    final client = ApiClient(
      dio: dio,
      secureStore: secure,
      getAccessToken: () => 'tok',
      setAccessToken: (_) {},
      onSessionRevoked: (_) async {},
      baseRetryDelay: const Duration(milliseconds: 1),
    );

    final res = await client.getJson('/api/mobile/bootstrap');
    expect(res['recovered'], isTrue);
    expect(attempts, 2);

    expect(
      () => client.getJson('/portal'),
      throwsA(isA<CaptivePortalFailure>()),
    );
  });
}
