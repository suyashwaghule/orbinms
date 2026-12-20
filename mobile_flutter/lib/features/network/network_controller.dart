import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/errors/app_failure.dart';
import 'network_models.dart';
import 'network_repository.dart';

class NetworkState {
  const NetworkState({
    this.filter = const FleetFilter(),
    this.density = FleetDensity.standard,
    this.devices = const <FleetDevice>[],
    this.circuits = const <LeasedLineItem>[],
    this.facets = const FleetFacets(),
    this.totalDevices = 0,
    this.page = 1,
    this.hasMore = false,
    this.loading = true,
    this.loadingMore = false,
    this.pingingCircuits = false,
    this.errorMessage,
    this.technicalDetail,
  });

  final FleetFilter filter;
  final FleetDensity density;
  final List<FleetDevice> devices;
  final List<LeasedLineItem> circuits;
  final FleetFacets facets;
  final int totalDevices;
  final int page;
  final bool hasMore;
  final bool loading;
  final bool loadingMore;
  final bool pingingCircuits;
  final String? errorMessage;
  final String? technicalDetail;

  int get oltTotalOnus => devices.fold<int>(0, (s, d) => s + d.totalOnus);
  int get oltOnlineOnus => devices.fold<int>(0, (s, d) => s + d.onlineOnus);
  int get oltLosOnus => devices.fold<int>(0, (s, d) => s + d.offlineOnus);

  NetworkState copyWith({
    FleetFilter? filter,
    FleetDensity? density,
    List<FleetDevice>? devices,
    List<LeasedLineItem>? circuits,
    FleetFacets? facets,
    int? totalDevices,
    int? page,
    bool? hasMore,
    bool? loading,
    bool? loadingMore,
    bool? pingingCircuits,
    String? errorMessage,
    String? technicalDetail,
    bool clearError = false,
  }) {
    return NetworkState(
      filter: filter ?? this.filter,
      density: density ?? this.density,
      devices: devices ?? this.devices,
      circuits: circuits ?? this.circuits,
      facets: facets ?? this.facets,
      totalDevices: totalDevices ?? this.totalDevices,
      page: page ?? this.page,
      hasMore: hasMore ?? this.hasMore,
      loading: loading ?? this.loading,
      loadingMore: loadingMore ?? this.loadingMore,
      pingingCircuits: pingingCircuits ?? this.pingingCircuits,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      technicalDetail: clearError ? null : (technicalDetail ?? this.technicalDetail),
    );
  }
}

class NetworkController extends Notifier<NetworkState> {
  static const String _kDensityPref = 'orbi_fleet_density_v4';
  NetworkRepository get _repo => ref.read(networkRepositoryProvider);
  CancelToken? _cancelToken;

  @override
  NetworkState build() {
    ref.onDispose(() => _cancelToken?.cancel('Network tab disposed'));
    Future<void>.microtask(_bootstrap);
    return const NetworkState();
  }

  Future<void> _bootstrap() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final saved = prefs.getString(_kDensityPref);
      if (saved == FleetDensity.compact.name && ref.mounted) {
        state = state.copyWith(density: FleetDensity.compact);
      }
    } catch (_) {}
    await refresh();
  }

  Future<void> toggleDensity() async {
    final next = state.density == FleetDensity.standard
        ? FleetDensity.compact
        : FleetDensity.standard;
    state = state.copyWith(density: next);
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_kDensityPref, next.name);
    } catch (_) {}
  }

  Future<void> updateFilter(FleetFilter nextFilter) async {
    if (nextFilter.segment == state.filter.segment &&
        nextFilter.status == state.filter.status &&
        nextFilter.vendor == state.filter.vendor &&
        nextFilter.site == state.filter.site &&
        nextFilter.hasAlerts == state.filter.hasAlerts &&
        nextFilter.sort == state.filter.sort &&
        nextFilter.query == state.filter.query) {
      return;
    }
    state = state.copyWith(
      filter: nextFilter,
      loading: true,
      clearError: true,
    );
    await refresh();
  }

  Future<bool> refresh() async {
    _cancelToken?.cancel('Superseded fleet refresh');
    final token = CancelToken();
    _cancelToken = token;

    state = state.copyWith(loading: true, clearError: true);

    try {
      if (state.filter.segment == FleetSegment.circuits) {
        final circuits = await _repo.fetchCircuits();
        if (!ref.mounted || token.isCancelled) return true;
        state = state.copyWith(
          circuits: circuits,
          loading: false,
          loadingMore: false,
          clearError: true,
        );
        return true;
      }

      final res = await _repo.fetchDevices(
        filter: state.filter,
        page: 1,
        perPage: 40,
        cancelToken: token,
      );
      if (!ref.mounted || token.isCancelled) return true;
      state = state.copyWith(
        devices: res.items,
        facets: res.facets,
        totalDevices: res.total,
        page: 1,
        hasMore: res.hasMore,
        loading: false,
        loadingMore: false,
        clearError: true,
      );
      return true;
    } on CancelledFailure {
      return false;
    } on AppFailure catch (e) {
      if (!ref.mounted || token.isCancelled) return false;
      state = state.copyWith(
        loading: false,
        loadingMore: false,
        errorMessage: e.message,
        technicalDetail: e.technicalDetail,
      );
      return false;
    } catch (e) {
      if (!ref.mounted || token.isCancelled) return false;
      state = state.copyWith(
        loading: false,
        loadingMore: false,
        errorMessage: 'Unable to load network inventory.',
        technicalDetail: e.toString(),
      );
      return false;
    }
  }

  /// Infinite scroll loader with strict ID deduplication.
  Future<void> loadMore() async {
    if (state.loading ||
        state.loadingMore ||
        !state.hasMore ||
        state.filter.segment == FleetSegment.circuits) {
      return;
    }
    state = state.copyWith(loadingMore: true);
    try {
      final nextPage = state.page + 1;
      final res = await _repo.fetchDevices(
        filter: state.filter,
        page: nextPage,
        perPage: 40,
      );
      if (!ref.mounted) return;
      final existingIds = state.devices.map((d) => d.id).toSet();
      final merged = <FleetDevice>[
        ...state.devices,
        ...res.items.where((d) => existingIds.add(d.id)),
      ];
      state = state.copyWith(
        devices: merged,
        page: nextPage,
        totalDevices: res.total,
        hasMore: res.hasMore,
        loadingMore: false,
      );
    } catch (_) {
      if (ref.mounted) state = state.copyWith(loadingMore: false);
    }
  }

  Future<({bool ok, String message})> pingAllCircuits() async {
    state = state.copyWith(pingingCircuits: true);
    try {
      final res = await _repo.pingAllCircuits();
      await refresh();
      if (ref.mounted) state = state.copyWith(pingingCircuits: false);
      return (
        ok: true,
        message: 'Pinged ${res.total}: ${res.online} online, ${res.offline} offline.',
      );
    } catch (e) {
      if (ref.mounted) state = state.copyWith(pingingCircuits: false);
      return (ok: false, message: 'Ping All failed.');
    }
  }
}

final networkProvider = NotifierProvider<NetworkController, NetworkState>(
  NetworkController.new,
);
