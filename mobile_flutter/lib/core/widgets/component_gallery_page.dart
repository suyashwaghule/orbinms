import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/app_theme.dart';
import '../theme/app_tokens.dart';
import 'widgets.dart';

/// Internal v4 Component Gallery for verifying every token, widget, theme preset, and font scale.
class ComponentGalleryPage extends ConsumerStatefulWidget {
  const ComponentGalleryPage({super.key});

  @override
  ConsumerState<ComponentGalleryPage> createState() => _ComponentGalleryPageState();
}

class _ComponentGalleryPageState extends ConsumerState<ComponentGalleryPage> {
  final TextEditingController _searchCtrl = TextEditingController();
  String _chip = 'all';
  bool _loadingBtn = false;

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final preset = ref.watch(themePresetProvider);

    return AppScaffold(
      title: 'v4 Component Gallery',
      staleSyncedAt: DateTime.now().subtract(const Duration(minutes: 4)),
      body: ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          Text('Theme Mode', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: AppSpace.x2),
          Wrap(
            spacing: AppSpace.x2,
            runSpacing: AppSpace.x2,
            children: [
              for (final p in AppThemePreset.values)
                ChoiceChip(
                  label: Text(p.name.toUpperCase()),
                  selected: preset == p,
                  onSelected: (_) => ref.read(themePresetProvider.notifier).setPreset(p),
                ),
            ],
          ),
          const SizedBox(height: AppSpace.x5),

          AppSearchBar(
            controller: _searchCtrl,
            hintText: 'Search device, IP, serial...',
            onQrTap: () => AppSnack.showInfo(context, 'QR scanner wired in Phase 5'),
          ),
          const SizedBox(height: AppSpace.x3),

          AppFilterChips<String>(
            padding: EdgeInsets.zero,
            selected: _chip,
            onSelected: (v) => setState(() => _chip = v),
            items: const [
              AppChipItem(value: 'all', label: 'All', count: 145),
              AppChipItem(value: 'crit', label: 'Critical', count: 4, tone: OrbiTone.err),
              AppChipItem(value: 'warn', label: 'Warning', count: 12, tone: OrbiTone.warn),
              AppChipItem(value: 'ok', label: 'Optimal', count: 129, tone: OrbiTone.ok),
            ],
          ),
          const SizedBox(height: AppSpace.x5),

          const MetricStrip(
            items: [
              MetricStripItem(label: 'Online', value: '142', tone: OrbiTone.neutral),
              MetricStripItem(label: 'Offline', value: '3', tone: OrbiTone.err),
              MetricStripItem(label: 'Degraded', value: '1', tone: OrbiTone.warn),
              MetricStripItem(label: 'Critical', value: '4', tone: OrbiTone.err),
            ],
          ),
          const SizedBox(height: AppSpace.x4),

          StatusCard(
            tone: OrbiTone.err,
            tinted: true,
            onTap: () => AppBottomSheet.show<void>(
              context: context,
              title: 'OLT-HADAPSAR-02',
              subtitle: 'PON 0/4 Mass LOS',
              child: Text(
                '84 ONUs dropped simultaneously 14 minutes ago. Likely trunk fiber cut.',
                style: Theme.of(context).textTheme.bodyMedium,
              ),
              footer: AppButton(
                label: 'Acknowledge All',
                expand: true,
                onPressed: () => Navigator.of(context).pop(),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x1,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    StatusPill(label: 'MASS LOS', tone: OrbiTone.err, icon: Icons.warning_amber_rounded, compact: true),
                    StatusPill(label: '84 ONUs', tone: OrbiTone.neutral, compact: true),
                  ],
                ),
                const SizedBox(height: AppSpace.x2),
                Text('OLT-HADAPSAR-02 · PON 0/4', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 2),
                Text('Tap to open draggable bottom sheet', style: Theme.of(context).textTheme.bodySmall),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),

          StatusCard(
            child: Row(
              children: [
                const CategoryIconTile(icon: Icons.shield_outlined),
                const SizedBox(width: AppSpace.x3),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('FW-Edge-Core', style: Theme.of(context).textTheme.bodyLarge),
                      const SizedBox(height: 2),
                      Text('Healthy firewall stays neutral, not red.', style: Theme.of(context).textTheme.bodySmall),
                    ],
                  ),
                ),
                const StatusDot(tone: OrbiTone.ok, semanticLabel: 'Online'),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x4),

          StatusCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const ThresholdBar(label: 'CPU', valueText: '34%', fraction: 0.34, tone: OrbiTone.ok),
                const SizedBox(height: AppSpace.x3),
                const ThresholdBar(label: 'Temp', valueText: '56°C / 70°C', fraction: 0.80, tone: OrbiTone.warn),
                const SizedBox(height: AppSpace.x4),
                ProportionalBar(
                  segments: [
                    ProportionalSegment(count: 74, color: c.ok, label: 'Optimal'),
                    ProportionalSegment(count: 14, color: c.warn, label: 'Marginal'),
                    ProportionalSegment(count: 7, color: c.err, label: 'Critical'),
                    ProportionalSegment(count: 5, color: c.borderStrong, label: 'No DDM'),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x4),

          const CopyableValue(value: '10.10.24.102', label: 'IP'),
          const SizedBox(height: AppSpace.x3),

          Wrap(
            spacing: AppSpace.x2,
            runSpacing: AppSpace.x2,
            children: [
              AppButton(
                label: 'Primary',
                loading: _loadingBtn,
                onPressed: () {
                  setState(() => _loadingBtn = true);
                  Future<void>.delayed(const Duration(milliseconds: 900), () {
                    if (mounted) setState(() => _loadingBtn = false);
                  });
                },
              ),
              AppButton(
                label: 'Confirm',
                variant: AppButtonVariant.secondary,
                onPressed: () => AppBottomSheet.confirm(
                  context: context,
                  title: 'Acknowledge alert?',
                  message: 'This marks the alarm acknowledged with your operator name.',
                  confirmLabel: 'Acknowledge',
                ),
              ),
              AppButton(
                label: 'Danger',
                variant: AppButtonVariant.danger,
                onPressed: () => AppSnack.showSuccess(
                  context,
                  'Alert acknowledged',
                  undoLabel: 'Undo',
                  onUndo: () {},
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpace.x4),

          const SkeletonCardList(count: 2),
          const SizedBox(height: AppSpace.x4),
          const ErrorState(
            message: 'Unable to reach OLT-02.',
            technicalDetail: 'HTTP 502 Bad Gateway',
            requestId: 'req_019ab4',
          ),
          const SizedBox(height: AppSpace.x2),
          const EmptyState(
            icon: Icons.check_circle_outline_rounded,
            title: 'No matching devices',
            message: 'Clear filters to view the full fleet.',
          ),
        ],
      ),
    );
  }
}
