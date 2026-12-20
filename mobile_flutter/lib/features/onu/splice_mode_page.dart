import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/charts/gpon_signal_bar.dart';
import '../../core/native/haptics.dart';
import '../../core/native/wakelock_service.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import 'onu_models.dart';
import 'onu_repository.dart';

/// Full-screen high-contrast Live Splice Mode:
/// - Keeps screen awake via WakeLock
/// - Auto-polls ONU Rx every 3 seconds with CancelToken cleanup
/// - Triggers haptic success tick when signal improves >= 0.2 dB
class SpliceModePage extends ConsumerStatefulWidget {
  const SpliceModePage({
    super.key,
    required this.onuId,
    required this.initial,
  });

  final int onuId;
  final OnuDetailSummary initial;

  @override
  ConsumerState<SpliceModePage> createState() => _SpliceModePageState();
}

class _SpliceModePageState extends ConsumerState<SpliceModePage> {
  late final WakelockService _wakelock;
  Timer? _timer;
  CancelToken? _cancel;
  late OnuDetailSummary _onu;
  double? _previousRx;
  DateTime _lastUpdated = DateTime.now();
  bool _polling = false;
  int _polls = 0;

  @override
  void initState() {
    super.initState();
    _onu = widget.initial;
    _previousRx = widget.initial.rxPowerDbm;
    _wakelock = ref.read(wakelockServiceProvider);
    unawaited(_wakelock.acquire());
    _timer = Timer.periodic(const Duration(seconds: 3), (_) => unawaited(_pollOnce()));
  }

  @override
  void dispose() {
    _timer?.cancel();
    _cancel?.cancel('Exited splice mode');
    unawaited(_wakelock.release());
    super.dispose();
  }

  Future<void> _pollOnce() async {
    if (_polling || !mounted) return;
    _polling = true;
    _cancel?.cancel();
    final token = CancelToken();
    _cancel = token;

    try {
      final fresh = await ref.read(onuRepositoryProvider).fetchSummary(
            widget.onuId,
            cancelToken: token,
          );
      if (!mounted || token.isCancelled) return;
      final oldRx = _onu.rxPowerDbm;
      final newRx = fresh.rxPowerDbm;
      if (oldRx != null && newRx != null && (newRx - oldRx) >= 0.2) {
        unawaited(ref.read(appHapticsProvider).success());
      }
      setState(() {
        _previousRx = oldRx;
        _onu = fresh;
        _lastUpdated = DateTime.now();
        _polls++;
      });
    } catch (_) {
      // Keep last known reading visible; technician stays focused on splice tray.
    } finally {
      _polling = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final rx = _onu.rxPowerDbm;
    final zone = OpticalMath.classify(rx);
    final heroColor = switch (zone) {
      OpticalZone.optimal => c.okText,
      OpticalZone.marginalLow || OpticalZone.marginalHigh => c.warnText,
      OpticalZone.criticalLow || OpticalZone.criticalHigh => c.errText,
      OpticalZone.noDdm => c.textMuted,
    };

    final stepDelta = (rx != null && _previousRx != null) ? rx - _previousRx! : null;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        title: const Text('Live Splice Mode'),
        actions: const [
          Padding(
            padding: EdgeInsets.only(right: AppSpace.x3),
            child: Center(
              child: StatusPill(
                label: '3s Live',
                tone: OrbiTone.ok,
                icon: Icons.screen_lock_portrait_rounded,
                compact: true,
              ),
            ),
          ),
        ],
      ),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x5),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                _onu.customerName,
                style: text.titleMedium,
                textAlign: TextAlign.center,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
              Text(
                '${_onu.oltName} ${_onu.ponName.isNotEmpty ? '/ ${_onu.ponName}' : ''} - ${_onu.serialNumber}',
                style: AppText.mono(context, size: 12, color: c.textMuted),
                textAlign: TextAlign.center,
              ),
              const Spacer(),
              Text(
                'ONU RX POWER',
                style: text.labelMedium?.copyWith(color: c.textMuted),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: AppSpace.x2),
              Text(
                rx != null ? rx.toStringAsFixed(2) : Formatters.missing,
                textAlign: TextAlign.center,
                style: AppText.mono(
                  context,
                  size: 64,
                  weight: FontWeight.w700,
                  color: heroColor,
                ),
              ),
              Text(
                'dBm',
                textAlign: TextAlign.center,
                style: text.titleMedium?.copyWith(color: heroColor),
              ),
              const SizedBox(height: AppSpace.x3),
              if (stepDelta != null)
                Text(
                  'Last step: ${Formatters.deltaDb(stepDelta, decimals: 2)}',
                  textAlign: TextAlign.center,
                  style: AppText.mono(
                    context,
                    size: 14,
                    color: stepDelta > 0.05
                        ? c.okText
                        : (stepDelta < -0.05 ? c.errText : c.textSecondary),
                  ),
                ),
              if (_onu.deltaVsPonLabel != null) ...[
                const SizedBox(height: AppSpace.x1),
                Text(
                  _onu.deltaVsPonLabel!,
                  textAlign: TextAlign.center,
                  style: text.bodyMedium?.copyWith(color: c.textSecondary),
                ),
              ],
              const SizedBox(height: AppSpace.x6),
              GponSignalBar(
                rxDbm: rx,
                ponAvgDbm: _onu.ponAvgRxDbm,
                label: 'ONU Rx',
                height: 18,
              ),
              const SizedBox(height: AppSpace.x4),
              MetricStrip(
                items: [
                  MetricStripItem(
                    label: 'OLT Rx',
                    value: Formatters.dbm(_onu.oltRxPowerDbm, decimals: 1),
                  ),
                  MetricStripItem(
                    label: 'Tx',
                    value: Formatters.dbm(_onu.txPowerDbm, decimals: 1),
                  ),
                  MetricStripItem(
                    label: 'Polls',
                    value: _polls.toString(),
                  ),
                ],
              ),
              const Spacer(),
              Text(
                'Screen stays awake - Updated ${Formatters.relativeTime(_lastUpdated)}',
                textAlign: TextAlign.center,
                style: text.bodySmall,
              ),
              const SizedBox(height: AppSpace.x3),
              AppButton(
                label: 'Exit Splice Mode',
                variant: AppButtonVariant.secondary,
                icon: Icons.close_rounded,
                expand: true,
                onPressed: () => Navigator.of(context).pop(),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
