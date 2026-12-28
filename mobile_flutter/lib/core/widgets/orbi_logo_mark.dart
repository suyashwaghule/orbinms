import 'package:material_ui/material_ui.dart';

/// Branded Orbi mascot emblem used across Orbi AI entry points and surfaces.
class OrbiLogoMark extends StatelessWidget {
  const OrbiLogoMark({
    super.key,
    this.size = 24,
    this.fallbackIconSize,
  });

  final double size;
  final double? fallbackIconSize;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: const BoxDecoration(
        color: Color(0xFF7E03E6),
        shape: BoxShape.circle,
      ),
      clipBehavior: Clip.antiAlias,
      child: Image.asset(
        'assets/branding/orbinms-icon.png',
        width: size,
        height: size,
        fit: BoxFit.cover,
        filterQuality: FilterQuality.medium,
        errorBuilder: (_, _, _) => Icon(
          Icons.hub_outlined,
          size: fallbackIconSize ?? size * 0.6,
          color: Colors.white,
        ),
      ),
    );
  }
}
