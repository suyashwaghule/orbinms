import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'search_models.dart';

/// Persists recently viewed REAL entities (not raw typo strings). Cleared on logout.
class RecentEntitiesStore {
  RecentEntitiesStore({this.maxItems = 12});

  static const String _kPrefKey = 'orbi_recent_entities_v4';
  final int maxItems;

  Future<List<RecentEntity>> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(_kPrefKey);
      if (raw == null || raw.isEmpty) return const <RecentEntity>[];
      final decoded = jsonDecode(raw);
      if (decoded is! List<Object?>) return const <RecentEntity>[];
      final out = <RecentEntity>[];
      for (final item in decoded) {
        if (item is Map<Object?, Object?>) {
          final parsed = RecentEntity.fromJson(
            item.map((k, v) => MapEntry(k.toString(), v)),
          );
          if (parsed != null) out.add(parsed);
        }
      }
      return out;
    } catch (_) {
      return const <RecentEntity>[];
    }
  }

  Future<List<RecentEntity>> recordHit(SearchHit hit, {DateTime? now}) async {
    final current = await load();
    final next = RecentEntity(
      entityType: hit.entityType,
      id: hit.id,
      title: hit.title,
      subtitle: hit.subtitle,
      route: hit.resolveRoute(),
      viewedAtMs: (now ?? DateTime.now()).millisecondsSinceEpoch,
    );
    final updated = <RecentEntity>[
      next,
      ...current.where((e) => e.dedupeKey != next.dedupeKey),
    ].take(maxItems).toList();
    await _save(updated);
    return updated;
  }

  Future<void> clear() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_kPrefKey);
    } catch (_) {}
  }

  Future<void> _save(List<RecentEntity> items) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(
        _kPrefKey,
        jsonEncode(items.map((e) => e.toJson()).toList()),
      );
    } catch (_) {}
  }
}

final recentEntitiesStoreProvider = Provider<RecentEntitiesStore>(
  (ref) => RecentEntitiesStore(),
);
