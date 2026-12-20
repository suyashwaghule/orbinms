import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app_tokens.dart';

/// Strict 6-step typography scale (12sp hard floor, bundled Inter + JetBrains Mono).
abstract final class AppText {
  static const String sansFamily = 'Inter';
  static const String monoFamily = 'JetBrainsMono';

  static TextStyle mono(
    BuildContext context, {
    double size = 13,
    FontWeight weight = FontWeight.w500,
    Color? color,
  }) {
    final c = context.orbi;
    return TextStyle(
      fontFamily: monoFamily,
      fontSize: size < 12 ? 12 : size,
      fontWeight: weight,
      color: color ?? c.textPrimary,
      fontFeatures: const [FontFeature.tabularFigures()],
    );
  }

  static TextStyle tabular(TextStyle base) {
    return base.copyWith(fontFeatures: const [FontFeature.tabularFigures()]);
  }

  static TextTheme buildTextTheme(OrbiColors c) {
    return TextTheme(
      // 32sp Hero numeric readout (RX dBm, active outage count)
      displaySmall: TextStyle(
        fontFamily: sansFamily,
        fontSize: 32,
        height: 1.15,
        fontWeight: FontWeight.w700,
        letterSpacing: -0.6,
        color: c.textPrimary,
        fontFeatures: const [FontFeature.tabularFigures()],
      ),
      // 22sp Screen title / KPI figure
      headlineSmall: TextStyle(
        fontFamily: sansFamily,
        fontSize: 22,
        height: 1.22,
        fontWeight: FontWeight.w700,
        letterSpacing: -0.35,
        color: c.textPrimary,
        fontFeatures: const [FontFeature.tabularFigures()],
      ),
      // 17sp Card header / Topbar title
      titleMedium: TextStyle(
        fontFamily: sansFamily,
        fontSize: 17,
        height: 1.28,
        fontWeight: FontWeight.w600,
        letterSpacing: -0.15,
        color: c.textPrimary,
      ),
      // 15sp Primary body / list row title
      bodyLarge: TextStyle(
        fontFamily: sansFamily,
        fontSize: 15,
        height: 1.45,
        fontWeight: FontWeight.w500,
        color: c.textPrimary,
      ),
      // 13sp Secondary metadata / descriptions
      bodyMedium: TextStyle(
        fontFamily: sansFamily,
        fontSize: 13,
        height: 1.45,
        fontWeight: FontWeight.w400,
        color: c.textSecondary,
      ),
      // 13sp Button & tab labels
      labelLarge: TextStyle(
        fontFamily: sansFamily,
        fontSize: 14,
        height: 1.2,
        fontWeight: FontWeight.w600,
        color: c.textPrimary,
      ),
      // 12sp HARD FLOOR — chips, pills, captions, axis ticks
      labelMedium: TextStyle(
        fontFamily: sansFamily,
        fontSize: 12,
        height: 1.25,
        fontWeight: FontWeight.w600,
        color: c.textMuted,
      ),
      bodySmall: TextStyle(
        fontFamily: sansFamily,
        fontSize: 12,
        height: 1.35,
        fontWeight: FontWeight.w400,
        color: c.textMuted,
      ),
    );
  }
}

abstract final class AppTheme {
  static ThemeData fromColors(OrbiColors c) {
    final brightness = c.isDark ? Brightness.dark : Brightness.light;
    final colorScheme = ColorScheme(
      brightness: brightness,
      primary: c.accentFill,
      onPrimary: c.onAccentFill,
      primaryContainer: c.accentSoft,
      onPrimaryContainer: c.accentText,
      secondary: c.info,
      onSecondary: c.isDark ? const Color(0xFF0B0D12) : Colors.white,
      secondaryContainer: c.infoSoft,
      onSecondaryContainer: c.infoText,
      error: c.err,
      onError: c.isDark ? const Color(0xFF0B0D12) : Colors.white,
      errorContainer: c.errSoft,
      onErrorContainer: c.errText,
      surface: c.bgSurface,
      onSurface: c.textPrimary,
      onSurfaceVariant: c.textMuted,
      outline: c.border,
      outlineVariant: c.borderStrong,
      surfaceContainerLowest: c.bgCanvas,
      surfaceContainerLow: c.bgSurface,
      surfaceContainer: c.bgSubtle,
      surfaceContainerHigh: c.bgElevated,
      surfaceContainerHighest: c.bgElevated,
    );

    final textTheme = AppText.buildTextTheme(c);

    return ThemeData(
      useMaterial3: true,
      brightness: brightness,
      fontFamily: AppText.sansFamily,
      colorScheme: colorScheme,
      scaffoldBackgroundColor: c.bgCanvas,
      textTheme: textTheme,
      extensions: [c],
      dividerColor: c.border,
      dividerTheme: DividerThemeData(color: c.border, thickness: 1, space: 1),
      appBarTheme: AppBarTheme(
        backgroundColor: c.bgCanvas,
        foregroundColor: c.textPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
        systemOverlayStyle: c.isDark
            ? SystemUiOverlayStyle.light.copyWith(
                statusBarColor: Colors.transparent,
                systemNavigationBarColor: c.bgSurface,
                systemNavigationBarIconBrightness: Brightness.light,
              )
            : SystemUiOverlayStyle.dark.copyWith(
                statusBarColor: Colors.transparent,
                systemNavigationBarColor: c.bgSurface,
                systemNavigationBarIconBrightness: Brightness.dark,
              ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        height: AppSpace.bottomnavH,
        backgroundColor: c.bgSurface,
        surfaceTintColor: Colors.transparent,
        indicatorColor: c.accentSoft,
        elevation: 0,
        labelTextStyle: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return TextStyle(
            fontFamily: AppText.sansFamily,
            fontSize: 12,
            fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
            color: selected ? c.accentText : c.textMuted,
          );
        }),
        iconTheme: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return IconThemeData(
            size: 22,
            color: selected ? c.accentText : c.textMuted,
          );
        }),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: c.bgInput,
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
        hintStyle: textTheme.bodyLarge?.copyWith(
          color: c.textMuted,
          fontWeight: FontWeight.w400,
        ),
        border: OutlineInputBorder(
          borderRadius: AppRadius.mdAll,
          borderSide: BorderSide(color: c.border, width: c.highContrast ? 1.5 : 1),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: AppRadius.mdAll,
          borderSide: BorderSide(color: c.border, width: c.highContrast ? 1.5 : 1),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: AppRadius.mdAll,
          borderSide: BorderSide(color: c.accentText, width: 2),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: AppRadius.mdAll,
          borderSide: BorderSide(color: c.err, width: 1.5),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: c.bgElevated,
        contentTextStyle: textTheme.bodyMedium?.copyWith(color: c.textPrimary),
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.mdAll,
          side: BorderSide(color: c.borderStrong),
        ),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: c.bgSurface,
        shape: RoundedRectangleBorder(borderRadius: AppRadius.lgAll),
      ),
      splashFactory: InkSparkle.splashFactory,
    );
  }

  static ThemeData dark() => fromColors(OrbiColors.dark);
  static ThemeData light() => fromColors(OrbiColors.light);
  static ThemeData amoled() => fromColors(OrbiColors.amoled);
  static ThemeData sunlight() => fromColors(OrbiColors.sunlight);
}

class ThemePresetController extends Notifier<AppThemePreset> {
  static const String _prefKey = 'orbi_theme_preset_v4';

  @override
  AppThemePreset build() {
    _load();
    return AppThemePreset.dark;
  }

  Future<void> _load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final saved = prefs.getString(_prefKey);
      if (saved != null) {
        final parsed = AppThemePreset.values.firstWhere(
          (e) => e.name == saved,
          orElse: () => AppThemePreset.dark,
        );
        state = parsed;
      }
    } catch (_) {
      // Safe fallback in unit tests without SharedPreferences channel.
    }
  }

  Future<void> setPreset(AppThemePreset preset) async {
    state = preset;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_prefKey, preset.name);
    } catch (_) {
      // Best-effort persistence.
    }
  }
}

final themePresetProvider = NotifierProvider<ThemePresetController, AppThemePreset>(
  ThemePresetController.new,
);
