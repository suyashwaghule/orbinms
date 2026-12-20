import 'package:material_ui/material_ui.dart';

import '../../core/charts/metric_linear_bar.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import 'device_detail_models.dart';

/// Renders a true category-specific hero header instead of a one-size-fits-all device card.
class CategoryDeviceHero extends StatelessWidget {
  const CategoryDeviceHero({
    super.key,
    required this.device,
    required this.interfaces,
    this.onPortTap,
  });

  final DeviceProfile device;
  final List<DeviceInterface> interfaces;
  final ValueChanged<DeviceInterface>? onPortTap;

  @override
  Widget build(BuildContext context) {
    return switch (device.categoryKind) {
      DeviceCategoryKind.switchDevice => _SwitchHero(
          device: device,
          interfaces: interfaces,
          onPortTap: onPortTap,
        ),
      DeviceCategoryKind.ups => _UpsHero(device: device),
      DeviceCategoryKind.firewall => _FirewallHero(device: device),
      DeviceCategoryKind.wireless => _WirelessHero(device: device),
      DeviceCategoryKind.mikrotik || DeviceCategoryKind.router => _RouterHero(device: device),
      DeviceCategoryKind.server => _ServerHero(device: device),
      _ => _GenericHero(device: device),
    };
  }
}

class _SwitchHero extends StatelessWidget {
  const _SwitchHero({
    required this.device,
    required this.interfaces,
    this.onPortTap,
  });

  final DeviceProfile device;
  final List<DeviceInterface> interfaces;
  final ValueChanged<DeviceInterface>? onPortTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final upPorts = interfaces.where((p) => p.isOperUp).length;
    final errPorts = interfaces.where((p) => p.totalErrors > 0).length;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        MetricStrip(
          items: [
            MetricStripItem(label: 'Ports Up', value: '$upPorts/${interfaces.length}', tone: OrbiTone.ok),
            MetricStripItem(
              label: 'Errors',
              value: errPorts.toString(),
              tone: errPorts > 0 ? OrbiTone.warn : OrbiTone.neutral,
            ),
            MetricStripItem(label: 'Latency', value: device.honestLatency),
          ],
        ),
        if (interfaces.isNotEmpty) ...[
          const SizedBox(height: AppSpace.x3),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Switch Faceplate', style: text.titleMedium),
                const SizedBox(height: 2),
                Text('Tap any port to inspect or toggle admin state.', style: text.bodySmall),
                const SizedBox(height: AppSpace.x3),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final port in interfaces.take(48))
                      _FaceplatePortTile(
                        port: port,
                        onTap: onPortTap == null ? null : () => onPortTap!(port),
                      ),
                  ],
                ),
                const SizedBox(height: AppSpace.x3),
                Text(
                  'Green: Link Up  |  Red: Errors  |  Muted: Down/Disabled',
                  style: text.bodySmall?.copyWith(color: c.textMuted),
                ),
              ],
            ),
          ),
        ],
      ],
    );
  }
}

class _FaceplatePortTile extends StatelessWidget {
  const _FaceplatePortTile({required this.port, this.onTap});
  final DeviceInterface port;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final Color bg;
    final Color fg;
    if (port.totalErrors > 0) {
      bg = c.errSoft;
      fg = c.errText;
    } else if (port.isOperUp) {
      bg = c.okSoft;
      fg = c.okText;
    } else if (port.isAdminDown) {
      bg = c.bgSubtle;
      fg = c.textMuted;
    } else {
      bg = c.warnSoft;
      fg = c.warnText;
    }

    return Semantics(
      button: true,
      label: '${port.name} ${port.isOperUp ? 'up' : 'down'}',
      child: InkWell(
        onTap: onTap,
        borderRadius: AppRadius.smAll,
        child: Container(
          width: 34,
          height: 30,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: bg,
            borderRadius: AppRadius.smAll,
            border: Border.all(color: fg.withValues(alpha: 0.45)),
          ),
          child: Text(
            port.ifIndex.toString(),
            style: AppText.mono(context, size: 12, weight: FontWeight.w700, color: fg),
          ),
        ),
      ),
    );
  }
}

class _UpsHero extends StatelessWidget {
  const _UpsHero({required this.device});
  final DeviceProfile device;

  @override
  Widget build(BuildContext context) {
    return StatusCard(
      tone: device.isOnline ? OrbiTone.ok : OrbiTone.err,
      padding: const EdgeInsets.all(AppSpace.x4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: AppSpace.x2,
            children: [
              StatusPill(
                label: device.isOnline ? 'Power Telemetry' : 'Offline',
                tone: device.isOnline ? OrbiTone.ok : OrbiTone.err,
                icon: Icons.battery_charging_full_rounded,
              ),
              const StatusPill(label: 'UPS / Power', tone: OrbiTone.neutral),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          MetricLinearBar(
            label: 'Load / CPU',
            value: device.cpuUsage,
            max: 100,
            unit: '%',
            warnThreshold: 75,
            critThreshold: 90,
          ),
          const SizedBox(height: AppSpace.x3),
          MetricLinearBar(
            label: 'Enclosure Temp',
            value: device.temperature,
            max: 60,
            unit: 'C',
            warnThreshold: 40,
            critThreshold: 50,
          ),
        ],
      ),
    );
  }
}

class _FirewallHero extends StatelessWidget {
  const _FirewallHero({required this.device});
  final DeviceProfile device;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        MetricStrip(
          items: [
            MetricStripItem(
              label: 'Posture',
              value: device.isOnline ? 'Active' : 'Down',
              tone: device.isOnline ? OrbiTone.ok : OrbiTone.err,
            ),
            MetricStripItem(label: 'Latency', value: device.honestLatency),
            MetricStripItem(
              label: 'Alarms',
              value: device.activeAlarmsCount.toString(),
              tone: device.activeAlarmsCount > 0 ? OrbiTone.err : OrbiTone.neutral,
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        _ComputeBarsCard(device: device),
      ],
    );
  }
}

class _WirelessHero extends StatelessWidget {
  const _WirelessHero({required this.device});
  final DeviceProfile device;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        MetricStrip(
          items: [
            MetricStripItem(
              label: 'Link',
              value: device.isOnline ? 'Online' : 'Offline',
              tone: device.isOnline ? OrbiTone.ok : OrbiTone.err,
            ),
            MetricStripItem(label: 'Latency', value: device.honestLatency),
            MetricStripItem(label: 'Loss', value: Formatters.percent(device.packetLoss)),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        _ComputeBarsCard(device: device),
      ],
    );
  }
}

class _RouterHero extends StatelessWidget {
  const _RouterHero({required this.device});
  final DeviceProfile device;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        MetricStrip(
          items: [
            MetricStripItem(label: 'Latency', value: device.honestLatency),
            MetricStripItem(
              label: 'Loss',
              value: Formatters.percent(device.packetLoss),
              tone: device.packetLoss > 1 ? OrbiTone.err : OrbiTone.neutral,
            ),
            MetricStripItem(
              label: 'Uptime',
              value: Formatters.uptime(device.uptimeSeconds, treatZeroAsUnknown: true),
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        _ComputeBarsCard(device: device),
      ],
    );
  }
}

class _ServerHero extends StatelessWidget {
  const _ServerHero({required this.device});
  final DeviceProfile device;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        MetricStrip(
          items: [
            MetricStripItem(label: 'Latency', value: device.honestLatency),
            MetricStripItem(
              label: 'Uptime',
              value: Formatters.uptime(device.uptimeSeconds, treatZeroAsUnknown: true),
            ),
            MetricStripItem(
              label: 'Alarms',
              value: device.activeAlarmsCount.toString(),
              tone: device.activeAlarmsCount > 0 ? OrbiTone.err : OrbiTone.neutral,
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x3),
        _ComputeBarsCard(device: device),
      ],
    );
  }
}

class _GenericHero extends StatelessWidget {
  const _GenericHero({required this.device});
  final DeviceProfile device;

  @override
  Widget build(BuildContext context) => _ComputeBarsCard(device: device);
}

class _ComputeBarsCard extends StatelessWidget {
  const _ComputeBarsCard({required this.device});
  final DeviceProfile device;

  @override
  Widget build(BuildContext context) {
    return StatusCard(
      padding: const EdgeInsets.all(AppSpace.x4),
      child: Column(
        children: [
          MetricLinearBar(
            label: 'CPU',
            value: device.cpuUsage,
            max: 100,
            unit: '%',
            warnThreshold: 75,
            critThreshold: 90,
          ),
          const SizedBox(height: AppSpace.x3),
          MetricLinearBar(
            label: 'Memory',
            value: device.memoryUsage,
            max: 100,
            unit: '%',
            warnThreshold: 80,
            critThreshold: 92,
          ),
          if (device.temperature != null) ...[
            const SizedBox(height: AppSpace.x3),
            MetricLinearBar(
              label: 'Temperature',
              value: device.temperature,
              max: 75,
              unit: 'C',
              warnThreshold: 55,
              critThreshold: 65,
            ),
          ],
        ],
      ),
    );
  }
}
