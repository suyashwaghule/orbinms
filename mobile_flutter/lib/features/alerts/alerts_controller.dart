import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors/app_failure.dart';
import 'alerts_models.dart';
import 'alerts_repository.dart';

class AlertsState {
  const AlertsState({
    this.filter = AlertFilter.unacked,
    this.groupedMode = true,
    this.items = const <AlertItem>[],
    this.groups = const <IncidentGroup>[],
    this.expandedGroupKeys = const <String>{},
    this.selectedIds = const <int>{},
    this.mutedKeys = const <String>{},
    this.summary = const AlertSummary(),
    this.page = 1,
    this.hasMore = false,
    this.loading = true,
    this.refreshing = false,
    this.errorMessage,
    this.technicalDetail,
  });

  final AlertFilter filter;
  final bool groupedMode;
  final List<AlertItem> items;
  final List<IncidentGroup> groups;
  final Set<String> expandedGroupKeys;
  final Set<int> selectedIds;
  final Set<String> mutedKeys;
  final AlertSummary summary;
  final int page;
  final bool hasMore;
  final bool loading;
  final bool refreshing;
  final String? errorMessage;
  final String? technicalDetail;

  bool get isSelectionMode => selectedIds.isNotEmpty;

  List<AlertItem> get visibleItems {
    if (filter == AlertFilter.unacked) {
      return items.where((a) => !a.isAcknowledged).toList();
    }
    return items;
  }

  AlertsState copyWith({
    AlertFilter? filter,
    bool? groupedMode,
    List<AlertItem>? items,
    List<IncidentGroup>? groups,
    Set<String>? expandedGroupKeys,
    Set<int>? selectedIds,
    Set<String>? mutedKeys,
    AlertSummary? summary,
    int? page,
    bool? hasMore,
    bool? loading,
    bool? refreshing,
    String? errorMessage,
    String? technicalDetail,
    bool clearError = false,
  }) {
    return AlertsState(
      filter: filter ?? this.filter,
      groupedMode: groupedMode ?? this.groupedMode,
      items: items ?? this.items,
      groups: groups ?? this.groups,
      expandedGroupKeys: expandedGroupKeys ?? this.expandedGroupKeys,
      selectedIds: selectedIds ?? this.selectedIds,
      mutedKeys: mutedKeys ?? this.mutedKeys,
      summary: summary ?? this.summary,
      page: page ?? this.page,
      hasMore: hasMore ?? this.hasMore,
      loading: loading ?? this.loading,
      refreshing: refreshing ?? this.refreshing,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      technicalDetail: clearError ? null : (technicalDetail ?? this.technicalDetail),
    );
  }
}

class AlertsController extends Notifier<AlertsState> {
  AlertsRepository get _repo => ref.read(alertsRepositoryProvider);

  @override
  AlertsState build() {
    Future<void>.microtask(refresh);
    return const AlertsState();
  }

  Future<bool> refresh() async {
    state = state.copyWith(
      refreshing: true,
      loading: state.items.isEmpty && state.groups.isEmpty,
      clearError: true,
    );
    try {
      final sev = state.filter.apiSeverity;
      final results = await Future.wait<Object>(<Future<Object>>[
        _repo.fetchAlerts(page: 1, perPage: 30, severity: sev),
        _repo.fetchGrouped(
          severity: sev,
          unackedOnly: state.filter == AlertFilter.unacked,
        ),
      ]);
      if (!ref.mounted) return true;
      final pageRes = results[0] as AlertsPageResult;
      final groups = results[1] as List<IncidentGroup>;
      state = state.copyWith(
        items: pageRes.items,
        groups: groups,
        summary: pageRes.summary,
        page: 1,
        hasMore: pageRes.hasMore,
        loading: false,
        refreshing: false,
        clearError: true,
      );
      return true;
    } on AppFailure catch (e) {
      if (!ref.mounted) return false;
      state = state.copyWith(
        loading: false,
        refreshing: false,
        errorMessage: e.message,
        technicalDetail: e.technicalDetail,
      );
      return false;
    } catch (e) {
      if (!ref.mounted) return false;
      state = state.copyWith(
        loading: false,
        refreshing: false,
        errorMessage: 'Unable to load alerts.',
        technicalDetail: e.toString(),
      );
      return false;
    }
  }

  Future<void> setFilter(AlertFilter next) async {
    if (next == state.filter) return;
    state = state.copyWith(
      filter: next,
      selectedIds: const <int>{},
      loading: true,
    );
    await refresh();
  }

  void toggleGroupedMode() {
    state = state.copyWith(
      groupedMode: !state.groupedMode,
      selectedIds: const <int>{},
    );
  }

  void toggleGroupExpanded(String groupKey) {
    final next = Set<String>.from(state.expandedGroupKeys);
    if (next.contains(groupKey)) {
      next.remove(groupKey);
    } else {
      next.add(groupKey);
    }
    state = state.copyWith(expandedGroupKeys: next);
  }

  void toggleSelection(int alarmId) {
    final next = Set<int>.from(state.selectedIds);
    if (next.contains(alarmId)) {
      next.remove(alarmId);
    } else {
      next.add(alarmId);
    }
    state = state.copyWith(selectedIds: next);
  }

  void clearSelection() {
    state = state.copyWith(selectedIds: const <int>{});
  }

  void selectAllVisible() {
    state = state.copyWith(
      selectedIds: state.visibleItems.map((a) => a.id).toSet(),
    );
  }

  void muteKey(String key) {
    state = state.copyWith(mutedKeys: <String>{...state.mutedKeys, key});
  }

  void unmuteKey(String key) {
    final next = Set<String>.from(state.mutedKeys)..remove(key);
    state = state.copyWith(mutedKeys: next);
  }

  /// Optimistic single-alert ack returning undo snapshot. Never jumps scroll!
  Future<({bool ok, AlertsState? prev, String? error})> ackAlert(int alarmId) async {
    final prev = state;
    final updatedItems = state.items.map((a) {
      if (a.id != alarmId) return a;
      return a.copyWith(isAcknowledged: true, acknowledgedAt: DateTime.now());
    }).toList();

    final wasUnacked = state.items.any((a) => a.id == alarmId && !a.isAcknowledged);
    final nextSummary = AlertSummary(
      critical: state.summary.critical,
      warning: state.summary.warning,
      info: state.summary.info,
      unacked: (state.summary.unacked - (wasUnacked ? 1 : 0)).clamp(0, state.summary.total),
      total: state.summary.total,
    );

    state = state.copyWith(
      items: updatedItems,
      summary: nextSummary,
      selectedIds: Set<int>.from(state.selectedIds)..remove(alarmId),
    );

    try {
      await _repo.ackSingle(alarmId);
      return (ok: true, prev: prev, error: null);
    } on AppFailure catch (e) {
      if (ref.mounted) state = prev;
      return (ok: false, prev: null, error: e.message);
    } catch (_) {
      if (ref.mounted) state = prev;
      return (ok: false, prev: null, error: 'Acknowledge failed.');
    }
  }

  /// Server bulk-ack for grouped Mass LOS OR long-press multi-select.
  Future<({bool ok, BulkAckResult? result, AlertsState? prev, String? error})> ackMany(
    List<int> alarmIds, {
    String? groupKey,
  }) async {
    if (alarmIds.isEmpty) {
      return (ok: false, result: null, prev: null, error: 'No alerts selected.');
    }
    final prev = state;
    final idSet = alarmIds.toSet();

    final updatedItems = state.items.map((a) {
      return idSet.contains(a.id)
          ? a.copyWith(isAcknowledged: true, acknowledgedAt: DateTime.now())
          : a;
    }).toList();
    final updatedGroups = groupKey == null
        ? state.groups
        : state.groups.where((g) => g.groupKey != groupKey).toList();

    state = state.copyWith(
      items: updatedItems,
      groups: updatedGroups,
      selectedIds: const <int>{},
    );

    try {
      final res = await _repo.bulkAck(alarmIds);
      final nextUnacked =
          (prev.summary.unacked - res.ackedCount).clamp(0, prev.summary.total);
      if (ref.mounted) {
        state = state.copyWith(
          summary: AlertSummary(
            critical: prev.summary.critical,
            warning: prev.summary.warning,
            info: prev.summary.info,
            unacked: nextUnacked,
            total: prev.summary.total,
          ),
        );
      }
      return (ok: true, result: res, prev: prev, error: null);
    } on AppFailure catch (e) {
      if (ref.mounted) state = prev;
      return (ok: false, result: null, prev: null, error: e.message);
    } catch (_) {
      if (ref.mounted) state = prev;
      return (ok: false, result: null, prev: null, error: 'Bulk acknowledge failed.');
    }
  }

  void restoreState(AlertsState prev) {
    if (!ref.mounted) return;
    state = prev;
  }
}

final alertsProvider = NotifierProvider<AlertsController, AlertsState>(
  AlertsController.new,
);
