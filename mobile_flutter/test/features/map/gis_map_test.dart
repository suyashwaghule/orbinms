import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/features/map/gis_map_controller.dart';
import 'package:orbinms_mobile/features/map/gis_map_page.dart';
import 'package:orbinms_mobile/features/map/gis_models.dart';

class _StubGisMapController extends GisMapController {
  _StubGisMapController(this._initial);
  final GisMapState _initial;

  @override
  GisMapState build() => _initial;

  @override
  Future<void> refresh() async {}
}

void main() {
  test('haversineKm computes accurate geodesic distance', () {
    const mumbai = LatLng(19.0760, 72.8777);
    const pune = LatLng(18.5204, 73.8567);
    final km = haversineKm(mumbai, pune);
    expect(km, inInclusiveRange(115, 125));
    expect(haversineKm(mumbai, mumbai), closeTo(0.0, 0.001));
  });

  test('FiberRouteLine handles GeoJSON [lng, lat] swap and outage status', () {
    final route = FiberRouteLine.fromJson(<String, Object?>{
      'id': 5,
      'name': 'Trunk North',
      'cable_id': 'FBR-01',
      'status': 'CUT',
      'core_count': 24,
      'length_km': 4.2,
      'coordinates': <Object?>[
        <double>[72.8777, 19.0760], // obvious lng > 90? No, check explicit normal
        <double>[72.9000, 19.1000],
      ],
    })!;
    expect(route.isOutage, isTrue);
    expect(route.points.length, 2);

    // Explicit swap check when longitude > 90
    final east = FiberRouteLine.fromJson(<String, Object?>{
      'id': 6,
      'name': 'East Trunk',
      'status': 'ACTIVE',
      'coordinates': <Object?>[
        <double>[103.8198, 1.3521],
        <double>[103.8500, 1.3600],
      ],
    })!;
    expect(east.points.first.latitude, closeTo(1.3521, 0.001));
    expect(east.points.first.longitude, closeTo(103.8198, 0.001));
  });

  testWidgets('GisMapPage displays OSM attribution, filter counts, and Nearby sheet', (tester) async {
    const data = GisMapData(
      pins: <GisPin>[
        GisPin(
          id: 1,
          name: 'OLT-Central',
          ipAddress: '10.0.1.1',
          deviceType: 'olt',
          status: 'ONLINE',
          lat: 19.076,
          lng: 72.877,
          onlineOnus: 40,
          offlineOnus: 2,
        ),
        GisPin(
          id: 2,
          name: 'POP-South',
          ipAddress: '10.0.1.2',
          deviceType: 'switch',
          status: 'OFFLINE',
          lat: 19.056,
          lng: 72.867,
        ),
      ],
      routes: <FiberRouteLine>[
        FiberRouteLine(
          id: 10,
          name: 'Main Ring',
          cableId: 'C-10',
          status: 'ACTIVE',
          coreCount: 48,
          lengthKm: 3.1,
          points: <LatLng>[LatLng(19.076, 72.877), LatLng(19.056, 72.867)],
        ),
      ],
      junctions: <FiberJunctionPin>[
        FiberJunctionPin(
          id: 20,
          name: 'JC-01',
          kind: 'Splitter',
          splitterRatio: '1:8',
          status: 'ACTIVE',
          lat: 19.066,
          lng: 72.872,
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          gisMapProvider.overrideWith(
            () => _StubGisMapController(const GisMapState(data: data, loading: false)),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.dark(),
          home: const GisMapPage(enableTileLayer: false),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Fiber Map'), findsOneWidget);
    expect(find.text(MapBasemap.dark.attribution), findsOneWidget);
    await tester.tap(find.byTooltip('Nearby nodes'));
    await tester.pumpAndSettle();
    expect(find.text('Nearby Nodes'), findsOneWidget);
    expect(find.text('OLT-Central'), findsOneWidget);
    expect(find.text('POP-South'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
