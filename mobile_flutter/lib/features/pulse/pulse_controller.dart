import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors/app_failure.dart';
import 'pinned_watch_store.dart';
import 'pulse_models.dart';
import 'pulse_repository.dart';

class PulseState {
  const PulseState({
    this.snapshot,
    this.pins = const <PinnedWatchItem>[],
    this.loading = true,
    this.refreshing = false,
    this.isStale = false,
    this.errorMessage,
    this.technicalDetail,
  });

  final PulseSnapshot? snapshot;
  final List<PinnedWatchItem> pins;
  final bool loading;
  final bool refreshing;
  final bool isStale;
  final String? errorMessage;
  final String? technicalDetail;

  bool get hasSnapshot => snapshot != null;

  PulseState copyWith({
    PulseSnapshot? snapshot,
    List<PinnedWatchItem>? pins,
    bool? loading,
    bool? refreshing,
    bool? isStale,
    String? errorMessage,
    String? technicalDetail,
    bool clearError = false,
  }) {
    return PulseState(
      snapshot: snapshot ?? this.snapshot,
      pins: pins ?? this.pins,
      loading: loading ?? this.loading,
      refreshing: refreshing ?? this.refreshing,
      isStale: isStale ?? this.isStale,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      technicalDetail: clearError ? null : (technicalDetail ?? this.technicalDetail),
    );
  }
}

class PulseController extends Notifier<PulseState> {
  PulseRepository get _repo => ref.read(pulseRepositoryProvider);
  PinnedWatchStore get _pinStore => ref.read(pinnedWatchStoreProvider);

  @override
  PulseState build() {
    unawaited(_bootstrap());
    return const PulseState();
  }

  Future<void> _bootstrap() async {
    final pins = await _pinStore.load();
    final cached = await _repo.readCached();
    if (!ref.mounted) return;

    if (cached != null) {
      state = PulseState(
        snapshot: cached.snapshot,
        pins: pins,
        loading: false,
        refreshing: true,
        isStale: true,
      );
    } else {
      state = state.copyWith(pins: pins, loading: true);
    }

    await refresh();
  }

  /// Holds refresh spinner until async fetch settles.
  /// Never reports success or overwrites valid cache when fetch fails.
  Future<bool> refresh() async {
    state = state.copyWith(refreshing: true, clearError: true);
    try {
      final live = await _repo.fetchLive();
      if (!ref.mounted) return true;
      state = state.copyWith(
        snapshot: live,
        loading: false,
        refreshing: false,
        isStale: false,
        clearError: true,
      );
      return true;
    } on AppFailure catch (e) {
      if (!ref.mounted) return false;
      state = state.copyWith(
        loading: false,
        refreshing: false,
        isStale: state.snapshot != null,
        errorMessage: e.message,
        technicalDetail: e.technicalDetail,
      );
      return false;
    } catch (e) {
      if (!ref.mounted) return false;
      state = state.copyWith(
        loading: false,
        refreshing: false,
        isStale: state.snapshot != null,
        errorMessage: 'Unable to refresh Pulse telemetry.',
        technicalDetail: e.toString(),
      );
      return false;
    }
  }

  /// Optimistically acknowledges a grouped incident and rolls back on failure.
  Future<({bool ok, int ackedCount, int failedCount, String? error})> ackGroup(
    PulseAlertGroup group,
  ) async {
    final prev = state.snapshot;
    if (prev == null || group.alarmIds.isEmpty) {
      return (ok: false, ackedCount: 0, failedCount: 0, error: 'Nothing to acknowledge.');
    }

    final remaining = prev.alertGroups.where((g) => g.groupKey != group.groupKey).toList();
    final nextCrit = (prev.fleet.criticalAlerts - (group.severity == 'critical' ? group.unackedCount : 0))
        .clamp(0, prev.fleet.criticalAlerts);
    state = state.copyWith(
      snapshot: PulseSnapshot(
        fleet: PulseFleetKpi(
          totalDevices: prev.fleet.totalDevices,
          onlineDevices: prev.fleet.onlineDevices,
          offlineDevices: prev.fleet.offlineDevices,
          degradedDevices: prev.fleet.degradedDevices,
          activeAlerts: (prev.fleet.activeAlerts - group.unackedCount).clamp(0, prev.fleet.activeAlerts),
          criticalAlerts: nextCrit,
          warningAlerts: prev.fleet.warningAlerts,
        ),
        opticalFleet: prev.opticalFleet,
        alertBuckets24h: prev.alertBuckets24h,
        totalAlerts24h: prev.totalAlerts24h,
        attentionNodes: prev.attentionNodes,
        alertGroups: remaining,
        syncedAt: prev.syncedAt,
      ),
    );

    try {
      final res = await _repo.ackGroup(group.alarmIds);
      return (ok: true, ackedCount: res.ackedCount, failedCount: res.failedCount, error: null);
    } on AppFailure catch (e) {
      if (ref.mounted) state = state.copyWith(snapshot: prev);
      return (ok: false, ackedCount: 0, failedCount: group.alarmIds.length, error: e.message);
    } catch (_) {
      if (ref.mounted) state = state.copyWith(snapshot: prev);
      return (ok: false, ackedCount: 0, failedCount: group.alarmIds.length, error: 'Acknowledge failed.');
    }
  }

  /// Restores an optimistically dismissed group during Undo window.
  void restoreSnapshot(PulseSnapshot prev) {
    if (!ref.mounted) return;
    state = state.copyWith(snapshot: prev);
  }

  Future<void> togglePin(PinnedWatchItem item) async {
    final next = await _pinStore.toggle(item);
    if (ref.mounted) state = state.copyWith(pins: next);
  }

  Future<void> removePin(String dedupeKey) async {
    final next = await _pinStore.remove(dedupeKey);
    if (ref.mounted) state = state.copyWith(pins: next);
  }
}

final pulseProvider = NotifierProvider<PulseController, PulseState>(
  PulseController.new,
);
