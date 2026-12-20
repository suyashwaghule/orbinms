import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_map_marker_cluster/flutter_map_marker_cluster.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/native/gps_service.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'gis_map_controller.dart';
import 'gis_models.dart';

/// Clustered GIS Fiber Map with Street / Satellite / Dark Vector basemaps,
/// proper OSM attribution, single reused GPS marker + accuracy circle, Nearby list,
/// interactive fiber routes & splice closures, and native `geo:` turn-by-turn launch.
class GisMapPage extends ConsumerStatefulWidget {
  const GisMapPage({super.key, this.enableTileLayer = true});

  /// Disabled inside headless widget tests so tests don't issue network tile HTTP requests.
  final bool enableTileLayer;

  @override
  ConsumerState<GisMapPage> createState() => _GisMapPageState();
}

class _GisMapPageState extends ConsumerState<GisMapPage> {
  final MapController _mapCtrl = MapController();

  void _fitAll(List<GisPin> pins) {
    if (pins.isEmpty) return;
    if (pins.length == 1) {
      _mapCtrl.move(pins.first.point, 15);
      return;
    }
    final bounds = LatLngBounds.fromPoints(pins.map((p) => p.point).toList());
    _mapCtrl.fitCamera(
      CameraFit.bounds(bounds: bounds, padding: const EdgeInsets.all(48)),
    );
  }

  Future<void> _locateMe() async {
    final res = await ref.read(gisMapProvider.notifier).locateTechnician();
    if (!mounted) return;
    if (res is GpsSuccess) {
      _mapCtrl.move(LatLng(res.position.lat, res.position.lng), 15);
      AppSnack.showSuccess(context, 'GPS locked (${res.position.formatAccuracy()})');
    } else if (res is GpsFailure) {
      AppSnack.show(
        context,
        res.message,
        tone: OrbiTone.warn,
        duration: const Duration(seconds: 5),
        actionLabel: res.canOpenAppSettings ? 'Settings' : null,
        onAction: res.canOpenAppSettings
            ? () => unawaited(ref.read(gpsServiceProvider).openAppSettings())
            : null,
      );
    }
  }

  Future<void> _launchDirections(double lat, double lng, String label) async {
    final encoded = Uri.encodeComponent(label);
    final uri = Uri.parse('geo:$lat,$lng?q=$lat,$lng($encoded)');
    if (await canLaunchUrl(uri)) {
      await launchUrl(uri);
    } else if (mounted) {
      AppSnack.showError(context, 'No maps app available for directions.');
    }
  }

  void _openPinSheet(GisPin pin) {
    final text = Theme.of(context).textTheme;
    AppBottomSheet.show<void>(
      context: context,
      title: pin.name,
      subtitle: '${pin.deviceType.toUpperCase()}${pin.site.isNotEmpty ? ' - ${pin.site}' : ''}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: AppSpace.x2,
            children: [
              StatusPill(
                label: pin.status,
                tone: pin.isOnline ? OrbiTone.ok : OrbiTone.err,
              ),
              if (pin.isOlt)
                StatusPill(
                  label: '${pin.onlineOnus}/${pin.onlineOnus + pin.offlineOnus} ONUs',
                  tone: OrbiTone.neutral,
                ),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          MetricStrip(
            items: [
              MetricStripItem(label: 'Latency', value: pin.honestLatency),
              MetricStripItem(label: 'Coords', value: '${pin.lat.toStringAsFixed(3)},${pin.lng.toStringAsFixed(3)}'),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          if (pin.ipAddress.isNotEmpty) CopyableValue(label: 'IP', value: pin.ipAddress),
          CopyableValue(
            label: 'GPS',
            value: '${pin.lat.toStringAsFixed(6)}, ${pin.lng.toStringAsFixed(6)}',
          ),
          const SizedBox(height: AppSpace.x3),
          Text('Tap Open Node for full live telemetry.', style: text.bodySmall),
        ],
      ),
      footer: Row(
        children: [
          Expanded(
            child: AppButton(
              label: 'Directions',
              icon: Icons.directions_rounded,
              variant: AppButtonVariant.secondary,
              onPressed: () => unawaited(_launchDirections(pin.lat, pin.lng, pin.name)),
            ),
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: AppButton(
              label: 'Open Node',
              icon: Icons.open_in_new_rounded,
              onPressed: () {
                Navigator.of(context).pop();
                unawaited(
                  context.push(
                    pin.isOlt
                        ? '${AppRoutes.network}/olt/${pin.id}'
                        : '${AppRoutes.network}/device/${pin.id}',
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }

  void _openJunctionSheet(FiberJunctionPin j) {
    AppBottomSheet.show<void>(
      context: context,
      title: j.name,
      subtitle: j.kind,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: AppSpace.x2,
            children: [
              StatusPill(label: j.status, tone: StatusPill.toneFromStatus(j.status)),
              if (j.splitterRatio.isNotEmpty)
                StatusPill(label: 'Splitter ${j.splitterRatio}', tone: OrbiTone.accent),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          CopyableValue(
            label: 'GPS',
            value: '${j.lat.toStringAsFixed(6)}, ${j.lng.toStringAsFixed(6)}',
          ),
        ],
      ),
      footer: AppButton(
        label: 'Navigate to Closure',
        icon: Icons.directions_rounded,
        expand: true,
        onPressed: () => unawaited(_launchDirections(j.lat, j.lng, j.name)),
      ),
    );
  }

  void _openLayersSheet(GisMapState state) {
    AppBottomSheet.show<void>(
      context: context,
      title: 'Map Layers & Basemap',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Basemap', style: Theme.of(context).textTheme.labelMedium),
          const SizedBox(height: AppSpace.x2),
          Wrap(
            spacing: AppSpace.x2,
            runSpacing: AppSpace.x2,
            children: [
              for (final bm in MapBasemap.values)
                ChoiceChip(
                  label: Text(bm.label),
                  selected: state.basemap == bm,
                  onSelected: (_) {
                    ref.read(gisMapProvider.notifier).setBasemap(bm);
                    Navigator.of(context).pop();
                  },
                ),
            ],
          ),
          const SizedBox(height: AppSpace.x4),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('Fiber Routes (${state.data.routes.length})'),
            value: state.showRoutes,
            onChanged: (_) => ref.read(gisMapProvider.notifier).toggleRoutes(),
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('Splice Closures (${state.data.junctions.length})'),
            value: state.showJunctions,
            onChanged: (_) => ref.read(gisMapProvider.notifier).toggleJunctions(),
          ),
        ],
      ),
    );
  }

  void _openNearbySheet(GisMapState state) {
    final origin = state.techPosition != null
        ? LatLng(state.techPosition!.lat, state.techPosition!.lng)
        : state.center;
    final nearby = state.nearbyFrom(origin);

    AppBottomSheet.show<void>(
      context: context,
      title: 'Nearby Nodes',
      subtitle: state.techPosition != null ? 'Sorted by distance from GPS' : 'Sorted from map center',
      child: nearby.isEmpty
          ? const EmptyState(
              icon: Icons.location_off_outlined,
              title: 'No mapped nodes',
              message: 'Assign GPS coordinates to devices in GIS Map on the web portal.',
            )
          : Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                for (final entry in nearby.take(25))
                  Padding(
                    padding: const EdgeInsets.only(bottom: AppSpace.x2),
                    child: StatusCard(
                      onTap: () {
                        Navigator.of(context).pop();
                        _mapCtrl.move(entry.pin.point, 15.5);
                        _openPinSheet(entry.pin);
                      },
                      padding: const EdgeInsets.all(AppSpace.x3),
                      child: Row(
                        children: [
                          StatusDot(
                            tone: entry.pin.isOnline ? OrbiTone.ok : OrbiTone.err,
                            semanticLabel: entry.pin.status,
                          ),
                          const SizedBox(width: AppSpace.x3),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(entry.pin.name, style: Theme.of(context).textTheme.bodyLarge),
                                Text(entry.pin.deviceType.toUpperCase(), style: Theme.of(context).textTheme.bodySmall),
                              ],
                            ),
                          ),
                          Text(
                            '${entry.km.toStringAsFixed(entry.km < 10 ? 2 : 1)} km',
                            style: AppText.mono(context, size: 12, color: context.orbi.textSecondary),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final state = ref.watch(gisMapProvider);
    final pins = state.filteredPins;

    final deviceMarkers = <Marker>[
      for (final pin in pins)
        Marker(
          point: pin.point,
          width: AppSpace.tapMin,
          height: AppSpace.tapMin,
          child: GestureDetector(
            onTap: () => _openPinSheet(pin),
            child: _MapDevicePin(pin: pin),
          ),
        ),
    ];

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        title: const Text('Fiber Map'),
        actions: [
          IconButton(
            tooltip: 'Nearby nodes',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: const Icon(Icons.near_me_outlined),
            onPressed: () => _openNearbySheet(state),
          ),
          IconButton(
            tooltip: 'Fit all nodes',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: const Icon(Icons.fit_screen_rounded),
            onPressed: () => _fitAll(pins),
          ),
          IconButton(
            tooltip: 'Map layers',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: const Icon(Icons.layers_outlined),
            onPressed: () => _openLayersSheet(state),
          ),
        ],
      ),
      body: Stack(
        children: [
          FlutterMap(
            mapController: _mapCtrl,
            options: MapOptions(
              initialCenter: state.center,
              initialZoom: state.zoom,
              onPositionChanged: (camera, _) {
                ref.read(gisMapProvider.notifier).updateCamera(camera.center, camera.zoom);
              },
            ),
            children: [
              if (widget.enableTileLayer)
                TileLayer(
                  urlTemplate: state.basemap.urlTemplate,
                  subdomains: state.basemap.subdomains,
                  userAgentPackageName: 'online.shyamsundarwaghule.orbinms_mobile',
                ),
              if (state.showRoutes && state.data.routes.isNotEmpty)
                PolylineLayer(
                  polylines: <Polyline>[
                    for (final route in state.data.routes)
                      Polyline(
                        points: route.points,
                        color: route.isOutage ? c.err : c.accentFill,
                        strokeWidth: route.isOutage ? 4.5 : 3.0,
                      ),
                  ],
                ),
              if (state.showJunctions && state.data.junctions.isNotEmpty)
                MarkerLayer(
                  markers: <Marker>[
                    for (final j in state.data.junctions)
                      Marker(
                        point: j.point,
                        width: 40,
                        height: 40,
                        child: GestureDetector(
                          onTap: () => _openJunctionSheet(j),
                          child: Container(
                            decoration: BoxDecoration(
                              color: c.bgSurface,
                              borderRadius: AppRadius.smAll,
                              border: Border.all(color: c.info, width: 2),
                            ),
                            child: Icon(Icons.call_split_rounded, size: 16, color: c.infoText),
                          ),
                        ),
                      ),
                  ],
                ),
              if (deviceMarkers.isNotEmpty)
                MarkerClusterLayerWidget(
                  options: MarkerClusterLayerOptions(
                    maxClusterRadius: 44,
                    size: const Size(42, 42),
                    markers: deviceMarkers,
                    builder: (ctx, markers) => Container(
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: c.accentFill,
                        shape: BoxShape.circle,
                        border: Border.all(color: Colors.white, width: 2),
                      ),
                      child: Text(
                        markers.length.toString(),
                        style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 13),
                      ),
                    ),
                  ),
                ),
              // Single reused technician GPS marker + accuracy radius circle
              if (state.techPosition != null) ...[
                CircleLayer(
                  circles: <CircleMarker>[
                    CircleMarker(
                      point: LatLng(state.techPosition!.lat, state.techPosition!.lng),
                      radius: state.techPosition!.accuracyMeters.clamp(10, 500),
                      useRadiusInMeter: true,
                      color: c.info.withValues(alpha: 0.16),
                      borderColor: c.info,
                      borderStrokeWidth: 1.5,
                    ),
                  ],
                ),
                MarkerLayer(
                  markers: <Marker>[
                    Marker(
                      point: LatLng(state.techPosition!.lat, state.techPosition!.lng),
                      width: 22,
                      height: 22,
                      child: Container(
                        decoration: BoxDecoration(
                          color: c.info,
                          shape: BoxShape.circle,
                          border: Border.all(color: Colors.white, width: 3),
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ],
          ),

          // Top filter strip
          Positioned(
            top: AppSpace.x2,
            left: AppSpace.x3,
            right: AppSpace.x3,
            child: AppFilterChips<String>(
              selected: state.statusFilter,
              onSelected: (s) => ref.read(gisMapProvider.notifier).setStatusFilter(s),
              items: <AppChipItem<String>>[
                AppChipItem<String>(value: '', label: 'All', count: state.data.pins.length),
                AppChipItem<String>(
                  value: 'ONLINE',
                  label: 'Online',
                  count: state.data.pins.where((p) => p.isOnline).length,
                ),
                AppChipItem<String>(
                  value: 'OFFLINE',
                  label: 'Offline',
                  count: state.data.pins.where((p) => !p.isOnline).length,
                ),
              ],
            ),
          ),

          // Proper OSM ODbL / Esri attribution badge
          Positioned(
            left: AppSpace.x2,
            bottom: AppSpace.x2,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
              decoration: BoxDecoration(
                color: c.bgSurface.withValues(alpha: 0.88),
                borderRadius: AppRadius.smAll,
                border: Border.all(color: c.border),
              ),
              child: Text(
                state.basemap.attribution,
                style: Theme.of(context).textTheme.bodySmall?.copyWith(color: c.textSecondary),
              ),
            ),
          ),

          // Copy center coordinates / GPS locator button
          Positioned(
            right: AppSpace.x3,
            bottom: AppSpace.x4,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                FloatingActionButton.small(
                  heroTag: 'gis_copy_coords',
                  tooltip: 'Copy map center GPS',
                  backgroundColor: c.bgSurface,
                  foregroundColor: c.textPrimary,
                  onPressed: () async {
                    final coords = '${state.center.latitude.toStringAsFixed(6)}, ${state.center.longitude.toStringAsFixed(6)}';
                    await Clipboard.setData(ClipboardData(text: coords));
                    if (context.mounted) AppSnack.showSuccess(context, 'Copied $coords');
                  },
                  child: const Icon(Icons.copy_rounded, size: 18),
                ),
                const SizedBox(height: AppSpace.x2),
                FloatingActionButton(
                  heroTag: 'gis_locate_me',
                  tooltip: 'Locate me',
                  backgroundColor: c.accentFill,
                  foregroundColor: c.onAccentFill,
                  onPressed: state.locating ? null : () => unawaited(_locateMe()),
                  child: state.locating
                      ? const SizedBox(
                          width: 22,
                          height: 22,
                          child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                        )
                      : const Icon(Icons.my_location_rounded),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _MapDevicePin extends StatelessWidget {
  const _MapDevicePin({required this.pin});
  final GisPin pin;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final fill = pin.isOnline ? c.ok : c.err;
    return Center(
      child: Container(
        width: 34,
        height: 34,
        decoration: BoxDecoration(
          color: c.bgSurface,
          shape: pin.isOlt ? BoxShape.rectangle : BoxShape.circle,
          borderRadius: pin.isOlt ? AppRadius.smAll : null,
          border: Border.all(color: fill, width: 2.5),
          boxShadow: pin.isOnline
              ? null
              : <BoxShadow>[
                  BoxShadow(color: c.err.withValues(alpha: 0.45), blurRadius: 8, spreadRadius: 2),
                ],
        ),
        child: Icon(
          pin.isOlt ? Icons.router_rounded : Icons.dns_outlined,
          size: 16,
          color: fill,
        ),
      ),
    );
  }
}
