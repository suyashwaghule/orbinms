import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/storage/cache_store.dart';

void main() {
  test('CacheStore enforces TTL, stale fallback, LRU eviction, and scoping', () async {
    final store = CacheStore(maxEntries: 2, maxBytes: 1024);
    final t0 = DateTime(2026, 12, 20, 10, 0);

    final kA = CacheStore.scopedKey(serverUrl: 'https://a', userId: '1', key: 'k');
    final kB = CacheStore.scopedKey(serverUrl: 'https://a', userId: '2', key: 'k');
    expect(kA, isNot(kB));

    await store.put('a', {'v': 1}, ttl: const Duration(seconds: 30), now: t0);
    await store.put('b', {'v': 2}, ttl: const Duration(seconds: 30), now: t0);

    // Promote 'a' to MRU so 'b' is evicted next.
    final freshA = await store.get('a', now: t0.add(const Duration(seconds: 10)));
    expect(freshA, isNotNull);
    expect(freshA!.isStale, isFalse);

    await store.put('c', {'v': 3}, ttl: const Duration(seconds: 30), now: t0);
    expect(store.entryCount, 2);
    expect(await store.get('b', allowStale: true, now: t0), isNull);
    expect(await store.get('a', allowStale: true, now: t0), isNotNull);

    // Expired entry hidden by default, returned with isStale=true when requested.
    final later = t0.add(const Duration(minutes: 2));
    expect(await store.get('a', now: later), isNull);
    final stale = await store.get('a', allowStale: true, now: later);
    expect(stale, isNotNull);
    expect(stale!.isStale, isTrue);
  });

  test('CacheStore persists across instances using backing file', () async {
    final tmpDir = await Directory.systemTemp.createTemp('orbi_cache_test_');
    addTearDown(() => tmpDir.delete(recursive: true));
    final file = File('${tmpDir.path}/cache.json');

    final w = CacheStore(backingFile: file);
    await w.put('fleet', {'online': 42}, ttl: const Duration(minutes: 5));

    final r = CacheStore(backingFile: file);
    final hit = await r.get('fleet');
    expect(hit, isNotNull);
    expect((hit!.decode()! as Map<String, Object?>)['online'], 42);
  });
}
