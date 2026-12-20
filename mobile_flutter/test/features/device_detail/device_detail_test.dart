import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/device_detail/device_detail_models.dart';
import 'package:orbinms_mobile/features/device_detail/device_detail_page.dart';
import 'package:orbinms_mobile/features/device_detail/device_detail_repository.dart';

class _MockDeviceDetailRepo extends Mock implements DeviceDetailRepository {}

void main() {
  test('DeviceCategoryKind resolves all major categories from metadata', () {
    expect(DeviceCategoryKind.fromRaw(category: 'OLT', deviceType: '', vendor: ''), DeviceCategoryKind.olt);
    expect(DeviceCategoryKind.fromRaw(category: 'switch', deviceType: '', vendor: ''), DeviceCategoryKind.switchDevice);
    expect(DeviceCategoryKind.fromRaw(category: '', deviceType: 'router', vendor: 'MikroTik'), DeviceCategoryKind.mikrotik);
    expect(DeviceCategoryKind.fromRaw(category: 'firewall', deviceType: '', vendor: ''), DeviceCategoryKind.firewall);
    expect(DeviceCategoryKind.fromRaw(category: 'ups', deviceType: '', vendor: ''), DeviceCategoryKind.ups);
    expect(DeviceCategoryKind.fromRaw(category: 'wireless', deviceType: '', vendor: ''), DeviceCategoryKind.wireless);
    expect(DeviceCategoryKind.fromRaw(category: 'server', deviceType: '', vendor: ''), DeviceCategoryKind.server);
  });

  test('byteWeightedDiskPct computes exact weighted percentage', () {
    // 100GB volume 100% full + 900GB volume 0% full = 10% total (NOT 50%!)
    const vols = <ServerVolume>[
      ServerVolume(mount: '/boot', usedBytes: 100, totalBytes: 100),
      ServerVolume(mount: '/data', usedBytes: 0, totalBytes: 900),
    ];
    expect(byteWeightedDiskPct(vols), closeTo(10.0, 0.01));
  });

  testWidgets('DeviceDetailPage renders Switch faceplate hero and 4 tabs', (tester) async {
    final repo = _MockDeviceDetailRepo();
    when(() => repo.fetchDetail(22)).thenAnswer(
      (_) async => const DeviceDetailPayload(
        device: DeviceProfile(
          id: 22,
          name: 'Core-SW-01',
          ipAddress: '10.0.2.22',
          categoryKind: DeviceCategoryKind.switchDevice,
          vendor: 'Cisco',
          model: 'C9200',
          serialNumber: 'SN22',
          site: 'HQ',
          status: 'ONLINE',
          latencyMs: 2.1,
          writePrivilegeEnabled: true,
        ),
        interfaces: <DeviceInterface>[
          DeviceInterface(
            id: 1,
            ifIndex: 1,
            name: 'Gi1/0/1',
            speedMbps: 1000,
            adminStatus: 'UP',
            operStatus: 'UP',
            rxBytesSec: 12500000,
            txBytesSec: 5000000,
            rxErrors: 0,
            txErrors: 0,
          ),
          DeviceInterface(
            id: 2,
            ifIndex: 2,
            name: 'Gi1/0/2',
            speedMbps: 1000,
            adminStatus: 'DOWN',
            operStatus: 'DOWN',
            rxBytesSec: 0,
            txBytesSec: 0,
            rxErrors: 0,
            txErrors: 0,
          ),
        ],
        alarms: <DeviceAlarmItem>[],
        downtime: <DeviceDowntimeItem>[],
      ),
    );
    when(() => repo.fetchAuditLogs(22)).thenAnswer((_) async => const <RwAuditEntry>[]);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [deviceDetailRepositoryProvider.overrideWithValue(repo)],
        child: MaterialApp(theme: AppTheme.dark(), home: const DeviceDetailPage(deviceId: 22)),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Switch Faceplate'), findsOneWidget);
    expect(find.text('Overview'), findsOneWidget);
    expect(find.text('Ports'), findsOneWidget);
    expect(find.text('Alarms'), findsOneWidget);
    expect(find.text('Audit'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
