import 'dart:async';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

enum NetHealth { online, slow, offline, serverError, captivePortal }

class ConnectivitySnapshot {
  const ConnectivitySnapshot({
    this.health = NetHealth.online,
    this.lastSyncedAt,
    this.detail,
  });

  final NetHealth health;
  final DateTime? lastSyncedAt;
  final String? detail;

  bool get isOffline => health == NetHealth.offline || health == NetHealth.captivePortal;

  ConnectivitySnapshot copyWith({
    NetHealth? health,
    DateTime? lastSyncedAt,
    String? detail,
  }) =>
      ConnectivitySnapshot(
        health: health ?? this.health,
        lastSyncedAt: lastSyncedAt ?? this.lastSyncedAt,
        detail: detail,
      );
}

class ConnectivityController extends Notifier<ConnectivitySnapshot> {
  StreamSubscription<List<ConnectivityResult>>? _sub;

  @override
  ConnectivitySnapshot build() {
    ref.onDispose(() {
      unawaited(_sub?.cancel());
    });
    _listen();
    return const ConnectivitySnapshot();
  }

  void _listen() {
    try {
      _sub = Connectivity().onConnectivityChanged.listen((results) {
        final hasNet = results.any((r) => r != ConnectivityResult.none);
        if (!hasNet) {
          state = state.copyWith(
            health: NetHealth.offline,
            detail: 'No active mobile or Wi-Fi connection',
          );
        } else if (state.health == NetHealth.offline) {
          state = state.copyWith(health: NetHealth.online);
        }
      });
    } catch (_) {
      // Safe in widget/unit test environments without platform channel.
    }
  }

  void markOnline({DateTime? syncedAt}) {
    state = state.copyWith(
      health: NetHealth.online,
      lastSyncedAt: syncedAt ?? state.lastSyncedAt ?? DateTime.now(),
    );
  }

  void markSlow() {
    if (state.health == NetHealth.online) {
      state = state.copyWith(health: NetHealth.slow, detail: 'Slow connection');
    }
  }

  void markOffline([String? detail]) {
    state = state.copyWith(health: NetHealth.offline, detail: detail);
  }

  void markServerError([String? detail]) {
    state = state.copyWith(health: NetHealth.serverError, detail: detail);
  }

  void markCaptivePortal() {
    state = state.copyWith(
      health: NetHealth.captivePortal,
      detail: 'Wi-Fi sign-in required',
    );
  }
}

final connectivityProvider =
    NotifierProvider<ConnectivityController, ConnectivitySnapshot>(
  ConnectivityController.new,
);
