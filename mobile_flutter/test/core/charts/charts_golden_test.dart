import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:orbinms_mobile/core/charts/charts.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/core/theme/app_tokens.dart';

Widget _buildShowcase(ThemeData theme) {
  final t0 = DateTime.utc(2026, 12, 20, 8, 0);
  final opticalRx = <ChartPoint>[
    ChartPoint(timestamp: t0, value: -20.2),
    ChartPoint(timestamp: t0.add(const Duration(hours: 1)), value: -20.8),
    ChartPoint(timestamp: t0.add(const Duration(hours: 2)), value: -21.4),
    ChartPoint(timestamp: t0.add(const Duration(hours: 3)), value: null),
    ChartPoint(timestamp: t0.add(const Duration(hours: 4)), value: null),
    ChartPoint(timestamp: t0.add(const Duration(hours: 5)), value: -24.6),
    ChartPoint(timestamp: t0.add(const Duration(hours: 6)), value: -27.4),
    ChartPoint(timestamp: t0.add(const Duration(hours: 7)), value: -22.1),
  ];
  final oltRx = <ChartPoint>[
    for (var i = 0; i < opticalRx.length; i++)
      ChartPoint(
        timestamp: opticalRx[i].timestamp,
        value: opticalRx[i].value != null ? opticalRx[i].value! - 1.1 : null,
      ),
  ];
  final opticalTx = <ChartPoint>[
    for (var i = 0; i < opticalRx.length; i++)
      ChartPoint(timestamp: opticalRx[i].timestamp, value: 2.3),
  ];

  final sevBuckets = <SeverityBucket>[
    const SeverityBucket(label: '00h', critical: 0, warning: 1, info: 2),
    const SeverityBucket(label: '04h', critical: 2, warning: 2, info: 1),
    const SeverityBucket(label: '08h', critical: 0, warning: 0, info: 0),
    const SeverityBucket(label: '12h', critical: 4, warning: 3, info: 2),
    const SeverityBucket(label: '16h', critical: 1, warning: 2, info: 0),
    const SeverityBucket(label: '20h', critical: 0, warning: 1, info: 1),
  ];

  const ponPorts = <PonOpticalRange>[
    PonOpticalRange(ponName: 'PON 0/1', minRxDbm: -24.5, avgRxDbm: -20.2, maxRxDbm: -16.8, txDbm: 4.1, onuCount: 38),
    PonOpticalRange(ponName: 'PON 0/2', minRxDbm: -28.4, avgRxDbm: -24.8, maxRxDbm: -19.0, txDbm: 3.9, onuCount: 51),
    PonOpticalRange(ponName: 'PON 0/3', minRxDbm: null, avgRxDbm: null, maxRxDbm: null, txDbm: null, onuCount: 0),
  ];

  final cpuSeries = <ChartPoint>[
    ChartPoint(timestamp: t0, value: 28, minValue: 22, maxValue: 34),
    ChartPoint(timestamp: t0.add(const Duration(hours: 1)), value: 42, minValue: 31, maxValue: 55),
    ChartPoint(timestamp: t0.add(const Duration(hours: 2)), value: 36, minValue: 28, maxValue: 48),
    ChartPoint(timestamp: t0.add(const Duration(hours: 3)), value: null),
    ChartPoint(timestamp: t0.add(const Duration(hours: 4)), value: 64, minValue: 50, maxValue: 74),
  ];

  final usage = <UsageBucket>[
    const UsageBucket(label: 'Mon', downGb: 42, upGb: 8),
    const UsageBucket(label: 'Tue', downGb: 55, upGb: 11),
    const UsageBucket(label: 'Wed', downGb: 39, upGb: 9),
    const UsageBucket(label: 'Thu', downGb: 61, upGb: 14),
    const UsageBucket(label: 'Fri', downGb: 24, upGb: 5, isPartial: true),
  ];

  return MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: theme,
    home: Scaffold(
      body: Padding(
        padding: const EdgeInsets.all(AppSpace.x4),
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const GponSignalBar(rxDbm: -22.4, ponAvgDbm: -20.1, label: 'ONU Rx'),
              const SizedBox(height: AppSpace.x4),
              const MetricLinearBar(label: 'CPU Temp', value: 48, max: 70, unit: 'C', warnThreshold: 55, critThreshold: 65),
              const SizedBox(height: AppSpace.x4),
              OpticalTrendChart(
                rxSeries: opticalRx,
                oltRxSeries: oltRx,
                txSeries: opticalTx,
                enableHaptics: false,
              ),
              const SizedBox(height: AppSpace.x4),
              SeverityStackedBarChart(buckets: sevBuckets),
              const SizedBox(height: AppSpace.x4),
              const PonRangeLollipopChart(ports: ponPorts),
              const SizedBox(height: AppSpace.x4),
              MetricAreaChart(series: cpuSeries, unit: '%', isPercent: true, enableHaptics: false),
              const SizedBox(height: AppSpace.x4),
              UsageStackedBarChart(buckets: usage),
            ],
          ),
        ),
      ),
    ),
  );
}

void main() {
  testWidgets('Charts golden - Dark theme', (tester) async {
    tester.view.physicalSize = const Size(412, 1380);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(_buildShowcase(AppTheme.dark()));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    await expectLater(
      find.byType(MaterialApp),
      matchesGoldenFile('goldens/charts_dark.png'),
    );
  });

  testWidgets('Charts golden - Light theme', (tester) async {
    tester.view.physicalSize = const Size(412, 1380);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(_buildShowcase(AppTheme.light()));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    await expectLater(
      find.byType(MaterialApp),
      matchesGoldenFile('goldens/charts_light.png'),
    );
  });

  testWidgets('Charts handle empty, single-point, all-zero, and interactive toggles cleanly', (tester) async {
    final t0 = DateTime.utc(2026, 12, 20, 12, 0);
    int? tappedBar;

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.dark(),
        home: Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: Column(
              children: [
                // Missing reading (no DDM)
                const GponSignalBar(rxDbm: null, label: 'OLT Rx'),
                // Single point optical series
                OpticalTrendChart(
                  rxSeries: <ChartPoint>[ChartPoint(timestamp: t0, value: -19.5)],
                  txSeries: <ChartPoint>[ChartPoint(timestamp: t0, value: 2.1)],
                  enableHaptics: false,
                ),
                // All-zero severity bars
                SeverityStackedBarChart(
                  buckets: const <SeverityBucket>[
                    SeverityBucket(label: '00h', critical: 0, warning: 0, info: 0),
                    SeverityBucket(label: '12h', critical: 0, warning: 0, info: 0),
                  ],
                  onBarTap: (idx) => tappedBar = idx,
                ),
                // Scrollable usage (>14 buckets)
                UsageStackedBarChart(
                  buckets: List<UsageBucket>.generate(
                    18,
                    (i) => UsageBucket(label: 'D${i + 1}', downGb: i.toDouble(), upGb: 1),
                  ),
                ),
                // Empty states
                const PonRangeLollipopChart(ports: <PonOpticalRange>[]),
                const MetricAreaChart(series: <ChartPoint>[], unit: 'ms'),
                const UsageStackedBarChart(buckets: <UsageBucket>[]),
              ],
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('No PON optical data available'), findsOneWidget);
    expect(find.text('No metric samples available'), findsOneWidget);
    expect(find.text('No usage records available'), findsOneWidget);

    // Toggle Tx pill on OpticalTrendChart
    await tester.tap(find.text('Tx'));
    await tester.pumpAndSettle();
    expect(find.text('2.10 dBm'), findsOneWidget);

    // Tap severity bar
    await tester.tap(find.byType(SeverityStackedBarChart));
    await tester.pumpAndSettle();
    expect(tappedBar, isNotNull);
    expect(tester.takeException(), isNull);
  });
}
