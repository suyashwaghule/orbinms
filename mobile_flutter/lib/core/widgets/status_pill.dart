import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';

enum OrbiTone { neutral, ok, warn, err, info, accent }

/// Readable bordered pill with icon + text (never color-only, scales cleanly with OS font size).
class StatusPill extends StatelessWidget {
  const StatusPill({
    super.key,
    required this.label,
    this.tone = OrbiTone.neutral,
    this.icon,
    this.compact = false,
  });

  final String label;
  final OrbiTone tone;
  final IconData? icon;
  final bool compact;

  static OrbiTone toneFromStatus(String? status) {
    final s = (status ?? '').trim().toUpperCase();
    if (s == 'ONLINE' ||
        s == 'UP' ||
        s == 'OK' ||
        s == 'HEALTHY' ||
        s == 'OPTIMAL' ||
        s == 'SENT' ||
        s == 'DELIVERED' ||
        s == 'ESTABLISHED' ||
        s == 'FULL' ||
        s == 'SUCCESS') {
      return OrbiTone.ok;
    }
    if (s.contains('OFFLINE') ||
        s.contains('DOWN') ||
        s.contains('LOS') ||
        s.contains('CRITICAL') ||
        s.contains('FAIL') ||
        s.contains('ERR') ||
        s == 'OPEN' ||
        s == 'ONGOING' ||
        s.contains('PING_UNAVAIL')) {
      return OrbiTone.err;
    }
    if (s.contains('DEGRAD') ||
        s.contains('WARN') ||
        s.contains('MARGINAL') ||
        s == 'MAJOR' ||
        s == 'MINOR' ||
        s.contains('SNMP_UNAVAIL') ||
        s == 'PENDING') {
      return OrbiTone.warn;
    }
    if (s == 'INFO' || s == 'ACTIVE') return OrbiTone.info;
    return OrbiTone.neutral;
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final (Color bg, Color fg, Color bd) = switch (tone) {
      OrbiTone.ok => (c.okSoft, c.okText, c.okBorder),
      OrbiTone.warn => (c.warnSoft, c.warnText, c.warnBorder),
      OrbiTone.err => (c.errSoft, c.errText, c.errBorder),
      OrbiTone.info => (c.infoSoft, c.infoText, c.infoBorder),
      OrbiTone.accent => (c.accentSoft, c.accentText, c.accentBorder),
      OrbiTone.neutral => (c.bgSubtle, c.textSecondary, c.border),
    };

    return Semantics(
      label: label,
      child: Container(
        padding: EdgeInsets.symmetric(
          horizontal: compact ? AppSpace.x2 : AppSpace.x3,
          vertical: compact ? 3 : 5,
        ),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: AppRadius.pill,
          border: Border.all(color: bd, width: c.highContrast ? 1.4 : 1),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (icon != null) ...[
              Icon(icon, size: 13, color: fg),
              const SizedBox(width: AppSpace.x1),
            ],
            Flexible(
              child: Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.labelMedium?.copyWith(
                      color: fg,
                      height: 1.1,
                    ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Tiny neutral dot with semantic accessibility label.
class StatusDot extends StatelessWidget {
  const StatusDot({
    super.key,
    required this.tone,
    required this.semanticLabel,
    this.size = 8,
  });

  final OrbiTone tone;
  final String semanticLabel;
  final double size;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final color = switch (tone) {
      OrbiTone.ok => c.ok,
      OrbiTone.warn => c.warn,
      OrbiTone.err => c.err,
      OrbiTone.info => c.info,
      OrbiTone.accent => c.accentText,
      OrbiTone.neutral => c.textMuted,
    };
    return Semantics(
      label: semanticLabel,
      child: Container(
        width: size,
        height: size,
        decoration: BoxDecoration(color: color, shape: BoxShape.circle),
      ),
    );
  }
}
