import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';

/// Theme-aware skeleton shimmer (clearly visible in both Dark and Light/Sunlight themes).
class SkeletonShimmer extends StatefulWidget {
  const SkeletonShimmer({
    super.key,
    required this.height,
    this.width,
    this.borderRadius,
  });

  final double height;
  final double? width;
  final BorderRadius? borderRadius;

  @override
  State<SkeletonShimmer> createState() => _SkeletonShimmerState();
}

class _SkeletonShimmerState extends State<SkeletonShimmer>
    with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl;

  @override
  void initState() {
    super.initState();
    _ctrl = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    final radius = widget.borderRadius ?? AppRadius.mdAll;

    if (reduceMotion) {
      return Semantics(
        label: 'Loading',
        child: Container(
          width: widget.width,
          height: widget.height,
          decoration: BoxDecoration(color: c.skelBase, borderRadius: radius),
        ),
      );
    }

    return Semantics(
      label: 'Loading',
      child: AnimatedBuilder(
        animation: _ctrl,
        builder: (_, _) => Container(
          width: widget.width,
          height: widget.height,
          decoration: BoxDecoration(
            color: Color.lerp(c.skelBase, c.skelHighlight, _ctrl.value),
            borderRadius: radius,
          ),
        ),
      ),
    );
  }
}

/// Shaped card skeleton list matching real v4 StatusCard geometry.
class SkeletonCardList extends StatelessWidget {
  const SkeletonCardList({super.key, this.count = 4});

  final int count;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        for (var i = 0; i < count; i++) ...[
          const SkeletonShimmer(height: 84, borderRadius: BorderRadius.all(Radius.circular(16))),
          if (i < count - 1) const SizedBox(height: AppSpace.x3),
        ],
      ],
    );
  }
}
