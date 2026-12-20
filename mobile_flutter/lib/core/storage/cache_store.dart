import 'dart:collection';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:path_provider/path_provider.dart';

class CacheEntry {
  const CacheEntry({
    required this.key,
    required this.jsonData,
    required this.syncedAt,
    required this.ttlMs,
    required this.byteSize,
    this.isStale = false,
  });

  final String key;
  final String jsonData;
  final DateTime syncedAt;
  final int ttlMs;
  final int byteSize;
  final bool isStale;

  Object? decode() => jsonDecode(jsonData);

  CacheEntry copyWith({bool? isStale}) => CacheEntry(
        key: key,
        jsonData: jsonData,
        syncedAt: syncedAt,
        ttlMs: ttlMs,
        byteSize: byteSize,
        isStale: isStale ?? this.isStale,
      );

  Map<String, Object?> toMetaMap() => {
        'k': key,
        'd': jsonData,
        't': syncedAt.millisecondsSinceEpoch,
        'ttl': ttlMs,
        'b': byteSize,
      };

  static CacheEntry? fromMetaMap(Map<String, Object?> map) {
    final key = map['k'];
    final data = map['d'];
    final ts = map['t'];
    final ttl = map['ttl'];
    if (key is! String || data is! String || ts is! int || ttl is! int) {
      return null;
    }
    return CacheEntry(
      key: key,
      jsonData: data,
      syncedAt: DateTime.fromMillisecondsSinceEpoch(ts),
      ttlMs: ttl,
      byteSize: (map['b'] is int) ? (map['b']! as int) : utf8.encode(data).length,
    );
  }
}

/// Bounded in-memory L1 + optional JSON file L2 LRU cache with per-key TTL
/// and explicit stale fallback for zero-signal field work.
class CacheStore {
  CacheStore({
    this.maxEntries = 120,
    this.maxBytes = 4 * 1024 * 1024,
    this._backingFile,
  });

  final int maxEntries;
  final int maxBytes;
  final File? _backingFile;

  // Insertion-ordered map; moved to tail on read/write for true LRU eviction.
  final LinkedHashMap<String, CacheEntry> _entries = LinkedHashMap<String, CacheEntry>();
  int _totalBytes = 0;
  bool _loaded = false;

  int get entryCount => _entries.length;
  int get totalBytes => _totalBytes;

  Future<void> init() async {
    if (_loaded) return;
    _loaded = true;
    final file = _backingFile;
    if (file == null || !file.existsSync()) return;
    try {
      final raw = await file.readAsString();
      final decoded = jsonDecode(raw);
      if (decoded is List<Object?>) {
        for (final item in decoded) {
          if (item is Map<Object?, Object?>) {
            final entry = CacheEntry.fromMetaMap(
              item.map((k, v) => MapEntry(k.toString(), v)),
            );
            if (entry != null) {
              _entries[entry.key] = entry;
              _totalBytes += entry.byteSize;
            }
          }
        }
        _evictIfNeeded();
      }
    } catch (_) {
      // Corrupt cache file never crashes startup; reset safely.
      _entries.clear();
      _totalBytes = 0;
    }
  }

  /// Scope keys by server origin & user ID so switching accounts never leaks cached data.
  static String scopedKey({
    required String serverUrl,
    required String? userId,
    required String key,
  }) {
    final uid = (userId == null || userId.isEmpty) ? 'anon' : userId;
    return '$serverUrl|$uid|$key';
  }

  Future<void> put(
    String key,
    Object? value, {
    required Duration ttl,
    DateTime? now,
  }) async {
    await init();
    final encoded = jsonEncode(value);
    final bytes = utf8.encode(encoded).length;
    if (bytes > maxBytes) return;

    final existing = _entries.remove(key);
    if (existing != null) _totalBytes -= existing.byteSize;

    final entry = CacheEntry(
      key: key,
      jsonData: encoded,
      syncedAt: now ?? DateTime.now(),
      ttlMs: ttl.inMilliseconds,
      byteSize: bytes,
    );
    _entries[key] = entry;
    _totalBytes += bytes;
    _evictIfNeeded();
    await _persist();
  }

  Future<CacheEntry?> get(
    String key, {
    bool allowStale = false,
    DateTime? now,
  }) async {
    await init();
    final entry = _entries.remove(key);
    if (entry == null) return null;

    // Promote to MRU tail.
    _entries[key] = entry;
    final ageMs = (now ?? DateTime.now()).difference(entry.syncedAt).inMilliseconds;
    final expired = ageMs > entry.ttlMs;
    if (expired && !allowStale) return null;
    return entry.copyWith(isStale: expired);
  }

  Future<void> remove(String key) async {
    await init();
    final removed = _entries.remove(key);
    if (removed != null) {
      _totalBytes -= removed.byteSize;
      await _persist();
    }
  }

  Future<void> clearAll() async {
    await init();
    _entries.clear();
    _totalBytes = 0;
    await _persist();
  }

  void _evictIfNeeded() {
    while (_entries.length > maxEntries || _totalBytes > maxBytes) {
      if (_entries.isEmpty) break;
      final oldestKey = _entries.keys.first;
      final removed = _entries.remove(oldestKey);
      if (removed != null) _totalBytes -= removed.byteSize;
    }
  }

  Future<void> _persist() async {
    final file = _backingFile;
    if (file == null) return;
    try {
      final payload = _entries.values.map((e) => e.toMetaMap()).toList();
      final tmp = File('${file.path}.tmp');
      await tmp.writeAsString(jsonEncode(payload));
      await tmp.rename(file.path);
    } catch (_) {
      // Best-effort disk flush; memory L1 remains valid.
    }
  }
}

final cacheStoreProvider = Provider<CacheStore>((ref) {
  return CacheStore();
});

/// Initializes disk-backed CacheStore once at boot (overridable in tests).
Future<CacheStore> createDiskCacheStore({
  int maxEntries = 120,
  int maxBytes = 4 * 1024 * 1024,
}) async {
  final dir = await getApplicationSupportDirectory();
  final store = CacheStore(
    maxEntries: maxEntries,
    maxBytes: maxBytes,
    backingFile: File('${dir.path}/orbi_lru_cache_v4.json'),
  );
  await store.init();
  return store;
}
