import 'package:material_ui/material_ui.dart';

/// Reusable Orbi robot mascot logo badge used for all Orbi AI entry points
/// and assistant identity (replaces generic star/glitter icons across the app).
class OrbiMascotLogo extends StatelessWidget {
  const OrbiMascotLogo({
    super.key,
    this.size = 24,
    this.showBorder = false,
  });

  final double size;
  final bool showBorder;

  @override
  Widget build(BuildContext context) {
    final Widget img = ClipOval(
      child: Image.asset(
        'assets/branding/orbinms-icon.png',
        width: size,
        height: size,
        fit: BoxFit.cover,
        filterQuality: FilterQuality.medium,
        semanticLabel: 'Orbi AI Mascot',
      ),
    );

    if (!showBorder) return img;
    return Container(
      width: size + 4,
      height: size + 4,
      padding: const EdgeInsets.all(1.5),
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        border: Border.all(color: const Color(0xFF8B5CF6), width: 1.5),
      ),
      child: img,
    );
  }
}
