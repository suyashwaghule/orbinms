import 'dart:async';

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
import 'auth_models.dart';
import 'pairing_code_formatter.dart';

class ActivationPage extends ConsumerStatefulWidget {
  const ActivationPage({super.key});

  @override
  ConsumerState<ActivationPage> createState() => _ActivationPageState();
}

class _ActivationPageState extends ConsumerState<ActivationPage> {
  final TextEditingController _codeCtrl = TextEditingController();
  final TextEditingController _serverCtrl = TextEditingController();
  final TextEditingController _deviceNameCtrl = TextEditingController();

  bool _showManualCode = false;
  bool _showAdvanced = false;
  bool _checkingServer = false;
  ServerCheckResult? _serverCheck;
  String? _localError;

  @override
  void initState() {
    super.initState();
    final cfg = ref.read(appConfigProvider);
    _serverCtrl.text = cfg.defaultServerUrl;
    unawaited(_populateDeviceName());
  }

  Future<void> _populateDeviceName() async {
    final name = await ref.read(deviceIdentityProvider).getReadableDeviceName();
    if (mounted && _deviceNameCtrl.text.isEmpty) {
      _deviceNameCtrl.text = name;
    }
  }

  @override
  void dispose() {
    _codeCtrl.dispose();
    _serverCtrl.dispose();
    _deviceNameCtrl.dispose();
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
        _serverCtrl.text = payload.serverUrl!;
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
      _localError = 'Scanned code is not an OrbiNMS activation QR. Use a code from Mobile App settings.';
    });
  }

  Future<void> _pasteCode() async {
    final clip = await Clipboard.getData('text/plain');
    final text = clip?.text?.trim() ?? '';
    if (!mounted || text.isEmpty) return;
    final parsed = QrPayloadParser.parse(text);
    if (parsed is QrPairingPayload) {
      if (parsed.serverUrl != null && parsed.serverUrl!.isNotEmpty) {
        _serverCtrl.text = parsed.serverUrl!;
      }
      _codeCtrl.text = parsed.code;
    } else {
      _codeCtrl.text = text;
    }
    unawaited(ref.read(appHapticsProvider).selection());
    setState(() => _localError = null);
  }

  Future<void> _testServer() async {
    setState(() {
      _checkingServer = true;
      _serverCheck = null;
    });
    final res = await ref.read(authProvider.notifier).testServer(_serverCtrl.text);
    if (!mounted) return;
    setState(() {
      _checkingServer = false;
      _serverCheck = res;
      if (res.ok) _serverCtrl.text = res.serverUrl;
    });
  }

  Future<void> _submitPairing() async {
    FocusScope.of(context).unfocus();
    setState(() => _localError = null);
    final ok = await ref.read(authProvider.notifier).pairWithCode(
          serverUrl: _serverCtrl.text,
          code: _codeCtrl.text,
          deviceName: _deviceNameCtrl.text,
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

  void _openEmergencyLoginSheet() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      builder: (_) => _EmergencyLoginSheet(
        initialServerUrl: _serverCtrl.text,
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
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) => SingleChildScrollView(
            padding: const EdgeInsets.all(AppSpace.x5),
            child: ConstrainedBox(
              constraints: BoxConstraints(
                minHeight: constraints.maxHeight - (AppSpace.x5 * 2),
                maxWidth: 460,
              ),
              child: Center(
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    // Top bar with pre-login theme toggle
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const StatusPill(
                          label: 'HTTPS Secured',
                          tone: OrbiTone.ok,
                          icon: Icons.lock_outline_rounded,
                        ),
                        IconButton(
                          tooltip: isDark ? 'Switch to Light theme' : 'Switch to Dark theme',
                          onPressed: _cycleTheme,
                          constraints: const BoxConstraints(
                            minWidth: AppSpace.tapMin,
                            minHeight: AppSpace.tapMin,
                          ),
                          icon: Icon(
                            isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
                            color: c.textSecondary,
                          ),
                        ),
                      ],
                    ),

                    const SizedBox(height: AppSpace.x6),

                    // Calm brand header
                    Column(
                      children: [
                        Container(
                          width: 72,
                          height: 72,
                          decoration: BoxDecoration(
                            color: c.bgSurface,
                            borderRadius: AppRadius.lgAll,
                            border: Border.all(color: c.borderStrong),
                          ),
                          clipBehavior: Clip.antiAlias,
                          child: Image.asset(
                            'assets/branding/orbinms-icon.png',
                            fit: BoxFit.cover,
                            errorBuilder: (_, _, _) => Icon(
                              Icons.hub_outlined,
                              size: 36,
                              color: c.accentText,
                            ),
                          ),
                        ),
                        const SizedBox(height: AppSpace.x4),
                        Text('OrbiNMS', style: text.displaySmall),
                        const SizedBox(height: AppSpace.x1),
                        Text(
                          'Field & On-Call Network Operations',
                          style: text.bodyMedium?.copyWith(color: c.textSecondary),
                          textAlign: TextAlign.center,
                        ),
                      ],
                    ),

                    const SizedBox(height: AppSpace.x6),

                    // Revoked session notice (when bounced from active session)
                    if (auth.revokedMessage != null && auth.revokedMessage!.isNotEmpty) ...[
                      StatusCard(
                        tone: OrbiTone.warn,
                        padding: const EdgeInsets.all(AppSpace.x3),
                        child: Row(
                          children: [
                            Icon(Icons.info_outline_rounded, size: 18, color: c.warnText),
                            const SizedBox(width: AppSpace.x2),
                            Expanded(
                              child: Text(
                                auth.revokedMessage!,
                                style: text.bodyMedium?.copyWith(color: c.warnText),
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: AppSpace.x4),
                    ],

                    // Primary pairing card
                    StatusCard(
                      padding: const EdgeInsets.all(AppSpace.x5),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            'Pair this device',
                            style: text.titleMedium,
                          ),
                          const SizedBox(height: AppSpace.x1),
                          Text(
                            'Scan the activation QR shown in OrbiNMS Web Portal > Mobile App.',
                            style: text.bodyMedium?.copyWith(color: c.textSecondary),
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

                          // Secondary toggle: Enter code manually
                          AppButton(
                            label: _showManualCode ? 'Hide manual code' : 'Enter code manually',
                            variant: AppButtonVariant.ghost,
                            icon: _showManualCode ? Icons.expand_less_rounded : Icons.keyboard_outlined,
                            expand: true,
                            onPressed: () => setState(() => _showManualCode = !_showManualCode),
                          ),

                          if (_showManualCode) ...[
                            const SizedBox(height: AppSpace.x3),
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
                                    _serverCtrl.text = url;
                                  },
                                ),
                              ],
                              style: AppText.mono(context, size: 15, weight: FontWeight.w600),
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
                                  icon: Icon(Icons.content_paste_rounded, color: c.accentText),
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
                                      style: text.bodyMedium?.copyWith(color: c.errText),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ],

                          const SizedBox(height: AppSpace.x2),
                          Divider(color: c.border, height: AppSpace.x5),

                          // Collapsed Advanced server & device name section
                          InkWell(
                            borderRadius: AppRadius.mdAll,
                            onTap: () => setState(() => _showAdvanced = !_showAdvanced),
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(minHeight: AppSpace.tapMin),
                              child: Row(
                                children: [
                                  Icon(Icons.tune_rounded, size: 18, color: c.textMuted),
                                  const SizedBox(width: AppSpace.x2),
                                  Expanded(
                                    child: Text(
                                      'Advanced (Server URL & Device Name)',
                                      style: text.labelLarge?.copyWith(color: c.textSecondary),
                                    ),
                                  ),
                                  Icon(
                                    _showAdvanced ? Icons.expand_less_rounded : Icons.expand_more_rounded,
                                    color: c.textMuted,
                                  ),
                                ],
                              ),
                            ),
                          ),
                          if (_showAdvanced) ...[
                            const SizedBox(height: AppSpace.x3),
                            TextField(
                              controller: _serverCtrl,
                              autocorrect: false,
                              enableSuggestions: false,
                              keyboardType: TextInputType.url,
                              style: AppText.mono(context, size: 13),
                              decoration: const InputDecoration(
                                labelText: 'Server URL (HTTPS)',
                                hintText: 'https://orbi.example.com',
                              ),
                            ),
                            const SizedBox(height: AppSpace.x2),
                            Align(
                              alignment: Alignment.centerLeft,
                              child: AppButton(
                                label: 'Test Connection',
                                variant: AppButtonVariant.secondary,
                                icon: Icons.wifi_tethering_rounded,
                                loading: _checkingServer,
                                onPressed: _checkingServer ? null : _testServer,
                              ),
                            ),
                            if (_serverCheck != null) ...[
                              const SizedBox(height: AppSpace.x2),
                              Text(
                                _serverCheck!.message,
                                style: text.bodySmall?.copyWith(
                                  color: _serverCheck!.ok ? c.okText : c.errText,
                                ),
                              ),
                            ],
                            const SizedBox(height: AppSpace.x3),
                            TextField(
                              controller: _deviceNameCtrl,
                              textCapitalization: TextCapitalization.words,
                              decoration: const InputDecoration(
                                labelText: 'Device name',
                                hintText: 'e.g. Pixel 8 Field NOC',
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),

                    const SizedBox(height: AppSpace.x4),

                    // Subtle secondary links
                    Wrap(
                      alignment: WrapAlignment.spaceBetween,
                      spacing: AppSpace.x2,
                      runSpacing: AppSpace.x1,
                      children: [
                        TextButton(
                          onPressed: _openHelpSheet,
                          style: TextButton.styleFrom(
                            minimumSize: const Size(AppSpace.tapMin, AppSpace.tapMin),
                          ),
                          child: Text(
                            'Where is my code?',
                            style: text.labelLarge?.copyWith(color: c.textSecondary),
                          ),
                        ),
                        TextButton(
                          onPressed: _openEmergencyLoginSheet,
                          style: TextButton.styleFrom(
                            minimumSize: const Size(AppSpace.tapMin, AppSpace.tapMin),
                          ),
                          child: Text(
                            'Operator sign-in',
                            style: text.labelLarge?.copyWith(color: c.accentText),
                          ),
                        ),
                      ],
                    ),

                    const SizedBox(height: AppSpace.x2),

                    Text(
                      'OrbiNMS Mobile v${cfg.fullVersion}',
                      style: text.bodySmall,
                      textAlign: TextAlign.center,
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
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
                            'Emergency fallback using email & password.',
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
