import 'dart:math' as math;

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:orbinms_mobile/core/theme/app_tokens.dart';

double _channel(int c) {
  final s = c / 255.0;
  return s <= 0.03928 ? s / 12.92 : math.pow((s + 0.055) / 1.055, 2.4).toDouble();
}

double _luminance(Color color) {
  final r = _channel((color.r * 255.0).round());
  final g = _channel((color.g * 255.0).round());
  final b = _channel((color.b * 255.0).round());
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

double _contrastRatio(Color fg, Color bg) {
  final effectiveFg = fg.a < 1.0 ? Color.alphaBlend(fg, bg) : fg;
  final l1 = _luminance(effectiveFg);
  final l2 = _luminance(bg);
  final light = math.max(l1, l2);
  final dark = math.min(l1, l2);
  return (light + 0.05) / (dark + 0.05);
}

void main() {
  final themes = <String, OrbiColors>{
    'dark': OrbiColors.dark,
    'light': OrbiColors.light,
    'amoled': OrbiColors.amoled,
    'sunlight': OrbiColors.sunlight,
  };

  for (final entry in themes.entries) {
    final name = entry.key;
    final c = entry.value;

    test('$name theme passes WCAG 2.1 AA (>= 4.5:1) across all text/surface pairs', () {
      void expectAa(String label, Color fg, Color bg, {double min = 4.5}) {
        final ratio = _contrastRatio(fg, bg);
        expect(
          ratio,
          greaterThanOrEqualTo(min),
          reason: '[$name] $label contrast=${ratio.toStringAsFixed(2)}:1 (< $min:1)',
        );
      }

      // Primary / secondary / muted text across all neutral surfaces
      expectAa('textPrimary on canvas', c.textPrimary, c.bgCanvas);
      expectAa('textPrimary on surface', c.textPrimary, c.bgSurface);
      expectAa('textSecondary on surface', c.textSecondary, c.bgSurface);
      expectAa('textSecondary on subtle', c.textSecondary, c.bgSubtle);
      expectAa('textMuted on canvas', c.textMuted, c.bgCanvas);
      expectAa('textMuted on surface', c.textMuted, c.bgSurface);
      expectAa('textMuted on subtle', c.textMuted, c.bgSubtle);
      expectAa('textMuted on elevated', c.textMuted, c.bgElevated);
      expectAa('textMuted on input', c.textMuted, c.bgInput);

      // Brand accent button & text-on-soft
      expectAa('onAccentFill on accentFill', c.onAccentFill, c.accentFill);
      expectAa('accentText on surface', c.accentText, c.bgSurface);
      expectAa('accentText on accentSoft/surface', c.accentText, Color.alphaBlend(c.accentSoft, c.bgSurface));

      // Semantic pill pairs (text-on-soft blended over surface)
      expectAa('okText on okSoft/surface', c.okText, Color.alphaBlend(c.okSoft, c.bgSurface));
      expectAa('warnText on warnSoft/surface', c.warnText, Color.alphaBlend(c.warnSoft, c.bgSurface));
      expectAa('errText on errSoft/surface', c.errText, Color.alphaBlend(c.errSoft, c.bgSurface));
      expectAa('infoText on infoSoft/surface', c.infoText, Color.alphaBlend(c.infoSoft, c.bgSurface));

      // Category tile icon contrast
      expectAa('catFg on catBg', c.catFg, c.catBg);
    });
  }
}
