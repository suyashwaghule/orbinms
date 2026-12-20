import 'package:material_ui/material_ui.dart';

/// Strict 4pt spatial scale, 4-step radius scale, motion constants, and touch floor.
abstract final class AppSpace {
  static const double x1 = 4;
  static const double x2 = 8;
  static const double x3 = 12;
  static const double x4 = 16;
  static const double x5 = 20;
  static const double x6 = 24;
  static const double x8 = 32;
  static const double x10 = 40;

  static const double tapMin = 48;
  static const double topbarH = 56;
  static const double bottomnavH = 68;
  static const double maxContentW = 680;
}

abstract final class AppRadius {
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 24;
  static const double full = 9999;

  static final BorderRadius smAll = BorderRadius.circular(sm);
  static final BorderRadius mdAll = BorderRadius.circular(md);
  static final BorderRadius lgAll = BorderRadius.circular(lg);
  static const BorderRadius sheetTop = BorderRadius.vertical(top: Radius.circular(xl));
  static final BorderRadius pill = BorderRadius.circular(full);
}

abstract final class AppMotion {
  static const Duration fast = Duration(milliseconds: 120);
  static const Duration med = Duration(milliseconds: 220);
  static const Duration slow = Duration(milliseconds: 340);
  static const Curve standard = Curves.easeOutCubic;
}

enum AppThemePreset {
  dark,
  light,
  amoled,
  sunlight,
  system,
}

/// Complete semantic color palette attached as a ThemeExtension.
/// Guarantees separate fill vs legible text-on-soft pairs verified >= 4.5:1 WCAG AA.
@immutable
class OrbiColors extends ThemeExtension<OrbiColors> {
  const OrbiColors({
    required this.isDark,
    required this.highContrast,
    required this.bgCanvas,
    required this.bgSurface,
    required this.bgSubtle,
    required this.bgElevated,
    required this.bgInput,
    required this.border,
    required this.borderStrong,
    required this.textPrimary,
    required this.textSecondary,
    required this.textMuted,
    required this.accentFill,
    required this.onAccentFill,
    required this.accentText,
    required this.accentSoft,
    required this.accentBorder,
    required this.ok,
    required this.okText,
    required this.okSoft,
    required this.okBorder,
    required this.warn,
    required this.warnText,
    required this.warnSoft,
    required this.warnBorder,
    required this.err,
    required this.errText,
    required this.errSoft,
    required this.errBorder,
    required this.info,
    required this.infoText,
    required this.infoSoft,
    required this.infoBorder,
    required this.catBg,
    required this.catFg,
    required this.skelBase,
    required this.skelHighlight,
    required this.scrim,
  });

  final bool isDark;
  final bool highContrast;

  final Color bgCanvas;
  final Color bgSurface;
  final Color bgSubtle;
  final Color bgElevated;
  final Color bgInput;

  final Color border;
  final Color borderStrong;

  final Color textPrimary;
  final Color textSecondary;
  final Color textMuted;

  final Color accentFill;
  final Color onAccentFill;
  final Color accentText;
  final Color accentSoft;
  final Color accentBorder;

  final Color ok;
  final Color okText;
  final Color okSoft;
  final Color okBorder;

  final Color warn;
  final Color warnText;
  final Color warnSoft;
  final Color warnBorder;

  final Color err;
  final Color errText;
  final Color errSoft;
  final Color errBorder;

  final Color info;
  final Color infoText;
  final Color infoSoft;
  final Color infoBorder;

  // Neutral category icon tile so healthy Firewalls never look like errors.
  final Color catBg;
  final Color catFg;

  final Color skelBase;
  final Color skelHighlight;
  final Color scrim;

  static const OrbiColors dark = OrbiColors(
    isDark: true,
    highContrast: false,
    bgCanvas: Color(0xFF0B0D12),
    bgSurface: Color(0xFF13161D),
    bgSubtle: Color(0xFF1B1F29),
    bgElevated: Color(0xFF232836),
    bgInput: Color(0xFF171B24),
    border: Color(0xFF252B3B),
    borderStrong: Color(0xFF374056),
    textPrimary: Color(0xFFF1F5F9),
    textSecondary: Color(0xFFB4BED0),
    textMuted: Color(0xFF8B96AB),
    accentFill: Color(0xFF7039E5),
    onAccentFill: Color(0xFFFFFFFF),
    accentText: Color(0xFFB79CFF),
    accentSoft: Color(0x2E7039E5),
    accentBorder: Color(0x59B79CFF),
    ok: Color(0xFF34D399),
    okText: Color(0xFF6EE7B7),
    okSoft: Color(0x2434D399),
    okBorder: Color(0x5234D399),
    warn: Color(0xFFFBBF24),
    warnText: Color(0xFFFCD34D),
    warnSoft: Color(0x24FBBF24),
    warnBorder: Color(0x57FBBF24),
    err: Color(0xFFF87171),
    errText: Color(0xFFFCA5A5),
    errSoft: Color(0x29F87171),
    errBorder: Color(0x61F87171),
    info: Color(0xFF38BDF8),
    infoText: Color(0xFF7DD3FC),
    infoSoft: Color(0x2438BDF8),
    infoBorder: Color(0x5238BDF8),
    catBg: Color(0xFF1E2432),
    catFg: Color(0xFFCBD5E1),
    skelBase: Color(0xFF1B1F29),
    skelHighlight: Color(0xFF2A3142),
    scrim: Color(0xAD030509),
  );

  static const OrbiColors light = OrbiColors(
    isDark: false,
    highContrast: false,
    bgCanvas: Color(0xFFF4F5F8),
    bgSurface: Color(0xFFFFFFFF),
    bgSubtle: Color(0xFFEBEDF2),
    bgElevated: Color(0xFFFFFFFF),
    bgInput: Color(0xFFF0F2F6),
    border: Color(0xFFDDE2EC),
    borderStrong: Color(0xFFC2CAD8),
    textPrimary: Color(0xFF0F172A),
    textSecondary: Color(0xFF334155),
    textMuted: Color(0xFF526074),
    accentFill: Color(0xFF6327CF),
    onAccentFill: Color(0xFFFFFFFF),
    accentText: Color(0xFF5B21B6),
    accentSoft: Color(0x1A6327CF),
    accentBorder: Color(0x476327CF),
    ok: Color(0xFF047857),
    okText: Color(0xFF065F46),
    okSoft: Color(0x1A047857),
    okBorder: Color(0x47047857),
    warn: Color(0xFFB45309),
    warnText: Color(0xFF92400E),
    warnSoft: Color(0x1CB45309),
    warnBorder: Color(0x4DB45309),
    err: Color(0xFFB91C1C),
    errText: Color(0xFF991B1B),
    errSoft: Color(0x1AB91C1C),
    errBorder: Color(0x47B91C1C),
    info: Color(0xFF0369A1),
    infoText: Color(0xFF075985),
    infoSoft: Color(0x1A0369A1),
    infoBorder: Color(0x470369A1),
    catBg: Color(0xFFEBEDF2),
    catFg: Color(0xFF334155),
    skelBase: Color(0xFFE7EAF0),
    skelHighlight: Color(0xFFF5F7FA),
    scrim: Color(0x6B0F172A),
  );

  static const OrbiColors amoled = OrbiColors(
    isDark: true,
    highContrast: false,
    bgCanvas: Color(0xFF000000),
    bgSurface: Color(0xFF0A0C10),
    bgSubtle: Color(0xFF141820),
    bgElevated: Color(0xFF1C212C),
    bgInput: Color(0xFF11141B),
    border: Color(0xFF202634),
    borderStrong: Color(0xFF343D52),
    textPrimary: Color(0xFFF8FAFC),
    textSecondary: Color(0xFFB8C2D4),
    textMuted: Color(0xFF94A0B5),
    accentFill: Color(0xFF7039E5),
    onAccentFill: Color(0xFFFFFFFF),
    accentText: Color(0xFFC4AEFF),
    accentSoft: Color(0x2E7039E5),
    accentBorder: Color(0x66C4AEFF),
    ok: Color(0xFF34D399),
    okText: Color(0xFF6EE7B7),
    okSoft: Color(0x2434D399),
    okBorder: Color(0x5734D399),
    warn: Color(0xFFFBBF24),
    warnText: Color(0xFFFCD34D),
    warnSoft: Color(0x24FBBF24),
    warnBorder: Color(0x5CFBBF24),
    err: Color(0xFFF87171),
    errText: Color(0xFFFCA5A5),
    errSoft: Color(0x29F87171),
    errBorder: Color(0x66F87171),
    info: Color(0xFF38BDF8),
    infoText: Color(0xFF7DD3FC),
    infoSoft: Color(0x2438BDF8),
    infoBorder: Color(0x5738BDF8),
    catBg: Color(0xFF171C26),
    catFg: Color(0xFFD1DAE8),
    skelBase: Color(0xFF12151C),
    skelHighlight: Color(0xFF222836),
    scrim: Color(0xCC000000),
  );

  static const OrbiColors sunlight = OrbiColors(
    isDark: false,
    highContrast: true,
    bgCanvas: Color(0xFFFFFFFF),
    bgSurface: Color(0xFFFFFFFF),
    bgSubtle: Color(0xFFEFF2F6),
    bgElevated: Color(0xFFFFFFFF),
    bgInput: Color(0xFFF5F7FA),
    border: Color(0xFF6B7280),
    borderStrong: Color(0xFF111827),
    textPrimary: Color(0xFF000000),
    textSecondary: Color(0xFF111827),
    textMuted: Color(0xFF374151),
    accentFill: Color(0xFF4C1D95),
    onAccentFill: Color(0xFFFFFFFF),
    accentText: Color(0xFF3B0764),
    accentSoft: Color(0x1F4C1D95),
    accentBorder: Color(0xFF4C1D95),
    ok: Color(0xFF065F46),
    okText: Color(0xFF064E3B),
    okSoft: Color(0x1F065F46),
    okBorder: Color(0xFF065F46),
    warn: Color(0xFF92400E),
    warnText: Color(0xFF78350F),
    warnSoft: Color(0x22B45309),
    warnBorder: Color(0xFF92400E),
    err: Color(0xFF991B1B),
    errText: Color(0xFF7F1D1D),
    errSoft: Color(0x1F991B1B),
    errBorder: Color(0xFF991B1B),
    info: Color(0xFF075985),
    infoText: Color(0xFF0C4A6E),
    infoSoft: Color(0x1F075985),
    infoBorder: Color(0xFF075985),
    catBg: Color(0xFFE5E7EB),
    catFg: Color(0xFF111827),
    skelBase: Color(0xFFDCDFE6),
    skelHighlight: Color(0xFFF3F4F6),
    scrim: Color(0x99000000),
  );

  @override
  OrbiColors copyWith({
    bool? isDark,
    bool? highContrast,
    Color? bgCanvas,
    Color? bgSurface,
    Color? bgSubtle,
    Color? bgElevated,
    Color? bgInput,
    Color? border,
    Color? borderStrong,
    Color? textPrimary,
    Color? textSecondary,
    Color? textMuted,
    Color? accentFill,
    Color? onAccentFill,
    Color? accentText,
    Color? accentSoft,
    Color? accentBorder,
    Color? ok,
    Color? okText,
    Color? okSoft,
    Color? okBorder,
    Color? warn,
    Color? warnText,
    Color? warnSoft,
    Color? warnBorder,
    Color? err,
    Color? errText,
    Color? errSoft,
    Color? errBorder,
    Color? info,
    Color? infoText,
    Color? infoSoft,
    Color? infoBorder,
    Color? catBg,
    Color? catFg,
    Color? skelBase,
    Color? skelHighlight,
    Color? scrim,
  }) =>
      OrbiColors(
        isDark: isDark ?? this.isDark,
        highContrast: highContrast ?? this.highContrast,
        bgCanvas: bgCanvas ?? this.bgCanvas,
        bgSurface: bgSurface ?? this.bgSurface,
        bgSubtle: bgSubtle ?? this.bgSubtle,
        bgElevated: bgElevated ?? this.bgElevated,
        bgInput: bgInput ?? this.bgInput,
        border: border ?? this.border,
        borderStrong: borderStrong ?? this.borderStrong,
        textPrimary: textPrimary ?? this.textPrimary,
        textSecondary: textSecondary ?? this.textSecondary,
        textMuted: textMuted ?? this.textMuted,
        accentFill: accentFill ?? this.accentFill,
        onAccentFill: onAccentFill ?? this.onAccentFill,
        accentText: accentText ?? this.accentText,
        accentSoft: accentSoft ?? this.accentSoft,
        accentBorder: accentBorder ?? this.accentBorder,
        ok: ok ?? this.ok,
        okText: okText ?? this.okText,
        okSoft: okSoft ?? this.okSoft,
        okBorder: okBorder ?? this.okBorder,
        warn: warn ?? this.warn,
        warnText: warnText ?? this.warnText,
        warnSoft: warnSoft ?? this.warnSoft,
        warnBorder: warnBorder ?? this.warnBorder,
        err: err ?? this.err,
        errText: errText ?? this.errText,
        errSoft: errSoft ?? this.errSoft,
        errBorder: errBorder ?? this.errBorder,
        info: info ?? this.info,
        infoText: infoText ?? this.infoText,
        infoSoft: infoSoft ?? this.infoSoft,
        infoBorder: infoBorder ?? this.infoBorder,
        catBg: catBg ?? this.catBg,
        catFg: catFg ?? this.catFg,
        skelBase: skelBase ?? this.skelBase,
        skelHighlight: skelHighlight ?? this.skelHighlight,
        scrim: scrim ?? this.scrim,
      );

  @override
  OrbiColors lerp(ThemeExtension<OrbiColors>? other, double t) {
    if (other is! OrbiColors) return this;
    return OrbiColors(
      isDark: t < 0.5 ? isDark : other.isDark,
      highContrast: t < 0.5 ? highContrast : other.highContrast,
      bgCanvas: Color.lerp(bgCanvas, other.bgCanvas, t)!,
      bgSurface: Color.lerp(bgSurface, other.bgSurface, t)!,
      bgSubtle: Color.lerp(bgSubtle, other.bgSubtle, t)!,
      bgElevated: Color.lerp(bgElevated, other.bgElevated, t)!,
      bgInput: Color.lerp(bgInput, other.bgInput, t)!,
      border: Color.lerp(border, other.border, t)!,
      borderStrong: Color.lerp(borderStrong, other.borderStrong, t)!,
      textPrimary: Color.lerp(textPrimary, other.textPrimary, t)!,
      textSecondary: Color.lerp(textSecondary, other.textSecondary, t)!,
      textMuted: Color.lerp(textMuted, other.textMuted, t)!,
      accentFill: Color.lerp(accentFill, other.accentFill, t)!,
      onAccentFill: Color.lerp(onAccentFill, other.onAccentFill, t)!,
      accentText: Color.lerp(accentText, other.accentText, t)!,
      accentSoft: Color.lerp(accentSoft, other.accentSoft, t)!,
      accentBorder: Color.lerp(accentBorder, other.accentBorder, t)!,
      ok: Color.lerp(ok, other.ok, t)!,
      okText: Color.lerp(okText, other.okText, t)!,
      okSoft: Color.lerp(okSoft, other.okSoft, t)!,
      okBorder: Color.lerp(okBorder, other.okBorder, t)!,
      warn: Color.lerp(warn, other.warn, t)!,
      warnText: Color.lerp(warnText, other.warnText, t)!,
      warnSoft: Color.lerp(warnSoft, other.warnSoft, t)!,
      warnBorder: Color.lerp(warnBorder, other.warnBorder, t)!,
      err: Color.lerp(err, other.err, t)!,
      errText: Color.lerp(errText, other.errText, t)!,
      errSoft: Color.lerp(errSoft, other.errSoft, t)!,
      errBorder: Color.lerp(errBorder, other.errBorder, t)!,
      info: Color.lerp(info, other.info, t)!,
      infoText: Color.lerp(infoText, other.infoText, t)!,
      infoSoft: Color.lerp(infoSoft, other.infoSoft, t)!,
      infoBorder: Color.lerp(infoBorder, other.infoBorder, t)!,
      catBg: Color.lerp(catBg, other.catBg, t)!,
      catFg: Color.lerp(catFg, other.catFg, t)!,
      skelBase: Color.lerp(skelBase, other.skelBase, t)!,
      skelHighlight: Color.lerp(skelHighlight, other.skelHighlight, t)!,
      scrim: Color.lerp(scrim, other.scrim, t)!,
    );
  }
}

extension OrbiColorsX on BuildContext {
  OrbiColors get orbi => Theme.of(this).extension<OrbiColors>() ?? OrbiColors.dark;
}
