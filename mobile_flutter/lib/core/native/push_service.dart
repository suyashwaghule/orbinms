import 'dart:async';
import 'dart:convert';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:package_info_plus/package_info_plus.dart';

import '../network/api_client.dart';
import '../router/app_router.dart';
import 'device_identity.dart';
import 'diagnostics_log.dart';

/// Canonical notification channels matching OrbiNMS alert severities.
class OrbiPushChannels {
  const OrbiPushChannels._();

  static const String critical = 'orbi_critical';
  static const String warning = 'orbi_warning';
  static const String recovery = 'orbi_recovery';
  static const String maintenance = 'orbi_maintenance';
  static const String info = 'orbi_info';

  static String forSeverity(String? severity) {
    return switch ((severity ?? '').trim().toUpperCase()) {
      'CRITICAL' || 'EMERGENCY' || 'LOS' => critical,
      'WARNING' || 'MAJOR' || 'MINOR' => warning,
      'RECOVERY' || 'RESOLVED' || 'OK' => recovery,
      'MAINTENANCE' => maintenance,
      _ => info,
    };
  }

  static const List<AndroidNotificationChannel> all = <AndroidNotificationChannel>[
    AndroidNotificationChannel(
      critical,
      'Critical Alerts',
      description: 'Outages, Mass LOS, and critical optical failures.',
      importance: Importance.max,
    ),
    AndroidNotificationChannel(
      warning,
      'Warnings',
      description: 'Marginal optical levels, high CPU, and degraded nodes.',
      importance: Importance.high,
    ),
    AndroidNotificationChannel(
      recovery,
      'Recoveries',
      description: 'Resolved alerts and devices returning online.',
      importance: Importance.defaultImportance,
    ),
    AndroidNotificationChannel(
      maintenance,
      'Maintenance',
      description: 'Scheduled maintenance window notices.',
      importance: Importance.low,
    ),
    AndroidNotificationChannel(
      info,
      'General Info',
      description: 'Discovery updates and operational notices.',
      importance: Importance.low,
    ),
  ];
}

/// Typed deep-link destination parsed from push payloads, app links, or shortcuts.
class DeepLinkTarget {
  const DeepLinkTarget({
    required this.route,
    this.entityType,
    this.entityId,
    this.action,
  });

  final String route;
  final String? entityType;
  final String? entityId;
  final String? action;

  /// Parses FCM `data` payload or local notification JSON payload into a safe route.
  static DeepLinkTarget? fromData(Map<String, Object?> data, {String? actionId}) {
    final explicitRoute = data['route']?.toString().trim();
    final alertId = data['alert_id']?.toString().trim();
    final onuId = data['onu_id']?.toString().trim();
    final oltId = data['olt_id']?.toString().trim();
    final deviceId = data['device_id']?.toString().trim();

    if (actionId == 'ack' && alertId != null && alertId.isNotEmpty) {
      return DeepLinkTarget(
        route: AppRoutes.alerts,
        entityType: 'alert',
        entityId: alertId,
        action: 'ack',
      );
    }

    if (explicitRoute != null && explicitRoute.startsWith('/')) {
      return DeepLinkTarget(route: explicitRoute, action: actionId);
    }
    if (onuId != null && onuId.isNotEmpty) {
      return DeepLinkTarget(
        route: AppRoutes.network,
        entityType: 'onu',
        entityId: onuId,
        action: actionId,
      );
    }
    if (oltId != null && oltId.isNotEmpty) {
      return DeepLinkTarget(
        route: AppRoutes.network,
        entityType: 'olt',
        entityId: oltId,
        action: actionId,
      );
    }
    if (deviceId != null && deviceId.isNotEmpty) {
      return DeepLinkTarget(
        route: AppRoutes.network,
        entityType: 'device',
        entityId: deviceId,
        action: actionId,
      );
    }
    if (alertId != null && alertId.isNotEmpty) {
      return DeepLinkTarget(
        route: AppRoutes.alerts,
        entityType: 'alert',
        entityId: alertId,
        action: actionId,
      );
    }
    return null;
  }

  static DeepLinkTarget? fromJsonString(String? raw, {String? actionId}) {
    if (raw == null || raw.trim().isEmpty) return null;
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<Object?, Object?>) {
        final mapped = decoded.map((k, v) => MapEntry(k.toString(), v));
        return fromData(mapped, actionId: actionId);
      }
      return null;
    } catch (_) {
      return null;
    }
  }
}

/// Queue holding cold-start or background-tap deep links until router consumes them.
class PendingDeepLinkController extends Notifier<DeepLinkTarget?> {
  @override
  DeepLinkTarget? build() => null;

  void enqueue(DeepLinkTarget target) => state = target;

  DeepLinkTarget? consume() {
    final current = state;
    state = null;
    return current;
  }
}

final pendingDeepLinkProvider =
    NotifierProvider<PendingDeepLinkController, DeepLinkTarget?>(
  PendingDeepLinkController.new,
);

/// Top-level background FCM isolate handler (must remain a top-level entry point).
@pragma('vm:entry-point')
Future<void> orbiFirebaseBackgroundHandler(RemoteMessage message) async {
  try {
    await Firebase.initializeApp();
  } catch (_) {
    // Firebase configuration missing; safe no-op.
  }
}

/// Manages local notification channels, graceful FCM bootstrap (safe no-op when
/// google-services.json is absent), Bearer-authenticated push registration, and
/// cold/warm start deep-link delivery.
class PushService {
  PushService({
    required this.apiClient,
    required this.deviceIdentity,
    required this.diagnostics,
    required this.onDeepLink,
  });

  final ApiClient apiClient;
  final DeviceIdentityService deviceIdentity;
  final DiagnosticsLog diagnostics;
  final void Function(DeepLinkTarget target) onDeepLink;

  final FlutterLocalNotificationsPlugin _local = FlutterLocalNotificationsPlugin();
  bool _initialized = false;
  bool _firebaseReady = false;
  String? _currentToken;

  bool get isInitialized => _initialized;
  bool get isFirebaseReady => _firebaseReady;
  String? get currentToken => _currentToken;

  Future<void> initialize() async {
    if (_initialized || kIsWeb) return;
    _initialized = true;

    try {
      const initSettings = InitializationSettings(
        android: AndroidInitializationSettings('ic_stat_orbinms'),
        iOS: DarwinInitializationSettings(
          requestAlertPermission: false,
          requestSoundPermission: false,
          requestBadgePermission: false,
        ),
      );
      await _local.initialize(
        settings: initSettings,
        onDidReceiveNotificationResponse: _handleLocalTap,
      );

      final androidPlugin = _local
          .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      if (androidPlugin != null) {
        for (final channel in OrbiPushChannels.all) {
          await androidPlugin.createNotificationChannel(channel);
        }
      }
    } catch (e, st) {
      diagnostics.error('PushService.localInit', e, st);
    }

    // Attempt Firebase initialization gracefully (google-services.json may not be present in dev builds).
    try {
      await Firebase.initializeApp();
      _firebaseReady = true;
      FirebaseMessaging.onBackgroundMessage(orbiFirebaseBackgroundHandler);

      final messaging = FirebaseMessaging.instance;
      final initial = await messaging.getInitialMessage();
      if (initial != null) {
        final target = DeepLinkTarget.fromData(
          initial.data.map((k, v) => MapEntry(k, v)),
        );
        if (target != null) onDeepLink(target);
      }

      FirebaseMessaging.onMessageOpenedApp.listen((RemoteMessage msg) {
        final target = DeepLinkTarget.fromData(
          msg.data.map((k, v) => MapEntry(k, v)),
        );
        if (target != null) onDeepLink(target);
      });

      FirebaseMessaging.onMessage.listen((RemoteMessage msg) {
        unawaited(_showForegroundNotification(msg));
      });

      // Backend expects FCM registration token (not FID yet); suppress v17 deprecation notice.
      // ignore: deprecated_member_use
      messaging.onTokenRefresh.listen((String token) {
        _currentToken = token;
        unawaited(registerWithBackend(deviceToken: token));
      });

      // ignore: deprecated_member_use
      _currentToken = await messaging.getToken();
      diagnostics.info('PushService', 'FCM initialized cleanly.');
    } catch (e) {
      _firebaseReady = false;
      diagnostics.warning(
        'PushService',
        'FCM unavailable in this build (missing Firebase config?): $e',
      );
    }
  }

  /// Requests OS notification permission ONLY after UI has shown a clear rationale sheet.
  Future<bool> requestPermission() async {
    if (kIsWeb) return false;
    try {
      if (_firebaseReady) {
        final settings = await FirebaseMessaging.instance.requestPermission(
          alert: true,
          badge: true,
          sound: true,
        );
        final granted = settings.authorizationStatus == AuthorizationStatus.authorized ||
            settings.authorizationStatus == AuthorizationStatus.provisional;
        if (granted) {
          // ignore: deprecated_member_use
          _currentToken = await FirebaseMessaging.instance.getToken();
        }
        return granted;
      }
      final androidPlugin = _local
          .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      return (await androidPlugin?.requestNotificationsPermission()) ?? false;
    } catch (e, st) {
      diagnostics.error('PushService.requestPermission', e, st);
      return false;
    }
  }

  Future<bool> registerWithBackend({
    String? deviceToken,
    String minSeverity = 'CRITICAL',
    bool quietHoursEnabled = false,
    String quietHoursStart = '23:00',
    String quietHoursEnd = '07:00',
  }) async {
    final token = deviceToken ?? _currentToken;
    if (token == null || token.length < 16) return false;

    try {
      final pkg = await PackageInfo.fromPlatform();
      final name = await deviceIdentity.getReadableDeviceName();
      final platform = await deviceIdentity.getPlatformKey();

      await apiClient.postJson(
        '/api/mobile/push/register',
        body: <String, Object?>{
          'device_token': token,
          'platform': platform,
          'min_severity': minSeverity.toUpperCase(),
          'quiet_hours_enabled': quietHoursEnabled,
          'quiet_hours_start': quietHoursStart,
          'quiet_hours_end': quietHoursEnd,
          'device_name': name,
          'app_version': '${pkg.version}+${pkg.buildNumber}',
        },
      );
      return true;
    } catch (e, st) {
      diagnostics.error('PushService.register', e, st);
      return false;
    }
  }

  Future<bool> updatePreferences({
    required String minSeverity,
    required bool quietHoursEnabled,
    String quietHoursStart = '23:00',
    String quietHoursEnd = '07:00',
  }) async {
    try {
      await apiClient.putJson(
        '/api/mobile/push/preferences',
        body: <String, Object?>{
          'min_severity': minSeverity.toUpperCase(),
          'quiet_hours_enabled': quietHoursEnabled,
          'quiet_hours_start': quietHoursStart,
          'quiet_hours_end': quietHoursEnd,
        },
      );
      return true;
    } catch (e, st) {
      diagnostics.error('PushService.updatePreferences', e, st);
      return false;
    }
  }

  Future<bool> unregisterFromBackend({
    Duration timeout = const Duration(seconds: 4),
  }) async {
    final token = _currentToken;
    if (token == null || token.isEmpty) return false;
    try {
      await apiClient
          .postJson(
            '/api/mobile/push/unregister',
            body: <String, Object?>{'device_token': token},
          )
          .timeout(timeout);
      return true;
    } catch (e) {
      diagnostics.warning('PushService.unregister', 'Skipped unregister: $e');
      return false;
    }
  }

  Future<void> _showForegroundNotification(RemoteMessage msg) async {
    final title = msg.notification?.title ?? msg.data['title']?.toString() ?? 'OrbiNMS Alert';
    final body = msg.notification?.body ?? msg.data['body']?.toString() ?? '';
    final severity = msg.data['severity']?.toString();
    final channelId = OrbiPushChannels.forSeverity(severity);
    final hasAlertId = msg.data['alert_id'] != null;

    final channel = OrbiPushChannels.all.firstWhere(
      (ch) => ch.id == channelId,
      orElse: () => OrbiPushChannels.all.last,
    );

    final androidDetails = AndroidNotificationDetails(
      channel.id,
      channel.name,
      channelDescription: channel.description,
      importance: channel.importance,
      priority: channelId == OrbiPushChannels.critical ? Priority.max : Priority.high,
      icon: 'ic_stat_orbinms',
      actions: <AndroidNotificationAction>[
        if (hasAlertId)
          const AndroidNotificationAction(
            'ack',
            'Acknowledge',
            showsUserInterface: true,
          ),
        const AndroidNotificationAction(
          'open',
          'Open',
          showsUserInterface: true,
        ),
      ],
    );

    try {
      await _local.show(
        id: msg.messageId.hashCode,
        title: title,
        body: body,
        notificationDetails: NotificationDetails(android: androidDetails),
        payload: jsonEncode(msg.data),
      );
    } catch (e, st) {
      diagnostics.error('PushService.showLocal', e, st);
    }
  }

  void _handleLocalTap(NotificationResponse response) {
    final target = DeepLinkTarget.fromJsonString(
      response.payload,
      actionId: response.actionId,
    );
    if (target != null) {
      onDeepLink(target);
    }
  }
}

final pushServiceProvider = Provider<PushService>((ref) {
  return PushService(
    apiClient: ref.watch(apiClientProvider),
    deviceIdentity: ref.watch(deviceIdentityProvider),
    diagnostics: ref.watch(diagnosticsLogProvider),
    onDeepLink: (target) {
      ref.read(pendingDeepLinkProvider.notifier).enqueue(target);
    },
  );
});
