import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/config/app_config.dart';
import '../../core/errors/app_failure.dart';
import '../../core/native/biometric_guard.dart';
import '../../core/native/diagnostics_log.dart';
import '../../core/native/haptics.dart';
import '../../core/native/push_service.dart';
import '../../core/native/security_channel.dart';
import '../../core/router/app_router.dart';
import '../../core/storage/cache_store.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import '../auth/auth_controller.dart';
import '../network/network_controller.dart';
import '../network/network_models.dart';
import 'settings_preferences.dart';
import 'settings_repository.dart';

class SettingsPage extends ConsumerStatefulWidget {
  const SettingsPage({super.key});

  @override
  ConsumerState<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends ConsumerState<SettingsPage> {
  List<PairedDeviceItem> _paired = const <PairedDeviceItem>[];
  bool _loadingPaired = true;
  String? _pairedError;
  bool _syncingPush = false;

  int? _apiLatencyMs;
  bool _probingLatency = false;
  DateTime? _lastProbeAt;
  bool? _notifPermission;

  MobileAppInfo? _appInfo;
  bool _checkingUpdate = false;
  String? _updateError;

  @override
  void initState() {
    super.initState();
    unawaited(_loadInitial());
  }

  Future<void> _loadInitial() async {
    await Future.wait([
      _loadPaired(),
      _loadDiagnosticsMeta(),
    ]);
  }

  Future<void> _loadDiagnosticsMeta() async {
    final perm = await ref.read(settingsRepositoryProvider).checkNotificationPermission();
    if (mounted) {
      setState(() => _notifPermission = perm);
    }
  }

  Future<void> _loadPaired() async {
    setState(() {
      _loadingPaired = true;
      _pairedError = null;
    });
    try {
      final list = await ref.read(settingsRepositoryProvider).fetchPairedDevices();
      if (mounted) {
        setState(() {
          _paired = list;
          _loadingPaired = false;
        });
      }
    } on AppFailure catch (e) {
      if (mounted) {
        setState(() {
          _pairedError = e.message;
          _loadingPaired = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _pairedError = 'Unable to load paired devices.';
          _loadingPaired = false;
        });
      }
    }
  }

  Future<void> _syncPushPrefs({
    required String severity,
    required bool quietEnabled,
    required String quietStart,
    required String quietEnd,
  }) async {
    setState(() => _syncingPush = true);
    final ok = await ref.read(pushServiceProvider).updatePreferences(
          minSeverity: severity,
          quietHoursEnabled: quietEnabled,
          quietHoursStart: quietStart,
          quietHoursEnd: quietEnd,
        );
    if (!mounted) return;
    setState(() => _syncingPush = false);
    if (ok) {
      AppSnack.showSuccess(context, 'Push preferences synced');
    } else {
      AppSnack.showInfo(context, 'Saved locally; backend sync will retry when online');
    }
  }

  Future<void> _pickQuietTime({required bool isStart}) async {
    final prefs = ref.read(appPreferencesProvider);
    final current = isStart ? prefs.quietHoursStart : prefs.quietHoursEnd;
    final parts = current.split(':');
    final initial = TimeOfDay(
      hour: (int.tryParse(parts.first) ?? (isStart ? 23 : 7)).clamp(0, 23),
      minute: (parts.length > 1 ? (int.tryParse(parts[1]) ?? 0) : 0).clamp(0, 59),
    );
    final picked = await showTimePicker(context: context, initialTime: initial);
    if (picked == null || !mounted) return;
    final formatted =
        '${picked.hour.toString().padLeft(2, '0')}:${picked.minute.toString().padLeft(2, '0')}';
    final ctrl = ref.read(appPreferencesProvider.notifier);
    await ctrl.setQuietHours(
      start: isStart ? formatted : null,
      end: isStart ? null : formatted,
    );
    final updated = ref.read(appPreferencesProvider);
    unawaited(_syncPushPrefs(
      severity: updated.pushSeverity,
      quietEnabled: updated.quietHoursEnabled,
      quietStart: updated.quietHoursStart,
      quietEnd: updated.quietHoursEnd,
    ));
  }

  Future<void> _probeLatency() async {
    setState(() => _probingLatency = true);
    try {
      final ms = await ref.read(settingsRepositoryProvider).probeApiLatencyMs();
      if (mounted) {
        setState(() {
          _apiLatencyMs = ms;
          _lastProbeAt = DateTime.now();
          _probingLatency = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _apiLatencyMs = null;
          _probingLatency = false;
        });
        AppSnack.showError(context, 'API ping failed. Check connectivity.');
      }
    }
  }

  Future<void> _clearCache() async {
    final ok = await AppBottomSheet.confirm(
      context: context,
      title: 'Clear Offline Cache?',
      message: 'Removes cached fleet snapshots and metrics from disk. Your session stays active.',
      confirmLabel: 'Clear Cache',
      danger: true,
    );
    if (!ok || !mounted) return;
    await ref.read(cacheStoreProvider).clearAll();
    if (!mounted) return;
    setState(() {});
    AppSnack.showSuccess(context, 'Offline cache cleared');
  }

  Future<void> _exportDiagnostics() async {
    final cfg = ref.read(appConfigProvider);
    final auth = ref.read(authProvider);
    final text = ref.read(diagnosticsLogProvider).exportText(
          appVersion: cfg.fullVersion,
          deviceLabel: auth.deviceName,
        );
    await SharePlus.instance.share(
      ShareParams(text: text, subject: 'OrbiNMS Diagnostics Log'),
    );
  }

  Future<void> _revokeDevice(PairedDeviceItem dev) async {
    final ok = await AppBottomSheet.confirm(
      context: context,
      title: 'Revoke Device?',
      message: 'Force "${dev.deviceName}" to sign in or re-pair immediately.',
      confirmLabel: 'Revoke',
      danger: true,
    );
    if (!ok || !mounted) return;
    try {
      await ref.read(settingsRepositoryProvider).revokePairedDevice(dev.id);
      if (!mounted) return;
      AppSnack.showSuccess(context, 'Revoked ${dev.deviceName}');
      unawaited(_loadPaired());
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Failed to revoke device.');
    }
  }

  Future<void> _revokeAllOthers() async {
    final currentName = (ref.read(authProvider).deviceName ?? '').trim().toLowerCase();
    final others = _paired
        .where((d) => currentName.isEmpty || d.deviceName.trim().toLowerCase() != currentName)
        .map((d) => d.id)
        .toList();
    if (others.isEmpty) {
      AppSnack.showInfo(context, 'No other paired devices to revoke.');
      return;
    }
    final ok = await AppBottomSheet.confirm(
      context: context,
      title: 'Revoke All Others?',
      message: 'This revokes ${others.length} other paired device session(s).',
      confirmLabel: 'Revoke ${others.length}',
      danger: true,
    );
    if (!ok || !mounted) return;
    final res = await ref.read(settingsRepositoryProvider).revokeManyDevices(others);
    if (!mounted) return;
    AppSnack.showInfo(context, 'Revoked ${res.revoked}, failed ${res.failed}.');
    unawaited(_loadPaired());
  }

  Future<void> _checkUpdates() async {
    setState(() {
      _checkingUpdate = true;
      _updateError = null;
    });
    try {
      final info = await ref.read(settingsRepositoryProvider).fetchAppInfo();
      if (mounted) {
        setState(() {
          _appInfo = info;
          _checkingUpdate = false;
        });
      }
    } on AppFailure catch (e) {
      if (mounted) {
        setState(() {
          _updateError = e.message;
          _checkingUpdate = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _updateError = 'Could not check for updates.';
          _checkingUpdate = false;
        });
      }
    }
  }

  String _formatCacheSize(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(2)} MB';
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final prefs = ref.watch(appPreferencesProvider);
    final bio = ref.watch(biometricGuardProvider);
    final flagSecure = ref.watch(flagSecureProvider);
    final themePreset = ref.watch(themePresetProvider);
    final hapticsOn = ref.watch(hapticsEnabledProvider);
    final isCompact = ref.watch(networkProvider).density == FleetDensity.compact;
    final pushReady = ref.watch(pushServiceProvider).isFirebaseReady;
    final cache = ref.watch(cacheStoreProvider);
    final diagCount = ref.watch(diagnosticsLogProvider).length;
    final cfg = ref.watch(appConfigProvider);
    final auth = ref.watch(authProvider);

    final hasUpdate = _appInfo != null &&
        compareSemver(cfg.appVersion, _appInfo!.latestVersion) < 0;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(title: const Text('Settings & Diagnostics')),
      body: ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          // --- Notifications & Push ---
          _SectionHeader(title: 'Notifications & Push', trailing: _syncingPush ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : null),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('Minimum Push Severity', style: text.labelMedium),
                const SizedBox(height: AppSpace.x2),
                AppFilterChips<String>(
                  padding: EdgeInsets.zero,
                  selected: prefs.pushSeverity,
                  onSelected: (sev) async {
                    await ref.read(appPreferencesProvider.notifier).setPushSeverity(sev);
                    unawaited(_syncPushPrefs(
                      severity: sev,
                      quietEnabled: prefs.quietHoursEnabled,
                      quietStart: prefs.quietHoursStart,
                      quietEnd: prefs.quietHoursEnd,
                    ));
                  },
                  items: const [
                    AppChipItem(value: 'CRITICAL', label: 'Critical', tone: OrbiTone.err),
                    AppChipItem(value: 'WARNING', label: 'Warning+', tone: OrbiTone.warn),
                    AppChipItem(value: 'ALL', label: 'All', tone: OrbiTone.info),
                  ],
                ),
                const Divider(height: AppSpace.x5),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Quiet Hours'),
                  subtitle: Text(
                    'Critical alerts always bypass quiet hours.',
                    style: text.bodySmall,
                  ),
                  value: prefs.quietHoursEnabled,
                  onChanged: (enabled) async {
                    await ref.read(appPreferencesProvider.notifier).setQuietHours(enabled: enabled);
                    unawaited(_syncPushPrefs(
                      severity: prefs.pushSeverity,
                      quietEnabled: enabled,
                      quietStart: prefs.quietHoursStart,
                      quietEnd: prefs.quietHoursEnd,
                    ));
                  },
                ),
                Opacity(
                  opacity: prefs.quietHoursEnabled ? 1.0 : 0.45,
                  child: Row(
                    children: [
                      Expanded(
                        child: AppButton(
                          label: 'Start ${prefs.quietHoursStart}',
                          variant: AppButtonVariant.secondary,
                          icon: Icons.bedtime_outlined,
                          onPressed: prefs.quietHoursEnabled
                              ? () => unawaited(_pickQuietTime(isStart: true))
                              : null,
                        ),
                      ),
                      const SizedBox(width: AppSpace.x2),
                      Expanded(
                        child: AppButton(
                          label: 'End ${prefs.quietHoursEnd}',
                          variant: AppButtonVariant.secondary,
                          icon: Icons.wb_sunny_outlined,
                          onPressed: prefs.quietHoursEnabled
                              ? () => unawaited(_pickQuietTime(isStart: false))
                              : null,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),

          const SizedBox(height: AppSpace.x5),

          // --- Security & Lock ---
          const _SectionHeader(title: 'Security & App Lock'),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Biometric Lock'),
                  subtitle: Text(
                    'Require fingerprint, face, or device PIN on launch and resume.',
                    style: text.bodySmall,
                  ),
                  value: bio.isEnabled,
                  onChanged: (v) => unawaited(ref.read(biometricGuardProvider.notifier).setEnabled(v)),
                ),
                if (bio.errorMessage != null) ...[
                  Text(bio.errorMessage!, style: text.bodySmall?.copyWith(color: c.errText)),
                  const SizedBox(height: AppSpace.x2),
                ],
                Opacity(
                  opacity: bio.isEnabled ? 1.0 : 0.45,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Auto-Lock Timing', style: text.labelMedium),
                      const SizedBox(height: AppSpace.x2),
                      Wrap(
                        spacing: AppSpace.x2,
                        runSpacing: AppSpace.x1,
                        children: [
                          for (final g in BiometricGrace.values)
                            ChoiceChip(
                              label: Text(g.label),
                              selected: BiometricGrace.fromSeconds(bio.graceSeconds) == g,
                              onSelected: bio.isEnabled
                                  ? (_) => unawaited(ref.read(biometricGuardProvider.notifier).setGrace(g))
                                  : null,
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
                const Divider(height: AppSpace.x5),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Screen Privacy (FLAG_SECURE)'),
                  subtitle: Text(
                    'Blocks screenshots and app-switcher previews on Android.',
                    style: text.bodySmall,
                  ),
                  value: flagSecure,
                  onChanged: (v) => unawaited(ref.read(flagSecureProvider.notifier).setEnabled(v)),
                ),
              ],
            ),
          ),

          const SizedBox(height: AppSpace.x5),

          // --- Appearance & Field Preferences ---
          const _SectionHeader(title: 'Appearance & Field Controls'),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('Theme', style: text.labelMedium),
                const SizedBox(height: AppSpace.x2),
                Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x1,
                  children: [
                    for (final preset in const [
                      (AppThemePreset.dark, 'Dark'),
                      (AppThemePreset.light, 'Light'),
                      (AppThemePreset.amoled, 'AMOLED'),
                      (AppThemePreset.sunlight, 'Sunlight'),
                      (AppThemePreset.system, 'System'),
                    ])
                      ChoiceChip(
                        label: Text(preset.$2),
                        selected: themePreset == preset.$1,
                        onSelected: (_) => unawaited(ref.read(themePresetProvider.notifier).setPreset(preset.$1)),
                      ),
                  ],
                ),
                const Divider(height: AppSpace.x5),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Compact NOC Density'),
                  subtitle: Text('Show more devices per screen in Network Fleet.', style: text.bodySmall),
                  value: isCompact,
                  onChanged: (_) => unawaited(ref.read(networkProvider.notifier).toggleDensity()),
                ),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Haptic Feedback'),
                  subtitle: Text('Tactile ticks for splice gain, chips, and confirms.', style: text.bodySmall),
                  value: hapticsOn,
                  onChanged: (v) => unawaited(ref.read(hapticsEnabledProvider.notifier).setEnabled(v)),
                ),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Data Saver Mode'),
                  subtitle: Text('Prefer cached reads on weak rural mobile links.', style: text.bodySmall),
                  value: prefs.dataSaver,
                  onChanged: (v) => unawaited(ref.read(appPreferencesProvider.notifier).setDataSaver(v)),
                ),
                const Divider(height: AppSpace.x4),
                Text('Temperature Unit', style: text.labelMedium),
                const SizedBox(height: AppSpace.x2),
                Wrap(
                  spacing: AppSpace.x2,
                  children: [
                    for (final u in TempUnit.values)
                      ChoiceChip(
                        label: Text('${u.label} (${u.symbol})'),
                        selected: prefs.tempUnit == u,
                        onSelected: (_) => unawaited(ref.read(appPreferencesProvider.notifier).setTempUnit(u)),
                      ),
                  ],
                ),
                const SizedBox(height: AppSpace.x3),
                Text('Display Timezone', style: text.labelMedium),
                const SizedBox(height: AppSpace.x2),
                Wrap(
                  spacing: AppSpace.x2,
                  children: [
                    for (final tz in DisplayTimezone.values)
                      ChoiceChip(
                        label: Text(tz.label),
                        selected: prefs.timezone == tz,
                        onSelected: (_) => unawaited(ref.read(appPreferencesProvider.notifier).setTimezone(tz)),
                      ),
                  ],
                ),
              ],
            ),
          ),

          const SizedBox(height: AppSpace.x5),

          // --- Diagnostics & Storage ---
          const _SectionHeader(title: 'Diagnostics & Storage'),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                MetricStrip(
                  items: [
                    MetricStripItem(
                      label: 'API Latency',
                      value: _apiLatencyMs != null ? '$_apiLatencyMs ms' : '--',
                      tone: _apiLatencyMs == null
                          ? OrbiTone.neutral
                          : (_apiLatencyMs! < 300 ? OrbiTone.ok : OrbiTone.warn),
                    ),
                    MetricStripItem(
                      label: 'Cache Size',
                      value: _formatCacheSize(cache.totalBytes),
                    ),
                    MetricStripItem(
                      label: 'Diag Logs',
                      value: '$diagCount',
                    ),
                  ],
                ),
                const SizedBox(height: AppSpace.x3),
                _KeyValRow(
                  label: 'Last Ping',
                  value: _lastProbeAt != null
                      ? '${_lastProbeAt!.hour.toString().padLeft(2, '0')}:${_lastProbeAt!.minute.toString().padLeft(2, '0')}:${_lastProbeAt!.second.toString().padLeft(2, '0')}'
                      : '--',
                ),
                const SizedBox(height: AppSpace.x2),
                _KeyValRow(
                  label: 'FCM Push Registration',
                  value: pushReady ? 'Configured' : 'Unavailable',
                  pillTone: pushReady ? OrbiTone.ok : OrbiTone.warn,
                ),
                const SizedBox(height: AppSpace.x2),
                _KeyValRow(
                  label: 'Notification Permission',
                  value: _notifPermission == null
                      ? 'Unknown'
                      : (_notifPermission! ? 'Granted' : 'Denied'),
                  pillTone: _notifPermission == true
                      ? OrbiTone.ok
                      : (_notifPermission == false ? OrbiTone.err : OrbiTone.neutral),
                ),
                const SizedBox(height: AppSpace.x3),
                Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x2,
                  children: [
                    AppButton(
                      label: 'Ping API',
                      variant: AppButtonVariant.secondary,
                      icon: Icons.network_check_rounded,
                      loading: _probingLatency,
                      onPressed: _probingLatency ? null : _probeLatency,
                    ),
                    AppButton(
                      label: 'Export Debug Log',
                      variant: AppButtonVariant.secondary,
                      icon: Icons.share_outlined,
                      onPressed: () => unawaited(_exportDiagnostics()),
                    ),
                    AppButton(
                      label: 'Clear Cache',
                      variant: AppButtonVariant.danger,
                      icon: Icons.delete_sweep_outlined,
                      onPressed: () => unawaited(_clearCache()),
                    ),
                  ],
                ),
                if (kDebugMode) ...[
                  const SizedBox(height: AppSpace.x3),
                  AppButton(
                    label: 'Open Design Gallery (Debug)',
                    variant: AppButtonVariant.secondary,
                    icon: Icons.palette_outlined,
                    expand: true,
                    onPressed: () => unawaited(context.push(AppRoutes.gallery)),
                  ),
                ],
              ],
            ),
          ),

          const SizedBox(height: AppSpace.x5),

          // --- Paired Devices ---
          _SectionHeader(
            title: 'Paired Devices (${_paired.length})',
            trailing: _paired.length > 1
                ? TextButton(
                    onPressed: () => unawaited(_revokeAllOthers()),
                    child: Text('Revoke All Others', style: TextStyle(color: c.errText)),
                  )
                : null,
          ),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x3),
            child: _loadingPaired
                ? const SkeletonShimmer(height: 64)
                : _pairedError != null
                    ? ErrorState(message: _pairedError!, onRetry: _loadPaired)
                    : _paired.isEmpty
                        ? const EmptyState(
                            icon: Icons.devices_rounded,
                            title: 'No paired devices',
                            message: 'Activated mobile sessions appear here.',
                          )
                        : Column(
                            children: [
                              for (var i = 0; i < _paired.length; i++) ...[
                                if (i > 0) Divider(color: c.border, height: AppSpace.x3),
                                Row(
                                  children: [
                                    Icon(Icons.phone_android_rounded, color: c.accentText, size: 20),
                                    const SizedBox(width: AppSpace.x3),
                                    Expanded(
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: [
                                          Text(_paired[i].deviceName, style: text.bodyMedium?.copyWith(color: c.textPrimary)),
                                          Text(
                                            '${_paired[i].appVersion.isNotEmpty ? 'v${_paired[i].appVersion}  |  ' : ''}${_paired[i].ipAddress.isNotEmpty ? _paired[i].ipAddress : _paired[i].platform}',
                                            style: AppText.mono(context, size: 11, color: c.textMuted),
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                          ),
                                          if (_paired[i].lastActiveAt.isNotEmpty)
                                            Text(
                                              'Last active: ${_paired[i].lastActiveAt}',
                                              style: text.bodySmall,
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                            ),
                                        ],
                                      ),
                                    ),
                                    TextButton(
                                      onPressed: () => unawaited(_revokeDevice(_paired[i])),
                                      child: Text('Revoke', style: TextStyle(color: c.errText)),
                                    ),
                                  ],
                                ),
                              ],
                            ],
                          ),
          ),

          const SizedBox(height: AppSpace.x5),

          // --- About & Updates ---
          const _SectionHeader(title: 'About & Updates'),
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _KeyValRow(label: 'Installed Version', value: 'v${cfg.fullVersion}'),
                const SizedBox(height: AppSpace.x2),
                _KeyValRow(label: 'Server', value: auth.serverUrl),
                const SizedBox(height: AppSpace.x3),
                AppButton(
                  label: 'Check for Updates',
                  variant: AppButtonVariant.secondary,
                  icon: Icons.system_update_rounded,
                  loading: _checkingUpdate,
                  expand: true,
                  onPressed: _checkingUpdate ? null : _checkUpdates,
                ),
                if (_updateError != null) ...[
                  const SizedBox(height: AppSpace.x2),
                  Text(_updateError!, style: text.bodySmall?.copyWith(color: c.errText)),
                ],
                if (_appInfo != null) ...[
                  const SizedBox(height: AppSpace.x3),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('Latest: v${_appInfo!.latestVersion}', style: text.bodyMedium),
                      StatusPill(
                        label: hasUpdate ? 'UPDATE AVAILABLE' : 'UP TO DATE',
                        tone: hasUpdate ? OrbiTone.accent : OrbiTone.ok,
                        compact: true,
                      ),
                    ],
                  ),
                  if (_appInfo!.releaseNotes != null && _appInfo!.releaseNotes!.isNotEmpty) ...[
                    const SizedBox(height: AppSpace.x2),
                    Text(_appInfo!.releaseNotes!, style: text.bodySmall),
                  ],
                  if (_appInfo!.sha256 != null && _appInfo!.sha256!.isNotEmpty) ...[
                    const SizedBox(height: AppSpace.x2),
                    InkWell(
                      onTap: () async {
                        await Clipboard.setData(ClipboardData(text: _appInfo!.sha256!));
                        if (context.mounted) AppSnack.showSuccess(context, 'Copied SHA-256');
                      },
                      child: Text(
                        'SHA-256: ${_appInfo!.sha256}',
                        style: AppText.mono(context, size: 11, color: c.textMuted),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ],
                  if (hasUpdate && _appInfo!.hasHttpsDownload) ...[
                    const SizedBox(height: AppSpace.x3),
                    AppButton(
                      label: _appInfo!.apkSizeMb != null
                          ? 'Download APK (${_appInfo!.apkSizeMb!.toStringAsFixed(1)} MB)'
                          : 'Download APK (HTTPS)',
                      icon: Icons.download_rounded,
                      expand: true,
                      onPressed: () async {
                        final uri = Uri.parse(_appInfo!.downloadUrl!);
                        await launchUrl(uri, mode: LaunchMode.externalApplication);
                      },
                    ),
                  ],
                ],
              ],
            ),
          ),

          const SizedBox(height: AppSpace.x5),
          AppButton(
            label: 'Sign Out',
            variant: AppButtonVariant.danger,
            icon: Icons.logout_rounded,
            expand: true,
            onPressed: () async {
              final ok = await AppBottomSheet.confirm(
                context: context,
                title: 'Sign Out?',
                message: 'Revokes this device session, unregisters push alerts, and clears cached data.',
                confirmLabel: 'Sign Out',
                danger: true,
              );
              if (ok) unawaited(ref.read(authProvider.notifier).logout());
            },
          ),
          const SizedBox(height: AppSpace.x6),
        ],
      ),
    );
  }
}

class _SectionHeader extends StatelessWidget {
  const _SectionHeader({required this.title, this.trailing});
  final String title;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpace.x2, left: AppSpace.x1),
      child: Row(
        children: [
          Expanded(
            child: Text(
              title.toUpperCase(),
              style: Theme.of(context).textTheme.labelMedium?.copyWith(
                    letterSpacing: 0.6,
                    color: context.orbi.textMuted,
                  ),
            ),
          ),
          ?trailing,
        ],
      ),
    );
  }
}

class _KeyValRow extends StatelessWidget {
  const _KeyValRow({required this.label, required this.value, this.pillTone});
  final String label;
  final String value;
  final OrbiTone? pillTone;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Row(
      children: [
        Expanded(child: Text(label, style: text.bodySmall)),
        if (pillTone != null)
          StatusPill(label: value, tone: pillTone!, compact: true)
        else
          Flexible(
            child: Text(
              value,
              style: AppText.mono(context, size: 12),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              textAlign: TextAlign.end,
            ),
          ),
      ],
    );
  }
}
