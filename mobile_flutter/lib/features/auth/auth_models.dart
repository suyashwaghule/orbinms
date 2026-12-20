/// Authenticated operator profile returned by /api/mobile/pairing/exchange,
/// /api/mobile/auth/refresh, and /api/auth/login.
class OrbiUser {
  const OrbiUser({
    required this.id,
    required this.name,
    required this.email,
    required this.role,
    this.tenantId,
    this.permissions = const <String>[],
  });

  final int id;
  final String name;
  final String email;
  final String role;
  final int? tenantId;
  final List<String> permissions;

  bool hasPermission(String perm) =>
      role.toLowerCase() == 'admin' || permissions.contains(perm);

  String get displayName => name.trim().isNotEmpty ? name.trim() : email;

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'name': name,
        'email': email,
        'role': role,
        'tenant_id': tenantId,
        'permissions': permissions,
      };

  static OrbiUser? fromJson(Map<String, Object?>? map) {
    if (map == null) return null;
    final rawId = map['id'];
    final id = rawId is int ? rawId : int.tryParse(rawId?.toString() ?? '');
    if (id == null) return null;
    final permsRaw = map['permissions'];
    final perms = permsRaw is List<Object?>
        ? permsRaw.map((e) => e.toString()).toList()
        : const <String>[];
    return OrbiUser(
      id: id,
      name: (map['name'] ?? '').toString(),
      email: (map['email'] ?? '').toString(),
      role: (map['role'] ?? 'viewer').toString(),
      tenantId: map['tenant_id'] is int ? map['tenant_id']! as int : null,
      permissions: perms,
    );
  }
}

class ServerCheckResult {
  const ServerCheckResult({
    required this.ok,
    required this.serverUrl,
    required this.message,
    this.latencyMs,
    this.apiVersion,
  });

  final bool ok;
  final String serverUrl;
  final String message;
  final int? latencyMs;
  final String? apiVersion;
}

class TotpRequiredException implements Exception {
  const TotpRequiredException(this.message);
  final String message;

  @override
  String toString() => message;
}

enum AuthStatus { hydrating, unauthenticated, authenticated }

enum AuthMode { pairedDevice, emergencyOperator }

class AuthState {
  const AuthState({
    this.status = AuthStatus.hydrating,
    this.user,
    this.serverUrl = 'https://orbi.shyamsundarwaghule.online',
    this.mode = AuthMode.pairedDevice,
    this.deviceName,
    this.isOfflineSession = false,
    this.isBusy = false,
    this.errorMessage,
    this.revokedMessage,
  });

  final AuthStatus status;
  final OrbiUser? user;
  final String serverUrl;
  final AuthMode mode;
  final String? deviceName;
  final bool isOfflineSession;
  final bool isBusy;
  final String? errorMessage;
  final String? revokedMessage;

  bool get isAuthenticated => status == AuthStatus.authenticated;

  AuthState copyWith({
    AuthStatus? status,
    OrbiUser? user,
    bool clearUser = false,
    String? serverUrl,
    AuthMode? mode,
    String? deviceName,
    bool? isOfflineSession,
    bool? isBusy,
    String? errorMessage,
    bool clearError = false,
    String? revokedMessage,
    bool clearRevoked = false,
  }) {
    return AuthState(
      status: status ?? this.status,
      user: clearUser ? null : (user ?? this.user),
      serverUrl: serverUrl ?? this.serverUrl,
      mode: mode ?? this.mode,
      deviceName: deviceName ?? this.deviceName,
      isOfflineSession: isOfflineSession ?? this.isOfflineSession,
      isBusy: isBusy ?? this.isBusy,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      revokedMessage: clearRevoked ? null : (revokedMessage ?? this.revokedMessage),
    );
  }
}
