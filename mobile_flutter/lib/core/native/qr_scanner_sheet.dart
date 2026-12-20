import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../theme/app_tokens.dart';
import '../widgets/app_button.dart';
import 'haptics.dart';
import 'qr_payload_parser.dart';

/// Opens a reusable QR / barcode scanner sheet with torch toggle, framing reticle,
/// format filtering, duplicate-scan debounce, and permission-denied recovery CTA.
Future<QrPayload?> showQrScannerSheet(
  BuildContext context, {
  String title = 'Scan QR Code',
  String hint = 'Align the pairing QR or ONU barcode inside the frame.',
  List<BarcodeFormat> formats = const <BarcodeFormat>[
    BarcodeFormat.qrCode,
    BarcodeFormat.code128,
    BarcodeFormat.dataMatrix,
  ],
}) {
  return showModalBottomSheet<QrPayload>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: Colors.transparent,
    builder: (_) => _QrScannerSheet(
      title: title,
      hint: hint,
      formats: formats,
    ),
  );
}

class _QrScannerSheet extends ConsumerStatefulWidget {
  const _QrScannerSheet({
    required this.title,
    required this.hint,
    required this.formats,
  });

  final String title;
  final String hint;
  final List<BarcodeFormat> formats;

  @override
  ConsumerState<_QrScannerSheet> createState() => _QrScannerSheetState();
}

class _QrScannerSheetState extends ConsumerState<_QrScannerSheet> {
  late final MobileScannerController _controller;
  bool _torchOn = false;
  bool _handled = false;

  @override
  void initState() {
    super.initState();
    _controller = MobileScannerController(
      formats: widget.formats,
      detectionSpeed: DetectionSpeed.normal,
    );
  }

  @override
  void dispose() {
    unawaited(_controller.dispose());
    super.dispose();
  }

  void _onDetect(BarcodeCapture capture) {
    if (_handled) return;
    for (final barcode in capture.barcodes) {
      final raw = barcode.rawValue;
      if (raw != null && raw.trim().isNotEmpty) {
        _handled = true;
        unawaited(ref.read(appHapticsProvider).success());
        Navigator.of(context).pop(QrPayloadParser.parse(raw));
        return;
      }
    }
  }

  Future<void> _toggleTorch() async {
    try {
      await _controller.toggleTorch();
      if (!mounted) return;
      setState(() => _torchOn = !_torchOn);
      unawaited(ref.read(appHapticsProvider).selection());
    } catch (_) {
      // Device lacks flash/torch.
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final height = MediaQuery.sizeOf(context).height * 0.78;

    return Container(
      height: height,
      decoration: BoxDecoration(
        color: c.bgSurface,
        borderRadius: AppRadius.sheetTop,
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x2, AppSpace.x1, AppSpace.x1),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(widget.title, style: text.titleMedium),
                      const SizedBox(height: 2),
                      Text(widget.hint, style: text.bodySmall?.copyWith(color: c.textSecondary)),
                    ],
                  ),
                ),
                IconButton(
                  tooltip: _torchOn ? 'Turn off flashlight' : 'Turn on flashlight',
                  onPressed: _toggleTorch,
                  constraints: const BoxConstraints(
                    minWidth: AppSpace.tapMin,
                    minHeight: AppSpace.tapMin,
                  ),
                  icon: Icon(
                    _torchOn ? Icons.flash_on_rounded : Icons.flash_off_rounded,
                    color: _torchOn ? c.warnText : c.textPrimary,
                  ),
                ),
                IconButton(
                  tooltip: 'Close scanner',
                  onPressed: () => Navigator.of(context).pop(),
                  constraints: const BoxConstraints(
                    minWidth: AppSpace.tapMin,
                    minHeight: AppSpace.tapMin,
                  ),
                  icon: Icon(Icons.close_rounded, color: c.textPrimary),
                ),
              ],
            ),
          ),
          Expanded(
            child: Stack(
              fit: StackFit.expand,
              children: [
                MobileScanner(
                  controller: _controller,
                  onDetect: _onDetect,
                  errorBuilder: (ctx, error) => _ScannerErrorPane(
                    error: error,
                    onOpenSettings: () => Geolocator.openAppSettings(),
                    onRetry: () => _controller.start(),
                  ),
                ),
                IgnorePointer(
                  child: Center(
                    child: Container(
                      width: 240,
                      height: 240,
                      decoration: BoxDecoration(
                        borderRadius: AppRadius.lgAll,
                        border: Border.all(
                          color: _torchOn ? c.warn : c.accentFill,
                          width: 2.5,
                        ),
                      ),
                    ),
                  ),
                ),
                Positioned(
                  left: AppSpace.x4,
                  right: AppSpace.x4,
                  bottom: AppSpace.x4,
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpace.x4,
                      vertical: AppSpace.x2,
                    ),
                    decoration: BoxDecoration(
                      color: Colors.black.withValues(alpha: 0.72),
                      borderRadius: AppRadius.mdAll,
                    ),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        const Icon(
                          Icons.qr_code_scanner_rounded,
                          size: 16,
                          color: Colors.white,
                        ),
                        const SizedBox(width: AppSpace.x2),
                        Text(
                          _torchOn ? 'Flashlight on - scanning' : 'Scanning automatically',
                          style: text.labelMedium?.copyWith(color: Colors.white),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _ScannerErrorPane extends StatelessWidget {
  const _ScannerErrorPane({
    required this.error,
    required this.onOpenSettings,
    required this.onRetry,
  });

  final MobileScannerException error;
  final VoidCallback onOpenSettings;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final isPermission = error.errorCode == MobileScannerErrorCode.permissionDenied;

    return ColoredBox(
      color: c.bgCanvas,
      child: Center(
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x6),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                isPermission ? Icons.no_photography_outlined : Icons.videocam_off_outlined,
                size: 40,
                color: c.warnText,
              ),
              const SizedBox(height: AppSpace.x4),
              Text(
                isPermission ? 'Camera Access Required' : 'Camera Unavailable',
                style: text.titleMedium,
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: AppSpace.x2),
              Text(
                isPermission
                    ? 'Allow camera access in App Settings to scan pairing QR codes and ONU serial barcodes.'
                    : 'Could not start the camera preview. Retry or enter the code manually.',
                style: text.bodyMedium?.copyWith(color: c.textSecondary),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: AppSpace.x5),
              if (isPermission)
                AppButton(
                  label: 'Open App Settings',
                  icon: Icons.settings_outlined,
                  onPressed: onOpenSettings,
                )
              else
                AppButton(
                  label: 'Retry Camera',
                  icon: Icons.refresh_rounded,
                  onPressed: onRetry,
                ),
            ],
          ),
        ),
      ),
    );
  }
}
