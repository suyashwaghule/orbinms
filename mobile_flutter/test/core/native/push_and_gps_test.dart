import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/native/gps_service.dart';
import 'package:orbinms_mobile/core/native/push_service.dart';
import 'package:orbinms_mobile/core/native/shortcuts_service.dart';
import 'package:orbinms_mobile/core/router/app_router.dart';

void main() {
  test('OrbiPushChannels maps severities accurately', () {
    expect(OrbiPushChannels.forSeverity('CRITICAL'), OrbiPushChannels.critical);
    expect(OrbiPushChannels.forSeverity('los'), OrbiPushChannels.critical);
    expect(OrbiPushChannels.forSeverity('WARNING'), OrbiPushChannels.warning);
    expect(OrbiPushChannels.forSeverity('RESOLVED'), OrbiPushChannels.recovery);
    expect(OrbiPushChannels.forSeverity('maintenance'), OrbiPushChannels.maintenance);
    expect(OrbiPushChannels.forSeverity('something_else'), OrbiPushChannels.info);
  });

  test('DeepLinkTarget parses FCM data, JSON strings, and inline ack actions', () {
    final ack = DeepLinkTarget.fromJsonString(
      '{"alert_id":"42","severity":"CRITICAL"}',
      actionId: 'ack',
    );
    expect(ack, isNotNull);
    expect(ack!.route, AppRoutes.alerts);
    expect(ack.entityType, 'alert');
    expect(ack.entityId, '42');
    expect(ack.action, 'ack');

    final onu = DeepLinkTarget.fromData(<String, Object?>{'onu_id': '99'});
    expect(onu, isNotNull);
    expect(onu!.entityType, 'onu');
    expect(onu.entityId, '99');
  });

  test('AppShortcutIds resolves all 4 dynamic launcher shortcuts', () {
    expect(AppShortcutIds.targetFor(AppShortcutIds.criticalAlerts)?.route, AppRoutes.alerts);
    expect(AppShortcutIds.targetFor(AppShortcutIds.scanQr)?.action, 'open_qr');
    expect(AppShortcutIds.targetFor(AppShortcutIds.oltFleet)?.route, AppRoutes.network);
    expect(AppShortcutIds.targetFor(AppShortcutIds.map)?.route, AppRoutes.map);
  });

  test('GpsPosition formats coordinates and accuracy cleanly', () {
    final pos = GpsPosition(
      lat: 19.07601,
      lng: 72.87772,
      accuracyMeters: 8.4,
      capturedAt: DateTime.utc(2026, 12, 20),
    );
    expect(pos.isAccurateForSplice, isTrue);
    expect(pos.formatLatLng(), '19.07601, 72.87772');
    expect(pos.formatAccuracy(), '+/-8m');
  });
}
