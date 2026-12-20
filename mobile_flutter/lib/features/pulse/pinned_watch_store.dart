import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'pulse_models.dart';

/// Persists operator-pinned core OLTs, routers, and VIP circuits shown on Pulse.
class PinnedWatchStore {
  PinnedWatchStore({this.maxItems = 8});

  static const String _kPrefKey = 'orbi_pulse_pins_v4';
  final int maxItems;

  Future<List<PinnedWatchItem>> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(_kPrefKey);
      if (raw == null || raw.isEmpty) return const <PinnedWatchItem>[];
      final decoded = jsonDecode(raw);
      if (decoded is! List<Object?>) return const <PinnedWatchItem>[];
      final out = <PinnedWatchItem>[];
      for (final item in decoded) {
        if (item is Map<Object?, Object?>) {
          final parsed = PinnedWatchItem.fromJson(
            item.map((k, v) => MapEntry(k.toString(), v)),
          );
          if (parsed != null) out.add(parsed);
        }
      }
      return out;
    } catch (_) {
      return const <PinnedWatchItem>[];
    }
  }

  Future<List<PinnedWatchItem>> toggle(PinnedWatchItem item) async {
    final current = await load();
    final exists = current.any((p) => p.dedupeKey == item.dedupeKey);
    final updated = exists
        ? current.where((p) => p.dedupeKey != item.dedupeKey).toList()
        : <PinnedWatchItem>[item, ...current].take(maxItems).toList();
    await _save(updated);
    return updated;
  }

  Future<List<PinnedWatchItem>> remove(String dedupeKey) async {
    final current = await load();
    final updated = current.where((p) => p.dedupeKey != dedupeKey).toList();
    await _save(updated);
    return updated;
  }

  Future<void> clear() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_kPrefKey);
    } catch (_) {}
  }

  Future<void> _save(List<PinnedWatchItem> items) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(
        _kPrefKey,
        jsonEncode(items.map((e) => e.toJson()).toList()),
      );
    } catch (_) {}
  }
}

final pinnedWatchStoreProvider = Provider<PinnedWatchStore>(
  (ref) => PinnedWatchStore(),
);
