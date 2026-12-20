import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/native/device_identity.dart';
import 'package:orbinms_mobile/core/native/push_service.dart';
import 'package:orbinms_mobile/core/storage/cache_store.dart';
import 'package:orbinms_mobile/core/storage/mutation_queue.dart';
import 'package:orbinms_mobile/core/storage/secure_store.dart';
import 'package:orbinms_mobile/features/auth/auth_models.dart';
import 'package:orbinms_mobile/features/auth/auth_repository.dart';
import 'package:orbinms_mobile/features/auth/pairing_code_formatter.dart';
import 'package:orbinms_mobile/features/search/recent_entities_store.dart';
import 'package:orbinms_mobile/features/search/search_models.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _MemKv implements SecureKeyValue {
  final Map<String, String> map = <String, String>{};
  @override
  Future<void> delete(String key) async => map.remove(key);
  @override
  Future<void> deleteAll() async => map.clear();
  @override
  Future<String?> read(String key) async => map[key];
  @override
  Future<void> write(String key, String value) async => map[key] = value;
}

class _MockDio extends Mock implements Dio {}

class _MockPush extends Mock implements PushService {}

class _FakeIdentity extends DeviceIdentityService {
  @override
  Future<String> getReadableDeviceName() async => 'Pixel 8 Field';
  @override
  Future<String> getPlatformKey() async => 'android';
}

void main() {
  setUpAll(() {
    registerFallbackValue(Options());
    registerFallbackValue(Duration.zero);
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test('PairingCodeFormatter formats codes and extracts server URL on smart paste', () {
    String? extractedServer;
    final formatter = PairingCodeFormatter(
      onExtractedServerUrl: (url) => extractedServer = url,
    );

    final typed = formatter.formatEditUpdate(
      const TextEditingValue(),
      const TextEditingValue(
        text: 'orbiab12cd34',
        selection: TextSelection.collapsed(offset: 12),
      ),
    );
    expect(typed.text, 'ORBI-AB12-CD34');
    expect(typed.selection.baseOffset, 14);

    final pasted = formatter.formatEditUpdate(
      const TextEditingValue(),
      const TextEditingValue(
        text: 'orbinms://pair?code=ORBI-9988-7766&server=https://orbi.example.com',
        selection: TextSelection.collapsed(offset: 66),
      ),
    );
    expect(pasted.text, 'ORBI-9988-7766');
    expect(extractedServer, 'https://orbi.example.com');
  });

  test('AuthRepository pairs, restores offline safely, and wipes all local data on logout', () async {
    final dio = _MockDio();
    final push = _MockPush();
    final kv = _MemKv();
    final secure = SecureStore(kv);
    final cache = CacheStore();
    final queue = MutationQueue();
    final recent = RecentEntitiesStore();

    when(() => push.currentToken).thenReturn('fcm_test_token_1234567890');
    when(() => push.registerWithBackend()).thenAnswer((_) async => true);
    when(() => push.unregisterFromBackend(timeout: any(named: 'timeout')))
        .thenAnswer((_) async => true);

    when(
      () => dio.post<Object?>(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) async {
      final url = inv.positionalArguments.first as String;
      if (url.endsWith('/api/mobile/pairing/exchange')) {
        return Response<Object?>(
          requestOptions: RequestOptions(path: url),
          statusCode: 200,
          data: <String, Object?>{
            'success': true,
            'access_token': 'jwt_access_1',
            'device_refresh_token': 'orbi_md_persist_1',
            'server_url': 'https://orbi.example.com',
            'user': <String, Object?>{
              'id': 7,
              'name': 'Ops Lead',
              'email': 'ops@example.com',
              'role': 'admin',
              'permissions': <String>['network:read'],
            },
          },
        );
      }
      if (url.endsWith('/api/mobile/auth/refresh')) {
        throw DioException(
          requestOptions: RequestOptions(path: url),
          type: DioExceptionType.connectionError,
        );
      }
      return Response<Object?>(
        requestOptions: RequestOptions(path: url),
        statusCode: 200,
        data: <String, Object?>{'success': true},
      );
    });

    final repo = AuthRepository(
      dio: dio,
      secureStore: secure,
      cacheStore: cache,
      mutationQueue: queue,
      recentStore: recent,
      deviceIdentity: _FakeIdentity(),
      pushService: push,
      defaultServerUrl: 'https://orbi.example.com',
      appVersion: '4.0.0+1',
    );

    final session = await repo.pairWithCode(
      serverUrl: 'https://orbi.example.com',
      code: 'ORBI-AB12-CD34',
      deviceName: 'Pixel 8 Field',
    );
    expect(session.user.name, 'Ops Lead');
    expect(await secure.readRefreshToken(), 'orbi_md_persist_1');

    // Add cache + recent item to prove logout clears them.
    await cache.put('k1', <String, Object?>{'a': 1}, ttl: const Duration(minutes: 5));
    await recent.recordHit(
      const SearchHit(entityType: 'olt', id: '3', title: 'OLT Core', subtitle: '10.0.0.1'),
    );

    // Offline cold start must stay logged in with cached user snapshot.
    final restored = await repo.restoreSession();
    expect(restored.session, isNotNull);
    expect(restored.isOffline, isTrue);
    expect(restored.session!.user.id, 7);

    // Logout must unregister push token and clear every store.
    await repo.logout();
    verify(() => push.unregisterFromBackend(timeout: any(named: 'timeout'))).called(1);
    expect(await secure.readRefreshToken(), isNull);
    expect(cache.entryCount, 0);
    expect(await recent.load(), isEmpty);
  });

  test('emergencyLogin throws TotpRequiredException when server demands 2FA', () async {
    final dio = _MockDio();
    final push = _MockPush();
    when(
      () => dio.post<Object?>(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) async {
      return Response<Object?>(
        requestOptions: RequestOptions(path: inv.positionalArguments.first as String),
        statusCode: 403,
        data: <String, Object?>{
          'success': false,
          'requires_totp': true,
          'message': 'Enter 6-digit authenticator code.',
        },
      );
    });

    final repo = AuthRepository(
      dio: dio,
      secureStore: SecureStore(_MemKv()),
      cacheStore: CacheStore(),
      mutationQueue: MutationQueue(),
      recentStore: RecentEntitiesStore(),
      deviceIdentity: _FakeIdentity(),
      pushService: push,
      defaultServerUrl: 'https://orbi.example.com',
      appVersion: '4.0.0+1',
    );

    expect(
      () => repo.emergencyLogin(
        serverUrl: 'https://orbi.example.com',
        email: 'admin@example.com',
        password: 'pw',
      ),
      throwsA(isA<TotpRequiredException>()),
    );
  });
}
