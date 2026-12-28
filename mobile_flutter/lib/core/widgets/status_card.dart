import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';
import 'status_pill.dart';

/// Single unified card primitive for the entire OrbiNMS v4 app.
/// Design principle: "Healthy is quiet, faults are loud."
/// - Healthy/neutral cards stay calm graphite/white with subtle hairline border.
/// - Degraded/critical cards get crisp semantic border & optional soft tint.
class StatusCard extends StatelessWidget {
  const StatusCard({
    super.key,
    required this.child,
    this.tone = OrbiTone.neutral,
    this.tinted = false,
    this.onTap,
    this.onLongPress,
    this.padding = const EdgeInsets.all(AppSpace.x4),
    this.semanticLabel,
  });

  final Widget child;
  final OrbiTone tone;
  final bool tinted;
  final VoidCallback? onTap;
  final VoidCallback? onLongPress;
  final EdgeInsetsGeometry padding;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final (Color bg, Color bd) = switch (tone) {
      OrbiTone.err => (tinted ? c.errSoft : c.bgSurface, c.errBorder),
      OrbiTone.warn => (tinted ? c.warnSoft : c.bgSurface, c.warnBorder),
      OrbiTone.ok => (tinted ? c.okSoft : c.bgSurface, tinted ? c.okBorder : c.border),
      OrbiTone.info => (tinted ? c.infoSoft : c.bgSurface, tinted ? c.infoBorder : c.border),
      OrbiTone.accent => (tinted ? c.accentSoft : c.bgSurface, c.accentBorder),
      OrbiTone.neutral => (c.bgSurface, c.border),
    };

    final inner = Padding(padding: padding, child: child);
    final card = Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: AppRadius.lgAll,
        side: BorderSide(color: bd, width: c.highContrast ? 1.5 : 1),
      ),
      clipBehavior: Clip.antiAlias,
      child: (onTap != null || onLongPress != null)
          ? InkWell(onTap: onTap, onLongPress: onLongPress, child: inner)
          : inner,
    );

    if (semanticLabel != null) {
      return Semantics(
        button: onTap != null,
        label: semanticLabel,
        child: card,
      );
    }
    return card;
  }
}

/// Neutral category icon tile so healthy Firewalls/Servers never look like faults.
class CategoryIconTile extends StatelessWidget {
  const CategoryIconTile({
    super.key,
    required this.icon,
    this.leading,
    this.size = 40,
    this.tone = OrbiTone.neutral,
  });

  final IconData icon;
  final Widget? leading;
  final double size;
  final OrbiTone tone;

  static IconData iconForCategory(String? category) {
    final c = (category ?? '').toLowerCase();
    if (c.contains('olt') || c.contains('gpon') || c.contains('epon')) {
      return Icons.router_outlined;
    }
    if (c.contains('switch')) return Icons.device_hub_outlined;
    if (c.contains('firewall')) return Icons.shield_outlined;
    if (c.contains('wireless') || c.contains('ap') || c.contains('ptp')) {
      return Icons.wifi_rounded;
    }
    if (c.contains('power') || c.contains('ups')) return Icons.battery_charging_full_rounded;
    if (c.contains('server')) return Icons.dns_outlined;
    return Icons.hub_outlined;
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final (Color bg, Color fg) = switch (tone) {
      OrbiTone.err => (c.errSoft, c.errText),
      OrbiTone.warn => (c.warnSoft, c.warnText),
      OrbiTone.ok => (c.okSoft, c.okText),
      OrbiTone.info => (c.infoSoft, c.infoText),
      OrbiTone.accent => (c.accentSoft, c.accentText),
      OrbiTone.neutral => (c.catBg, c.catFg),
    };
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
          color: bg,
          borderRadius: AppRadius.mdAll,
        ),
        child: leading != null
            ? Center(child: leading!)
            : Icon(icon, size: size * 0.5, color: fg),
      ),
    );
  }
}
