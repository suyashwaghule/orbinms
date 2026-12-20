import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:orbinms_mobile/core/theme/app_theme.dart';
import 'package:orbinms_mobile/core/widgets/component_gallery_page.dart';
import 'package:orbinms_mobile/core/widgets/widgets.dart';

void main() {
  testWidgets('AppButton enforces >= 48x48dp minimum touch target', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.dark(),
        home: Scaffold(
          body: Center(
            child: AppButton(label: 'Ack', onPressed: () {}),
          ),
        ),
      ),
    );
    final size = tester.getSize(find.byType(AppButton));
    expect(size.height, greaterThanOrEqualTo(48));
    expect(size.width, greaterThanOrEqualTo(48));
  });

  testWidgets('ErrorState expands technical details and fires Retry', (tester) async {
    var retried = false;
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(),
        home: Scaffold(
          body: ErrorState(
            message: 'Cannot reach OLT.',
            technicalDetail: 'HTTP 502',
            requestId: 'req_42',
            onRetry: () => retried = true,
          ),
        ),
      ),
    );

    expect(find.text('HTTP 502\nRequest ID: req_42'), findsNothing);
    await tester.tap(find.text('Show details'));
    await tester.pumpAndSettle();
    expect(find.text('HTTP 502\nRequest ID: req_42'), findsOneWidget);

    await tester.tap(find.text('Retry'));
    expect(retried, isTrue);
  });

  testWidgets('ComponentGalleryPage renders without overflow on 360x740, 412x915, 768x1024 at 1.5x text scale', (tester) async {
    final viewports = <Size>[
      const Size(360, 740),
      const Size(412, 915),
      const Size(768, 1024),
    ];

    for (final vp in viewports) {
      tester.view.physicalSize = vp;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          child: MediaQuery(
            data: MediaQueryData(
              size: vp,
              textScaler: const TextScaler.linear(1.5),
              disableAnimations: true,
            ),
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const ComponentGalleryPage(),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(tester.takeException(), isNull, reason: 'Overflow/error at $vp @ 1.5x');
    }
  });
}
