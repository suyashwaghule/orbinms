import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

enum TempUnit {
  celsius('C', 'Celsius'),
  fahrenheit('F', 'Fahrenheit');

  const TempUnit(this.symbol, this.label);
  final String symbol;
  final String label;
}

enum DisplayTimezone {
  local('Local'),
  noc('NOC (IST)'),
  utc('UTC');

  const DisplayTimezone(this.label);
  final String label;
}

class AppPreferencesState {
  const AppPreferencesState({
    this.pushSeverity = 'CRITICAL',
    this.quietHoursEnabled = false,
    this.quietHoursStart = '23:00',
    this.quietHoursEnd = '07:00',
    this.dataSaver = false,
    this.tempUnit = TempUnit.celsius,
    this.timezone = DisplayTimezone.local,
  });

  final String pushSeverity;
  final bool quietHoursEnabled;
  final String quietHoursStart;
  final String quietHoursEnd;
  final bool dataSaver;
  final TempUnit tempUnit;
  final DisplayTimezone timezone;

  AppPreferencesState copyWith({
    String? pushSeverity,
    bool? quietHoursEnabled,
    String? quietHoursStart,
    String? quietHoursEnd,
    bool? dataSaver,
    TempUnit? tempUnit,
    DisplayTimezone? timezone,
  }) {
    return AppPreferencesState(
      pushSeverity: pushSeverity ?? this.pushSeverity,
      quietHoursEnabled: quietHoursEnabled ?? this.quietHoursEnabled,
      quietHoursStart: quietHoursStart ?? this.quietHoursStart,
      quietHoursEnd: quietHoursEnd ?? this.quietHoursEnd,
      dataSaver: dataSaver ?? this.dataSaver,
      tempUnit: tempUnit ?? this.tempUnit,
      timezone: timezone ?? this.timezone,
    );
  }
}

class AppPreferencesController extends Notifier<AppPreferencesState> {
  static const _kPushSeverity = 'orbi_pref_push_severity_v4';
  static const _kQuietEnabled = 'orbi_pref_quiet_enabled_v4';
  static const _kQuietStart = 'orbi_pref_quiet_start_v4';
  static const _kQuietEnd = 'orbi_pref_quiet_end_v4';
  static const _kDataSaver = 'orbi_pref_data_saver_v4';
  static const _kTempUnit = 'orbi_pref_temp_unit_v4';
  static const _kTimezone = 'orbi_pref_timezone_v4';

  @override
  AppPreferencesState build() {
    Future<void>.microtask(_hydrate);
    return const AppPreferencesState();
  }

  Future<void> _hydrate() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      if (!ref.mounted) return;
      final sev = prefs.getString(_kPushSeverity) ?? 'CRITICAL';
      final quiet = prefs.getBool(_kQuietEnabled) ?? false;
      final qStart = prefs.getString(_kQuietStart) ?? '23:00';
      final qEnd = prefs.getString(_kQuietEnd) ?? '07:00';
      final saver = prefs.getBool(_kDataSaver) ?? false;
      final unitRaw = prefs.getString(_kTempUnit);
      final tzRaw = prefs.getString(_kTimezone);
      state = AppPreferencesState(
        pushSeverity: sev,
        quietHoursEnabled: quiet,
        quietHoursStart: qStart,
        quietHoursEnd: qEnd,
        dataSaver: saver,
        tempUnit: TempUnit.values.firstWhere(
          (e) => e.name == unitRaw,
          orElse: () => TempUnit.celsius,
        ),
        timezone: DisplayTimezone.values.firstWhere(
          (e) => e.name == tzRaw,
          orElse: () => DisplayTimezone.local,
        ),
      );
    } catch (_) {
      // Safe defaults when SharedPreferences is unavailable.
    }
  }

  Future<void> _save(Future<void> Function(SharedPreferences prefs) fn) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await fn(prefs);
    } catch (_) {}
  }

  Future<void> setPushSeverity(String severity) async {
    final norm = severity.trim().toUpperCase();
    state = state.copyWith(pushSeverity: norm);
    await _save((p) => p.setString(_kPushSeverity, norm));
  }

  Future<void> setQuietHours({
    bool? enabled,
    String? start,
    String? end,
  }) async {
    state = state.copyWith(
      quietHoursEnabled: enabled ?? state.quietHoursEnabled,
      quietHoursStart: start ?? state.quietHoursStart,
      quietHoursEnd: end ?? state.quietHoursEnd,
    );
    await _save((p) async {
      await p.setBool(_kQuietEnabled, state.quietHoursEnabled);
      await p.setString(_kQuietStart, state.quietHoursStart);
      await p.setString(_kQuietEnd, state.quietHoursEnd);
    });
  }

  Future<void> setDataSaver(bool value) async {
    state = state.copyWith(dataSaver: value);
    await _save((p) => p.setBool(_kDataSaver, value));
  }

  Future<void> setTempUnit(TempUnit unit) async {
    state = state.copyWith(tempUnit: unit);
    await _save((p) => p.setString(_kTempUnit, unit.name));
  }

  Future<void> setTimezone(DisplayTimezone tz) async {
    state = state.copyWith(timezone: tz);
    await _save((p) => p.setString(_kTimezone, tz.name));
  }
}

final appPreferencesProvider =
    NotifierProvider<AppPreferencesController, AppPreferencesState>(
  AppPreferencesController.new,
);

/// Compares semantic versions like `4.0.0+1` vs `4.1.0`.
/// Returns `< 0` if `a < b`, `0` if equal, `> 0` if `a > b`.
int compareSemver(String a, String b) {
  List<int> parse(String raw) {
    final clean = raw.trim().replaceFirst(RegExp(r'^v', caseSensitive: false), '').split('+').first.split('-').first;
    final parts = clean.split('.');
    return <int>[
      for (var i = 0; i < 3; i++)
        i < parts.length ? (int.tryParse(parts[i]) ?? 0) : 0,
    ];
  }

  final pa = parse(a);
  final pb = parse(b);
  for (var i = 0; i < 3; i++) {
    if (pa[i] != pb[i]) return pa[i].compareTo(pb[i]);
  }
  return 0;
}
