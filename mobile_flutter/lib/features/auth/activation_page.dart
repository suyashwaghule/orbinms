import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/config/app_config.dart';
import '../../core/native/device_identity.dart';
import '../../core/native/haptics.dart';
import '../../core/native/qr_payload_parser.dart';
import '../../core/native/qr_scanner_sheet.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'auth_controller.dart';
import 'pairing_code_formatter.dart';

class ActivationPage extends ConsumerStatefulWidget {
  const ActivationPage({super.key});

  @override
  ConsumerState<ActivationPage> createState() => _ActivationPageState();
}

class _ActivationPageState extends ConsumerState<ActivationPage> {
  final TextEditingController _codeCtrl = TextEditingController();

  late String _serverUrl;
  String _deviceName = '';
  bool _showManualCode = false;
  String? _localError;

  @override
  void initState() {
    super.initState();
    _serverUrl = ref.read(appConfigProvider).defaultServerUrl;
    unawaited(_populateDeviceName());
  }

  Future<void> _populateDeviceName() async {
    final name = await ref.read(deviceIdentityProvider).getReadableDeviceName();
    if (mounted && _deviceName.isEmpty) {
      _deviceName = name;
    }
  }

  @override
  void dispose() {
    _codeCtrl.dispose();
    super.dispose();
  }

  Future<void> _scanQr() async {
    final payload = await showQrScannerSheet(
      context,
      title: 'Scan Activation QR',
      hint: 'Open Web Portal > Mobile App to display your QR code.',
    );
    if (!mounted || payload == null) return;

    if (payload is QrPairingPayload) {
      if (payload.serverUrl != null && payload.serverUrl!.isNotEmpty) {
        _serverUrl = payload.serverUrl!;
      }
      _codeCtrl.text = payload.code;
      setState(() {
        _showManualCode = true;
        _localError = null;
      });
      await _submitPairing();
      return;
    }

    setState(() {
      _localError = 'Scanned code is not an OrbiNMS activation QR.';
    });
  }

  Future<void> _pasteCode() async {
    final clip = await Clipboard.getData('text/plain');
    final text = clip?.text?.trim() ?? '';
    if (!mounted || text.isEmpty) return;
    final parsed = QrPayloadParser.parse(text);
    if (parsed is QrPairingPayload) {
      if (parsed.serverUrl != null && parsed.serverUrl!.isNotEmpty) {
        _serverUrl = parsed.serverUrl!;
      }
      _codeCtrl.text = parsed.code;
    } else {
      _codeCtrl.text = text;
    }
    unawaited(ref.read(appHapticsProvider).selection());
    setState(() => _localError = null);
  }

  Future<void> _submitPairing() async {
    FocusScope.of(context).unfocus();
    setState(() => _localError = null);
    final ok = await ref.read(authProvider.notifier).pairWithCode(
          serverUrl: _serverUrl,
          code: _codeCtrl.text,
          deviceName: _deviceName,
        );
    if (!mounted) return;
    if (ok) {
      unawaited(ref.read(appHapticsProvider).success());
    } else {
      unawaited(ref.read(appHapticsProvider).warning());
    }
  }

  void _openHelpSheet() {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    AppBottomSheet.show<void>(
      context: context,
      title: 'Where do I find my code?',
      subtitle: 'Pair this phone in under 10 seconds',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _HelpStep(
            number: '1',
            title: 'Open OrbiNMS Web Portal',
            description: 'Sign in on your desktop browser to your OrbiNMS server.',
            color: c,
            text: text,
          ),
          const SizedBox(height: AppSpace.x4),
          _HelpStep(
            number: '2',
            title: 'Navigate to Mobile App',
            description: 'Open System & Policy > Mobile App from the left sidebar.',
            color: c,
            text: text,
          ),
          const SizedBox(height: AppSpace.x4),
          _HelpStep(
            number: '3',
            title: 'Scan QR or enter code',
            description:
                'Click Generate Pairing Code, then tap Scan QR Code here or type the ORBI-XXXX-XXXX code. Codes expire after 10 minutes and work once.',
            color: c,
            text: text,
          ),
        ],
      ),
    );
  }

  void _openOperatorLoginSheet() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      builder: (_) => _EmergencyLoginSheet(
        initialServerUrl: _serverUrl,
      ),
    );
  }

  void _cycleTheme() {
    final preset = ref.read(themePresetProvider);
    final next = preset == AppThemePreset.light ? AppThemePreset.dark : AppThemePreset.light;
    unawaited(ref.read(themePresetProvider.notifier).setPreset(next));
    unawaited(ref.read(appHapticsProvider).selection());
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final auth = ref.watch(authProvider);
    final cfg = ref.watch(appConfigProvider);
    final isDark = c.isDark;
    final displayError = _localError ?? auth.errorMessage;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      resizeToAvoidBottomInset: true,
      body: Stack(
        children: [
          // Subtle architectural orbital background geometry (offline CustomPainter)
          Positioned.fill(
            child: IgnorePointer(
              child: CustomPaint(
                painter: _OrbitalBackdropPainter(
                  accent: c.accentFill,
                  border: c.border,
                  isDark: isDark,
                ),
              ),
            ),
          ),

          SafeArea(
            child: LayoutBuilder(
              builder: (context, constraints) => SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(
                  AppSpace.x5,
                  AppSpace.x2,
                  AppSpace.x5,
                  AppSpace.x4,
                ),
                child: ConstrainedBox(
                  constraints: BoxConstraints(
                    minHeight: math.max(0, constraints.maxHeight - AppSpace.x6),
                    maxWidth: 460,
                  ),
                  child: Center(
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        // Minimal top bar: quiet security indicator + circular theme toggle
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Container(
                                  width: 7,
                                  height: 7,
                                  decoration: BoxDecoration(
                                    color: c.ok,
                                    shape: BoxShape.circle,
                                  ),
                                ),
                                const SizedBox(width: AppSpace.x2),
                                Text(
                                  'Encrypted session',
                                  style: text.labelMedium?.copyWith(
                                    color: c.textSecondary,
                                    letterSpacing: 0.2,
                                  ),
                                ),
                              ],
                            ),
                            Material(
                              color: c.bgSurface.withValues(alpha: isDark ? 0.85 : 0.92),
                              shape: CircleBorder(
                                side: BorderSide(color: c.border),
                              ),
                              clipBehavior: Clip.antiAlias,
                              child: IconButton(
                                tooltip: isDark ? 'Switch to Light theme' : 'Switch to Dark theme',
                                onPressed: _cycleTheme,
                                constraints: const BoxConstraints(
                                  minWidth: 42,
                                  minHeight: 42,
                                ),
                                icon: Icon(
                                  isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
                                  size: 20,
                                  color: c.textSecondary,
                                ),
                              ),
                            ),
                          ],
                        ),

                        // Hero brand centerpiece nestled in orbital rings
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: AppSpace.x8),
                          child: Column(
                            children: [
                              Container(
                                width: 92,
                                height: 92,
                                decoration: BoxDecoration(
                                  color: const Color(0xFF7E03E6),
                                  shape: BoxShape.circle,
                                  border: Border.all(
                                    color: Colors.white.withValues(alpha: isDark ? 0.16 : 0.9),
                                    width: 3,
                                  ),
                                  boxShadow: [
                                    BoxShadow(
                                      color: c.accentFill.withValues(alpha: isDark ? 0.42 : 0.28),
                                      blurRadius: 34,
                                      offset: const Offset(0, 12),
                                    ),
                                  ],
                                ),
                                clipBehavior: Clip.antiAlias,
                                child: Image.asset(
                                  'assets/branding/orbinms-icon.png',
                                  fit: BoxFit.cover,
                                  errorBuilder: (_, _, _) => const Icon(
                                    Icons.hub_outlined,
                                    size: 44,
                                    color: Colors.white,
                                  ),
                                ),
                              ),
                              const SizedBox(height: AppSpace.x5),
                              RichText(
                                text: TextSpan(
                                  style: text.displaySmall?.copyWith(
                                    fontSize: 36,
                                    fontWeight: FontWeight.w800,
                                    letterSpacing: -1.0,
                                  ),
                                  children: [
                                    TextSpan(text: 'Orbi', style: TextStyle(color: c.textPrimary)),
                                    TextSpan(text: 'NMS', style: TextStyle(color: c.accentText)),
                                  ],
                                ),
                              ),
                              const SizedBox(height: AppSpace.x2),
                              Text(
                                'Network Operations, Everywhere',
                                style: text.bodyLarge?.copyWith(
                                  color: c.textSecondary,
                                  fontWeight: FontWeight.w400,
                                ),
                                textAlign: TextAlign.center,
                              ),
                            ],
                          ),
                        ),

                        // Bottom-anchored ergonomic action deck
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (auth.revokedMessage != null && auth.revokedMessage!.isNotEmpty) ...[
                              Container(
                                padding: const EdgeInsets.all(AppSpace.x3),
                                margin: const EdgeInsets.only(bottom: AppSpace.x3),
                                decoration: BoxDecoration(
                                  color: c.warnSoft,
                                  borderRadius: AppRadius.mdAll,
                                  border: Border.all(color: c.warnBorder),
                                ),
                                child: Row(
                                  children: [
                                    Icon(Icons.info_outline_rounded, size: 18, color: c.warnText),
                                    const SizedBox(width: AppSpace.x2),
                                    Expanded(
                                      child: Text(
                                        auth.revokedMessage!,
                                        style: text.bodySmall?.copyWith(color: c.warnText),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],

                            Container(
                              padding: const EdgeInsets.all(AppSpace.x5),
                              decoration: BoxDecoration(
                                color: c.bgSurface.withValues(alpha: isDark ? 0.92 : 0.96),
                                borderRadius: const BorderRadius.all(Radius.circular(24)),
                                border: Border.all(color: c.borderStrong),
                                boxShadow: [
                                  BoxShadow(
                                    color: Colors.black.withValues(alpha: isDark ? 0.35 : 0.06),
                                    blurRadius: 28,
                                    offset: const Offset(0, 10),
                                  ),
                                ],
                              ),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  Text(
                                    'Pair this device',
                                    style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700),
                                    textAlign: TextAlign.center,
                                  ),
                                  const SizedBox(height: 4),
                                  Text(
                                    'Scan your QR in Web Portal > Mobile App',
                                    style: text.bodySmall?.copyWith(color: c.textMuted),
                                    textAlign: TextAlign.center,
                                  ),
                                  const SizedBox(height: AppSpace.x5),

                                  // Primary CTA: Scan QR Code
                                  AppButton(
                                    label: 'Scan QR Code',
                                    icon: Icons.qr_code_scanner_rounded,
                                    loading: auth.isBusy && !_showManualCode,
                                    expand: true,
                                    onPressed: auth.isBusy ? null : _scanQr,
                                  ),
                                  const SizedBox(height: AppSpace.x2),

                                  // Secondary CTA: Manual code toggle
                                  AppButton(
                                    label: _showManualCode ? 'Hide manual code' : 'Enter code manually',
                                    variant: AppButtonVariant.secondary,
                                    icon: _showManualCode
                                        ? Icons.expand_less_rounded
                                        : Icons.keyboard_outlined,
                                    expand: true,
                                    onPressed: () => setState(() => _showManualCode = !_showManualCode),
                                  ),

                                  AnimatedSize(
                                    duration: const Duration(milliseconds: 220),
                                    curve: Curves.easeOutCubic,
                                    child: _showManualCode
                                        ? Column(
                                            crossAxisAlignment: CrossAxisAlignment.stretch,
                                            children: [
                                              const SizedBox(height: AppSpace.x4),
                                              TextField(
                                                controller: _codeCtrl,
                                                autocorrect: false,
                                                enableSuggestions: false,
                                                textCapitalization: TextCapitalization.characters,
                                                textInputAction: TextInputAction.done,
                                                onSubmitted: (_) => _submitPairing(),
                                                inputFormatters: <TextInputFormatter>[
                                                  PairingCodeFormatter(
                                                    onExtractedServerUrl: (url) {
                                                      _serverUrl = url;
                                                    },
                                                  ),
                                                ],
                                                style: AppText.mono(
                                                  context,
                                                  size: 15,
                                                  weight: FontWeight.w600,
                                                ),
                                                decoration: InputDecoration(
                                                  labelText: 'Activation code',
                                                  hintText: 'ORBI-XXXX-XXXX',
                                                  suffixIcon: IconButton(
                                                    tooltip: 'Paste code or link',
                                                    onPressed: _pasteCode,
                                                    constraints: const BoxConstraints(
                                                      minWidth: AppSpace.tapMin,
                                                      minHeight: AppSpace.tapMin,
                                                    ),
                                                    icon: Icon(
                                                      Icons.content_paste_rounded,
                                                      color: c.accentText,
                                                    ),
                                                  ),
                                                ),
                                              ),
                                              const SizedBox(height: AppSpace.x3),
                                              AppButton(
                                                label: 'Activate Device',
                                                icon: Icons.check_circle_outline_rounded,
                                                loading: auth.isBusy,
                                                expand: true,
                                                onPressed: auth.isBusy ? null : _submitPairing,
                                              ),
                                            ],
                                          )
                                        : const SizedBox.shrink(),
                                  ),

                                  if (displayError != null && displayError.isNotEmpty) ...[
                                    const SizedBox(height: AppSpace.x3),
                                    Container(
                                      padding: const EdgeInsets.all(AppSpace.x3),
                                      decoration: BoxDecoration(
                                        color: c.errSoft,
                                        borderRadius: AppRadius.mdAll,
                                        border: Border.all(color: c.errBorder),
                                      ),
                                      child: Row(
                                        children: [
                                          Icon(Icons.error_outline_rounded, size: 18, color: c.errText),
                                          const SizedBox(width: AppSpace.x2),
                                          Expanded(
                                            child: Text(
                                              displayError,
                                              style: text.bodySmall?.copyWith(color: c.errText),
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),

                            const SizedBox(height: AppSpace.x3),

                            // Clean balanced secondary footer row (responsive Wrap — never overflows at 360px)
                            Wrap(
                              alignment: WrapAlignment.center,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              spacing: AppSpace.x2,
                              runSpacing: AppSpace.x1,
                              children: [
                                TextButton(
                                  onPressed: _openHelpSheet,
                                  style: TextButton.styleFrom(
                                    minimumSize: const Size(AppSpace.tapMin, 40),
                                    padding: const EdgeInsets.symmetric(horizontal: AppSpace.x2),
                                  ),
                                  child: Text(
                                    'Need a code?',
                                    style: text.labelLarge?.copyWith(color: c.textSecondary),
                                  ),
                                ),
                                Text(
                                  '|',
                                  style: text.bodySmall?.copyWith(color: c.borderStrong),
                                ),
                                TextButton(
                                  onPressed: _openOperatorLoginSheet,
                                  style: TextButton.styleFrom(
                                    minimumSize: const Size(AppSpace.tapMin, 40),
                                    padding: const EdgeInsets.symmetric(horizontal: AppSpace.x2),
                                  ),
                                  child: Text(
                                    'Operator sign-in',
                                    style: text.labelLarge?.copyWith(color: c.accentText),
                                  ),
                                ),
                              ],
                            ),

                            const SizedBox(height: AppSpace.x1),

                            Text(
                              'v${cfg.fullVersion}',
                              style: AppText.mono(context, size: 12, color: c.textMuted),
                              textAlign: TextAlign.center,
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Subtle tilted orbital rings and soft radial violet glow behind the brand hero.
class _OrbitalBackdropPainter extends CustomPainter {
  const _OrbitalBackdropPainter({
    required this.accent,
    required this.border,
    required this.isDark,
  });

  final Color accent;
  final Color border;
  final bool isDark;

  @override
  void paint(Canvas canvas, Size size) {
    final heroCenter = Offset(size.width * 0.5, size.height * 0.335);

    // Soft radial aura behind logo
    final auraRadius = size.width * 0.65;
    final auraPaint = Paint()
      ..shader = RadialGradient(
        colors: [
          accent.withValues(alpha: isDark ? 0.22 : 0.12),
          accent.withValues(alpha: 0.0),
        ],
      ).createShader(Rect.fromCircle(center: heroCenter, radius: auraRadius));
    canvas.drawCircle(heroCenter, auraRadius, auraPaint);

    // Concentric fine rings
    final ringPaint = Paint()
      ..color = border.withValues(alpha: isDark ? 0.45 : 0.7)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.0;

    for (final r in const <double>[88, 146, 210]) {
      canvas.drawCircle(heroCenter, r, ringPaint);
    }

    // Tilted Orbital Violet satellite ellipse
    canvas.save();
    canvas.translate(heroCenter.dx, heroCenter.dy);
    canvas.rotate(-0.24);
    final orbitPaint = Paint()
      ..color = accent.withValues(alpha: isDark ? 0.32 : 0.22)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.4;
    final orbitRect = Rect.fromCenter(center: Offset.zero, width: 256, height: 84);
    canvas.drawOval(orbitRect, orbitPaint);

    // Subtle telemetry satellite dots on the orbit
    final dotPaint = Paint()..color = accent.withValues(alpha: isDark ? 0.85 : 0.7);
    canvas.drawCircle(const Offset(128, 0), 3.8, dotPaint);
    canvas.drawCircle(const Offset(-112, 20), 2.8, dotPaint);
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant _OrbitalBackdropPainter old) =>
      old.accent != accent || old.border != border || old.isDark != isDark;
}

class _HelpStep extends StatelessWidget {
  const _HelpStep({
    required this.number,
    required this.title,
    required this.description,
    required this.color,
    required this.text,
  });

  final String number;
  final String title;
  final String description;
  final OrbiColors color;
  final TextTheme text;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: 28,
          height: 28,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: color.accentSoft,
            borderRadius: AppRadius.pill,
            border: Border.all(color: color.accentBorder),
          ),
          child: Text(number, style: text.labelMedium?.copyWith(color: color.accentText)),
        ),
        const SizedBox(width: AppSpace.x3),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: text.bodyLarge),
              const SizedBox(height: 2),
              Text(description, style: text.bodyMedium?.copyWith(color: color.textSecondary)),
            ],
          ),
        ),
      ],
    );
  }
}

class _EmergencyLoginSheet extends ConsumerStatefulWidget {
  const _EmergencyLoginSheet({required this.initialServerUrl});

  final String initialServerUrl;

  @override
  ConsumerState<_EmergencyLoginSheet> createState() => _EmergencyLoginSheetState();
}

class _EmergencyLoginSheetState extends ConsumerState<_EmergencyLoginSheet> {
  final TextEditingController _emailCtrl = TextEditingController();
  final TextEditingController _passwordCtrl = TextEditingController();
  final TextEditingController _totpCtrl = TextEditingController();

  bool _needsTotp = false;
  bool _obscurePassword = true;
  bool _submitting = false;
  String? _error;

  @override
  void dispose() {
    _emailCtrl.dispose();
    _passwordCtrl.dispose();
    _totpCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() {
      _submitting = true;
      _error = null;
    });
    final res = await ref.read(authProvider.notifier).emergencyLogin(
          serverUrl: widget.initialServerUrl,
          email: _emailCtrl.text,
          password: _passwordCtrl.text,
          totpCode: _needsTotp ? _totpCtrl.text : null,
        );
    if (!mounted) return;
    setState(() {
      _submitting = false;
      if (res.requiresTotp) {
        _needsTotp = true;
        _error = res.error;
      } else if (!res.ok) {
        _error = res.error;
      }
    });
    if (res.ok) {
      unawaited(ref.read(appHapticsProvider).success());
      Navigator.of(context).pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final inset = MediaQuery.viewInsetsOf(context).bottom;

    return Padding(
      padding: EdgeInsets.only(bottom: inset),
      child: Material(
        color: c.bgSurface,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.sheetTop,
          side: BorderSide(color: c.border),
        ),
        child: Padding(
          padding: const EdgeInsets.all(AppSpace.x5),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Operator Sign-In', style: text.titleMedium),
                          Text(
                            'Sign in with your OrbiNMS email & password.',
                            style: text.bodySmall,
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      tooltip: 'Close',
                      onPressed: () => Navigator.of(context).pop(),
                      constraints: const BoxConstraints(
                        minWidth: AppSpace.tapMin,
                        minHeight: AppSpace.tapMin,
                      ),
                      icon: Icon(Icons.close_rounded, color: c.textSecondary),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpace.x4),
                TextField(
                  controller: _emailCtrl,
                  autocorrect: false,
                  keyboardType: TextInputType.emailAddress,
                  textInputAction: TextInputAction.next,
                  decoration: const InputDecoration(
                    labelText: 'Email',
                    hintText: 'operator@company.com',
                  ),
                ),
                const SizedBox(height: AppSpace.x3),
                TextField(
                  controller: _passwordCtrl,
                  obscureText: _obscurePassword,
                  textInputAction: _needsTotp ? TextInputAction.next : TextInputAction.done,
                  onSubmitted: _needsTotp ? null : (_) => _submit(),
                  decoration: InputDecoration(
                    labelText: 'Password',
                    suffixIcon: IconButton(
                      tooltip: _obscurePassword ? 'Show password' : 'Hide password',
                      onPressed: () => setState(() => _obscurePassword = !_obscurePassword),
                      constraints: const BoxConstraints(
                        minWidth: AppSpace.tapMin,
                        minHeight: AppSpace.tapMin,
                      ),
                      icon: Icon(
                        _obscurePassword ? Icons.visibility_outlined : Icons.visibility_off_outlined,
                        color: c.textMuted,
                      ),
                    ),
                  ),
                ),
                if (_needsTotp) ...[
                  const SizedBox(height: AppSpace.x3),
                  TextField(
                    controller: _totpCtrl,
                    keyboardType: TextInputType.number,
                    maxLength: 6,
                    autofocus: true,
                    style: AppText.mono(context, size: 18, weight: FontWeight.w600),
                    decoration: const InputDecoration(
                      labelText: '2FA Authenticator Code',
                      hintText: '123456',
                      counterText: '',
                    ),
                  ),
                ],
                if (_error != null && _error!.isNotEmpty) ...[
                  const SizedBox(height: AppSpace.x3),
                  Text(_error!, style: text.bodyMedium?.copyWith(color: c.errText)),
                ],
                const SizedBox(height: AppSpace.x5),
                AppButton(
                  label: _needsTotp ? 'Verify & Sign In' : 'Sign In',
                  loading: _submitting,
                  expand: true,
                  onPressed: _submitting ? null : _submit,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
