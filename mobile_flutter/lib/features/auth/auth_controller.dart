import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/config/app_config.dart';
import '../../core/errors/app_failure.dart';
import '../../core/network/api_client.dart';
import 'auth_models.dart';
import 'auth_repository.dart';

class AuthController extends Notifier<AuthState> {
  AuthRepository get _repo => ref.read(authRepositoryProvider);

  @override
  AuthState build() {
    final defaultUrl = ref.read(appConfigProvider).defaultServerUrl;
    unawaited(_restore());
    return AuthState(
      status: AuthStatus.hydrating,
      serverUrl: defaultUrl,
    );
  }

  Future<void> _restore() async {
    // Hydrate from local storage first so the app opens immediately without
    // blocking on a network round-trip.
    final cached = await _repo.readCachedSession();
    if (!ref.mounted) return;
    if (cached != null) {
      state = AuthState(
        status: AuthStatus.authenticated,
        user: cached.user,
        serverUrl: cached.serverUrl,
        mode: cached.mode,
        deviceName: cached.deviceName,
        isOfflineSession: false,
      );
    }

    final result = await _repo.restoreSession();
    if (!ref.mounted) return;
    final session = result.session;
    if (session != null) {
      if (session.accessToken.isNotEmpty) {
        ref.read(accessTokenProvider.notifier).setAccessToken(session.accessToken);
      }
      state = AuthState(
        status: AuthStatus.authenticated,
        user: session.user,
        serverUrl: session.serverUrl,
        mode: session.mode,
        deviceName: session.deviceName,
        isOfflineSession: result.isOffline,
      );
      return;
    }

    state = AuthState(
      status: AuthStatus.unauthenticated,
      serverUrl: state.serverUrl,
      revokedMessage: result.revokedMessage,
    );
  }

  Future<ServerCheckResult> testServer(String serverUrl, {bool allowHttp = false}) {
    return _repo.checkServerReachability(serverUrl, allowHttp: allowHttp);
  }

  Future<bool> pairWithCode({
    required String serverUrl,
    required String code,
    required String deviceName,
    bool allowHttp = false,
  }) async {
    state = state.copyWith(isBusy: true, clearError: true, clearRevoked: true);
    try {
      final session = await _repo.pairWithCode(
        serverUrl: serverUrl,
        code: code,
        deviceName: deviceName,
        allowHttp: allowHttp,
      );
      if (!ref.mounted) return true;
      ref.read(accessTokenProvider.notifier).setAccessToken(session.accessToken);
      state = AuthState(
        status: AuthStatus.authenticated,
        user: session.user,
        serverUrl: session.serverUrl,
        mode: session.mode,
        deviceName: session.deviceName,
      );
      return true;
    } on AppFailure catch (e) {
      if (!ref.mounted) return false;
      state = state.copyWith(isBusy: false, errorMessage: e.message);
      return false;
    } on FormatException catch (e) {
      if (!ref.mounted) return false;
      state = state.copyWith(isBusy: false, errorMessage: e.message);
      return false;
    } catch (_) {
      if (!ref.mounted) return false;
      state = state.copyWith(
        isBusy: false,
        errorMessage: 'Unable to pair this device. Check code and server URL.',
      );
      return false;
    }
  }

  Future<({bool ok, bool requiresTotp, String? error})> emergencyLogin({
    required String serverUrl,
    required String email,
    required String password,
    String? totpCode,
    bool allowHttp = false,
  }) async {
    state = state.copyWith(isBusy: true, clearError: true, clearRevoked: true);
    try {
      final session = await _repo.emergencyLogin(
        serverUrl: serverUrl,
        email: email,
        password: password,
        totpCode: totpCode,
        allowHttp: allowHttp,
      );
      if (!ref.mounted) return (ok: true, requiresTotp: false, error: null);
      ref.read(accessTokenProvider.notifier).setAccessToken(session.accessToken);
      state = AuthState(
        status: AuthStatus.authenticated,
        user: session.user,
        serverUrl: session.serverUrl,
        mode: session.mode,
        deviceName: session.deviceName,
      );
      return (ok: true, requiresTotp: false, error: null);
    } on TotpRequiredException catch (e) {
      if (!ref.mounted) return (ok: false, requiresTotp: true, error: e.message);
      state = state.copyWith(isBusy: false);
      return (ok: false, requiresTotp: true, error: e.message);
    } on AppFailure catch (e) {
      if (!ref.mounted) return (ok: false, requiresTotp: false, error: e.message);
      state = state.copyWith(isBusy: false);
      return (ok: false, requiresTotp: false, error: e.message);
    } on FormatException catch (e) {
      if (!ref.mounted) return (ok: false, requiresTotp: false, error: e.message);
      state = state.copyWith(isBusy: false);
      return (ok: false, requiresTotp: false, error: e.message);
    } catch (_) {
      if (!ref.mounted) return (ok: false, requiresTotp: false, error: 'Sign-in failed.');
      state = state.copyWith(isBusy: false);
      return (ok: false, requiresTotp: false, error: 'Sign-in failed.');
    }
  }

  /// Called automatically by ApiClient ONLY on explicit 401/reauth_required.
  Future<void> handleSessionRevoked(String reason) async {
    ref.read(accessTokenProvider.notifier).setAccessToken(null);
    await _repo.wipeLocalSession();
    if (!ref.mounted) return;
    state = AuthState(
      status: AuthStatus.unauthenticated,
      serverUrl: state.serverUrl,
      revokedMessage: reason,
    );
  }

  Future<void> logout() async {
    state = state.copyWith(isBusy: true);
    ref.read(accessTokenProvider.notifier).setAccessToken(null);
    await _repo.logout();
    if (!ref.mounted) return;
    state = AuthState(
      status: AuthStatus.unauthenticated,
      serverUrl: state.serverUrl,
    );
  }
}

final authProvider = NotifierProvider<AuthController, AuthState>(
  AuthController.new,
);
