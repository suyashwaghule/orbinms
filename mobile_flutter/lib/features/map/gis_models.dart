import 'dart:convert';
import 'dart:math' as math;

import 'package:latlong2/latlong.dart';

import '../../core/utils/formatters.dart';

enum MapBasemap {
  street(
    label: 'Street',
    urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: 'OpenStreetMap contributors (ODbL)',
  ),
  satellite(
    label: 'Satellite',
    urlTemplate: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Tiles: Esri, Maxar, Earthstar Geographics',
  ),
  dark(
    label: 'Dark Vector',
    urlTemplate: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    attribution: 'OpenStreetMap contributors, CARTO',
    subdomains: <String>['a', 'b', 'c', 'd'],
  );

  const MapBasemap({
    required this.label,
    required this.urlTemplate,
    required this.attribution,
    this.subdomains = const <String>[],
  });

  final String label;
  final String urlTemplate;
  final String attribution;
  final List<String> subdomains;
}

class GisPin {
  const GisPin({
    required this.id,
    required this.name,
    required this.ipAddress,
    required this.deviceType,
    required this.status,
    required this.lat,
    required this.lng,
    this.site = '',
    this.latencyMs,
    this.onlineOnus = 0,
    this.offlineOnus = 0,
  });

  final int id;
  final String name;
  final String ipAddress;
  final String deviceType;
  final String status;
  final double lat;
  final double lng;
  final String site;
  final double? latencyMs;
  final int onlineOnus;
  final int offlineOnus;

  LatLng get point => LatLng(lat, lng);
  bool get isOnline => status == 'ONLINE' || status == 'UP';
  bool get isOlt => deviceType.toLowerCase().contains('olt');
  String get honestLatency => Formatters.latencyMs(
        (latencyMs != null && latencyMs! > 0) ? latencyMs : null,
        isOnline: isOnline,
      );

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'name': name,
        'ip_address': ipAddress,
        'device_type': deviceType,
        'status': status,
        'latitude': lat,
        'longitude': lng,
        'site': site,
        'last_response_time_ms': latencyMs,
        'online_onus': onlineOnus,
        'offline_onus': offlineOnus,
      };

  static GisPin? fromJson(Map<String, Object?> map) {
    final lat = _toDouble(map['latitude'] ?? map['lat']);
    final lng = _toDouble(map['longitude'] ?? map['lng']);
    if (lat == null || lng == null || lat.abs() > 90 || lng.abs() > 180) return null;
    return GisPin(
      id: _toInt(map['id']),
      name: (map['name'] ?? 'Node').toString(),
      ipAddress: (map['ip_address'] ?? '').toString(),
      deviceType: (map['device_type'] ?? 'olt').toString().toLowerCase(),
      status: (map['status'] ?? 'UNKNOWN').toString().toUpperCase(),
      lat: lat,
      lng: lng,
      site: (map['site'] ?? map['location'] ?? '').toString(),
      latencyMs: _toPosDouble(map['last_response_time_ms'] ?? map['latency_ms']),
      onlineOnus: _toInt(map['online_onus']),
      offlineOnus: _toInt(map['offline_onus']),
    );
  }
}

class FiberRouteLine {
  const FiberRouteLine({
    required this.id,
    required this.name,
    required this.cableId,
    required this.status,
    required this.coreCount,
    required this.lengthKm,
    required this.points,
  });

  final int id;
  final String name;
  final String cableId;
  final String status;
  final int coreCount;
  final double lengthKm;
  final List<LatLng> points;

  bool get isOutage => status.contains('CUT') || status.contains('DOWN') || status.contains('OUTAGE');

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'name': name,
        'cable_id': cableId,
        'status': status,
        'core_count': coreCount,
        'length_km': lengthKm,
        'coordinates': points.map((p) => <double>[p.latitude, p.longitude]).toList(),
      };

  static FiberRouteLine? fromJson(Map<String, Object?> map) {
    final pts = _parsePoints(map['coordinates'] ?? map['path'] ?? map['geojson']);
    if (pts.length < 2) return null;
    return FiberRouteLine(
      id: _toInt(map['id']),
      name: (map['name'] ?? 'Fiber Route').toString(),
      cableId: (map['cable_id'] ?? '').toString(),
      status: (map['status'] ?? 'ACTIVE').toString().toUpperCase(),
      coreCount: _toInt(map['core_count'] ?? map['cores']),
      lengthKm: _toDouble(map['length_km']) ?? 0,
      points: pts,
    );
  }

  static List<LatLng> _parsePoints(Object? raw) {
    Object? val = raw;
    if (val is String && val.trim().startsWith('[')) {
      try {
        val = jsonDecode(val);
      } catch (_) {
        return const <LatLng>[];
      }
    }
    if (val is Map<Object?, Object?> && val['coordinates'] != null) {
      val = val['coordinates'];
    }
    if (val is! List<Object?>) return const <LatLng>[];
    final out = <LatLng>[];
    for (final item in val) {
      if (item is List<Object?> && item.length >= 2) {
        final a = _toDouble(item[0]);
        final b = _toDouble(item[1]);
        if (a != null && b != null) {
          // Handle [lat, lng] vs GeoJSON [lng, lat] gracefully when obvious.
          final isSwapped = a.abs() > 90 && b.abs() <= 90;
          final lat = isSwapped ? b : a;
          final lng = isSwapped ? a : b;
          if (lat.abs() <= 90 && lng.abs() <= 180) out.add(LatLng(lat, lng));
        }
      } else if (item is Map<Object?, Object?>) {
        final lat = _toDouble(item['lat'] ?? item['latitude']);
        final lng = _toDouble(item['lng'] ?? item['longitude'] ?? item['lon']);
        if (lat != null && lng != null) out.add(LatLng(lat, lng));
      }
    }
    return out;
  }
}

class FiberJunctionPin {
  const FiberJunctionPin({
    required this.id,
    required this.name,
    required this.kind,
    required this.splitterRatio,
    required this.status,
    required this.lat,
    required this.lng,
  });

  final int id;
  final String name;
  final String kind;
  final String splitterRatio;
  final String status;
  final double lat;
  final double lng;

  LatLng get point => LatLng(lat, lng);

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'name': name,
        'junction_type': kind,
        'splitter_ratio': splitterRatio,
        'status': status,
        'latitude': lat,
        'longitude': lng,
      };

  static FiberJunctionPin? fromJson(Map<String, Object?> map) {
    final lat = _toDouble(map['latitude'] ?? map['lat']);
    final lng = _toDouble(map['longitude'] ?? map['lng']);
    if (lat == null || lng == null) return null;
    return FiberJunctionPin(
      id: _toInt(map['id']),
      name: (map['name'] ?? 'Closure').toString(),
      kind: (map['junction_type'] ?? map['type'] ?? 'Closure').toString(),
      splitterRatio: (map['splitter_ratio'] ?? '').toString(),
      status: (map['status'] ?? 'ACTIVE').toString().toUpperCase(),
      lat: lat,
      lng: lng,
    );
  }
}

class GisMapData {
  const GisMapData({
    this.pins = const <GisPin>[],
    this.routes = const <FiberRouteLine>[],
    this.junctions = const <FiberJunctionPin>[],
  });

  final List<GisPin> pins;
  final List<FiberRouteLine> routes;
  final List<FiberJunctionPin> junctions;

  Map<String, Object?> toJson() => <String, Object?>{
        'pins': pins.map((p) => p.toJson()).toList(),
        'routes': routes.map((r) => r.toJson()).toList(),
        'junctions': junctions.map((j) => j.toJson()).toList(),
      };

  static GisMapData fromJson(Map<String, Object?> map) {
    final pRaw = map['pins'];
    final rRaw = map['routes'];
    final jRaw = map['junctions'];
    return GisMapData(
      pins: <GisPin>[
        if (pRaw is List<Object?>)
          for (final item in pRaw)
            if (item is Map<Object?, Object?>)
              ?GisPin.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
      ],
      routes: <FiberRouteLine>[
        if (rRaw is List<Object?>)
          for (final item in rRaw)
            if (item is Map<Object?, Object?>)
              ?FiberRouteLine.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
      ],
      junctions: <FiberJunctionPin>[
        if (jRaw is List<Object?>)
          for (final item in jRaw)
            if (item is Map<Object?, Object?>)
              ?FiberJunctionPin.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
      ],
    );
  }
}

/// Exact Haversine distance in kilometers for sorting Nearby Devices.
double haversineKm(LatLng a, LatLng b) {
  const earthRadiusKm = 6371.0;
  final dLat = _degToRad(b.latitude - a.latitude);
  final dLng = _degToRad(b.longitude - a.longitude);
  final lat1 = _degToRad(a.latitude);
  final lat2 = _degToRad(b.latitude);
  final h = math.sin(dLat / 2) * math.sin(dLat / 2) +
      math.cos(lat1) * math.cos(lat2) * math.sin(dLng / 2) * math.sin(dLng / 2);
  return 2 * earthRadiusKm * math.asin(math.sqrt(h.clamp(0.0, 1.0)));
}

double _degToRad(double deg) => deg * (math.pi / 180.0);

int _toInt(Object? raw) {
  if (raw is int) return raw;
  if (raw is num) return raw.toInt();
  return int.tryParse(raw?.toString() ?? '') ?? 0;
}

double? _toDouble(Object? raw) {
  if (raw == null) return null;
  if (raw is num) return raw.isFinite ? raw.toDouble() : null;
  final p = double.tryParse(raw.toString());
  return (p != null && p.isFinite) ? p : null;
}

double? _toPosDouble(Object? raw) {
  final v = _toDouble(raw);
  return (v != null && v > 0) ? v : null;
}
