import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';

/// Single canonical GPS coordinate model used across the entire app
/// (eliminates mismatched pos.coords vs pos.latitude bugs permanently).
class GpsPosition {
  const GpsPosition({
    required this.lat,
    required this.lng,
    required this.accuracyMeters,
    required this.capturedAt,
  });

  final double lat;
  final double lng;
  final double accuracyMeters;
  final DateTime capturedAt;

  bool get isAccurateForSplice => accuracyMeters <= 20;

  String formatLatLng({int decimals = 5}) =>
      '${lat.toStringAsFixed(decimals)}, ${lng.toStringAsFixed(decimals)}';

  String formatAccuracy() =>
      accuracyMeters < 1000
          ? '+/-${accuracyMeters.round()}m'
          : '+/-${(accuracyMeters / 1000).toStringAsFixed(1)}km';
}

enum GpsErrorKind {
  serviceDisabled,
  permissionDenied,
  permissionDeniedForever,
  timeout,
  unavailable,
}

sealed class GpsResult {
  const GpsResult();
}

final class GpsSuccess extends GpsResult {
  const GpsSuccess(this.position);
  final GpsPosition position;
}

final class GpsFailure extends GpsResult {
  const GpsFailure({
    required this.kind,
    required this.message,
  });

  final GpsErrorKind kind;
  final String message;

  bool get canOpenAppSettings => kind == GpsErrorKind.permissionDeniedForever;
  bool get canOpenLocationSettings => kind == GpsErrorKind.serviceDisabled;
}

class GpsService {
  const GpsService();

  Future<GpsResult> getCurrentPosition({
    Duration timeout = const Duration(seconds: 12),
    bool highAccuracy = true,
  }) async {
    try {
      final serviceEnabled = await Geolocator.isLocationServiceEnabled();
      if (!serviceEnabled) {
        return const GpsFailure(
          kind: GpsErrorKind.serviceDisabled,
          message: 'Location services are turned off. Enable GPS to find nearby nodes.',
        );
      }

      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
        if (permission == LocationPermission.denied) {
          return const GpsFailure(
            kind: GpsErrorKind.permissionDenied,
            message: 'Location permission is required to show your field position.',
          );
        }
      }

      if (permission == LocationPermission.deniedForever) {
        return const GpsFailure(
          kind: GpsErrorKind.permissionDeniedForever,
          message: 'Location permission is permanently denied. Enable it in App Settings.',
        );
      }

      final pos = await Geolocator.getCurrentPosition(
        locationSettings: LocationSettings(
          accuracy: highAccuracy ? LocationAccuracy.high : LocationAccuracy.medium,
          timeLimit: timeout,
        ),
      );

      return GpsSuccess(
        GpsPosition(
          lat: pos.latitude,
          lng: pos.longitude,
          accuracyMeters: pos.accuracy,
          capturedAt: pos.timestamp,
        ),
      );
    } on TimeoutException {
      return const GpsFailure(
        kind: GpsErrorKind.timeout,
        message: 'GPS fix timed out. Move to clearer sky view and retry.',
      );
    } catch (_) {
      return const GpsFailure(
        kind: GpsErrorKind.unavailable,
        message: 'Unable to determine current location right now.',
      );
    }
  }

  Future<bool> openAppSettings() => Geolocator.openAppSettings();
  Future<bool> openLocationSettings() => Geolocator.openLocationSettings();
}

final gpsServiceProvider = Provider<GpsService>((ref) => const GpsService());
