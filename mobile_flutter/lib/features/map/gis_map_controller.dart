import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:latlong2/latlong.dart';

import '../../core/errors/app_failure.dart';
import '../../core/native/gps_service.dart';
import 'gis_models.dart';
import 'gis_repository.dart';

class GisMapState {
  const GisMapState({
    this.data = const GisMapData(),
    this.basemap = MapBasemap.dark,
    this.statusFilter = '',
    this.showRoutes = true,
    this.showJunctions = true,
    this.center = const LatLng(19.0760, 72.8777),
    this.zoom = 12.0,
    this.techPosition,
    this.locating = false,
    this.loading = true,
    this.errorMessage,
  });

  final GisMapData data;
  final MapBasemap basemap;
  final String statusFilter; // '', ONLINE, OFFLINE
  final bool showRoutes;
  final bool showJunctions;
  final LatLng center;
  final double zoom;
  final GpsPosition? techPosition;
  final bool locating;
  final bool loading;
  final String? errorMessage;

  List<GisPin> get filteredPins {
    if (statusFilter.isEmpty) return data.pins;
    if (statusFilter == 'OFFLINE') return data.pins.where((p) => !p.isOnline).toList();
    return data.pins.where((p) => p.isOnline).toList();
  }

  List<({GisPin pin, double km})> nearbyFrom(LatLng origin) {
    final list = filteredPins
        .map((p) => (pin: p, km: haversineKm(origin, p.point)))
        .toList();
    list.sort((a, b) => a.km.compareTo(b.km));
    return list;
  }

  GisMapState copyWith({
    GisMapData? data,
    MapBasemap? basemap,
    String? statusFilter,
    bool? showRoutes,
    bool? showJunctions,
    LatLng? center,
    double? zoom,
    GpsPosition? techPosition,
    bool? locating,
    bool? loading,
    String? errorMessage,
    bool clearError = false,
  }) =>
      GisMapState(
        data: data ?? this.data,
        basemap: basemap ?? this.basemap,
        statusFilter: statusFilter ?? this.statusFilter,
        showRoutes: showRoutes ?? this.showRoutes,
        showJunctions: showJunctions ?? this.showJunctions,
        center: center ?? this.center,
        zoom: zoom ?? this.zoom,
        techPosition: techPosition ?? this.techPosition,
        locating: locating ?? this.locating,
        loading: loading ?? this.loading,
        errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      );
}

/// Preserves map camera (center/zoom), basemap, and active layers across navigation.
class GisMapController extends Notifier<GisMapState> {
  GisRepository get _repo => ref.read(gisRepositoryProvider);

  @override
  GisMapState build() {
    Future<void>.microtask(_bootstrap);
    return const GisMapState();
  }

  Future<void> _bootstrap() async {
    final cached = await _repo.readCached();
    if (cached != null && ref.mounted) {
      state = state.copyWith(data: cached, loading: false);
    }
    await refresh();
  }

  Future<void> refresh() async {
    state = state.copyWith(loading: state.data.pins.isEmpty, clearError: true);
    try {
      final live = await _repo.fetchAll();
      if (!ref.mounted) return;
      final firstCenter = (state.data.pins.isEmpty && live.pins.isNotEmpty)
          ? live.pins.first.point
          : state.center;
      state = state.copyWith(
        data: live,
        center: firstCenter,
        loading: false,
        clearError: true,
      );
    } on AppFailure catch (e) {
      if (!ref.mounted) return;
      state = state.copyWith(loading: false, errorMessage: e.message);
    } catch (_) {
      if (!ref.mounted) return;
      state = state.copyWith(loading: false, errorMessage: 'Unable to load GIS data.');
    }
  }

  void setBasemap(MapBasemap basemap) => state = state.copyWith(basemap: basemap);
  void setStatusFilter(String status) => state = state.copyWith(statusFilter: status);
  void toggleRoutes() => state = state.copyWith(showRoutes: !state.showRoutes);
  void toggleJunctions() => state = state.copyWith(showJunctions: !state.showJunctions);
  void updateCamera(LatLng center, double zoom) =>
      state = state.copyWith(center: center, zoom: zoom);

  Future<GpsResult> locateTechnician() async {
    state = state.copyWith(locating: true);
    final res = await ref.read(gpsServiceProvider).getCurrentPosition();
    if (!ref.mounted) return res;
    if (res is GpsSuccess) {
      state = state.copyWith(
        locating: false,
        techPosition: res.position,
        center: LatLng(res.position.lat, res.position.lng),
      );
    } else {
      state = state.copyWith(locating: false);
    }
    return res;
  }
}

final gisMapProvider = NotifierProvider<GisMapController, GisMapState>(
  GisMapController.new,
);
