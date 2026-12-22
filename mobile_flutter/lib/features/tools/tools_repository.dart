import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import 'discovery_models.dart';
import 'orbi_models.dart';

class IpamPool {
  const IpamPool({
    required this.id,
    required this.name,
    required this.cidr,
    required this.used,
    required this.reserved,
    required this.free,
    this.vlanId,
    this.gateway = '',
    this.poolType = 'public',
    this.subPoolsCount = 0,
    this.description = '',
  });

  final int id;
  final String name;
  final String cidr;
  final int used;
  final int reserved;
  final int free;
  final int? vlanId;
  final String gateway;
  final String poolType;
  final int subPoolsCount;
  final String description;

  int get total => used + reserved + free;

  static IpamPool fromJson(Map<String, Object?> m) {
    final totalIps = _int(m['total_ips'] ?? m['total']);
    final used = _int(m['used_ips'] ?? m['used_count'] ?? m['used']);
    final reserved = _int(m['reserved_count'] ?? m['reserved']);
    final explicitFree = m.containsKey('free_count') || m.containsKey('free') || m.containsKey('available_ips');
    final free = explicitFree
        ? _int(m['available_ips'] ?? m['free_count'] ?? m['free'])
        : (totalIps > 0 ? (totalIps - used - reserved).clamp(0, totalIps) : 0);
    return IpamPool(
      id: _int(m['id']),
      name: (m['name'] ?? m['cidr'] ?? 'Pool').toString(),
      cidr: (m['cidr'] ?? m['subnet'] ?? '').toString(),
      used: used,
      reserved: reserved,
      free: free,
      vlanId: _nullInt(m['vlan_id']),
      gateway: (m['gateway'] ?? '').toString(),
      poolType: (m['pool_type'] ?? m['type'] ?? 'public').toString(),
      subPoolsCount: _int(m['sub_pools_count']),
      description: (m['description'] ?? '').toString(),
    );
  }
}

class IpamSubPool {
  const IpamSubPool({
    required this.id,
    required this.poolId,
    required this.poolName,
    required this.name,
    required this.cidr,
    required this.purpose,
    required this.totalIps,
    required this.usedIps,
    required this.availableIps,
    this.gateway = '',
    this.vlanId,
    this.parentCidr = '',
    this.description = '',
  });

  final int id;
  final int poolId;
  final String poolName;
  final String name;
  final String cidr;
  final String purpose;
  final int totalIps;
  final int usedIps;
  final int availableIps;
  final String gateway;
  final int? vlanId;
  final String parentCidr;
  final String description;

  static IpamSubPool fromJson(Map<String, Object?> m) {
    final total = _int(m['usable_ips'] ?? m['total_ips']);
    final used = _int(m['used_ips']);
    final avail = m.containsKey('available_ips')
        ? _int(m['available_ips'])
        : (total > 0 ? (total - used).clamp(0, total) : 0);
    return IpamSubPool(
      id: _int(m['id']),
      poolId: _int(m['pool_id']),
      poolName: (m['pool_name'] ?? 'Parent Pool').toString(),
      name: (m['name'] ?? m['cidr'] ?? 'Sub-Pool').toString(),
      cidr: (m['cidr'] ?? '').toString(),
      purpose: (m['purpose'] ?? 'General').toString(),
      totalIps: total,
      usedIps: used,
      availableIps: avail,
      gateway: (m['gateway'] ?? '').toString(),
      vlanId: _nullInt(m['vlan_id']),
      parentCidr: (m['parent_cidr'] ?? '').toString(),
      description: (m['description'] ?? '').toString(),
    );
  }
}

class IpAllocationSlot {
  const IpAllocationSlot({
    required this.ip,
    required this.status,
    this.label = '',
  });

  final String ip;
  /// 'free', 'used', 'reserved', 'gateway'
  final String status;
  final String label;
}

class ServiceProbeItem {
  const ServiceProbeItem({
    required this.id,
    required this.name,
    required this.target,
    required this.probeType,
    required this.status,
    this.httpCode,
    this.latencyMs,
    this.tlsDaysRemaining,
    this.uptimePct,
  });

  final int id;
  final String name;
  final String target;
  final String probeType;
  final String status;
  final int? httpCode;
  final double? latencyMs;
  final int? tlsDaysRemaining;
  final double? uptimePct;

  bool get isUp => status == 'ONLINE' || status == 'UP';
  bool get isTlsExpired => tlsDaysRemaining != null && tlsDaysRemaining! <= 0;

  static ServiceProbeItem fromJson(Map<String, Object?> m) => ServiceProbeItem(
        id: _int(m['id']),
        name: (m['name'] ?? 'Service').toString(),
        target: (m['target'] ?? m['url'] ?? m['ip_address'] ?? m['host'] ?? '').toString(),
        probeType: (m['probe_type'] ?? m['service_type'] ?? m['role'] ?? 'HTTP').toString().toUpperCase(),
        status: (m['status'] ?? 'UNKNOWN').toString().toUpperCase(),
        httpCode: _nullInt(m['http_status'] ?? m['status_code']),
        latencyMs: _double(m['latency_ms'] ?? m['last_response_time_ms']),
        tlsDaysRemaining: _nullInt(m['tls_days_remaining'] ?? m['ssl_days_left']),
        uptimePct: _double(m['uptime_pct'] ?? m['availability_pct']),
      );
}

class ToolsRepository {
  const ToolsRepository(this._api);
  final ApiClient _api;

  // --- IPAM ---
  Future<List<IpamPool>> fetchIpPools() async {
    final data = await _api.getJson('/api/network/ipam/pools');
    return _list(data['items'] ?? data['pools']).map(IpamPool.fromJson).toList();
  }

  Future<List<IpamSubPool>> fetchIpSubPools({int? poolId}) async {
    final data = await _api.getJson(
      '/api/network/ipam/sub-pools',
      query: poolId != null ? <String, Object?>{'pool_id': poolId} : null,
    );
    return _list(data['items'] ?? data['sub_pools']).map(IpamSubPool.fromJson).toList();
  }

  Future<List<IpAllocationSlot>> fetchPoolAllocations(int poolId) async {
    final data = await _api.getJson('/api/network/ipam/pools/$poolId/ips');
    return _parseIpSlots(data['ips'] ?? data['allocations'] ?? data['addresses']);
  }

  Future<List<IpAllocationSlot>> fetchSubPoolAllocations(int subPoolId) async {
    final data = await _api.getJson('/api/network/ipam/sub-pools/$subPoolId/ips');
    return _parseIpSlots(data['ips'] ?? data['allocations'] ?? data['addresses']);
  }

  List<IpAllocationSlot> _parseIpSlots(Object? raw) {
    return _list(raw).map((m) {
      final rawStatus = (m['alloc_status'] ?? m['status'] ?? 'available').toString().toLowerCase();
      final status = switch (rawStatus) {
        'available' || 'free' || 'sub_pool_free' => 'free',
        'gateway' || 'reserved' => rawStatus,
        _ => 'used',
      };
      final label = (m['assigned_to'] ??
              m['customer_name'] ??
              m['hostname'] ??
              m['device_name'] ??
              m['sub_pool_name'] ??
              m['notes'] ??
              '')
          .toString();
      return IpAllocationSlot(
        ip: (m['ip_address'] ?? m['ip'] ?? '').toString(),
        status: status,
        label: label,
      );
    }).toList();
  }

  // --- Discovery ---
  Future<List<Map<String, Object?>>> fetchDiscoveredDevices() async {
    final data = await _api.getJson('/api/auto-discovery/devices', query: const {'per_page': 100});
    return _list(data['items'] ?? data['devices']);
  }

  Future<List<Map<String, Object?>>> fetchDiscoveryJobs() async {
    final data = await _api.getJson('/api/auto-discovery/jobs');
    return _list(data['items'] ?? data['jobs']);
  }

  Future<List<Map<String, Object?>>> fetchTopologyLinks() async {
    final data = await _api.getJson(
      '/api/auto-discovery/topology',
      query: const {'include_monitored': 'true'},
    );
    return _list(data['links'] ?? data['edges']);
  }

  Future<TopologyGraph> fetchTopologyGraph({
    bool includeMonitored = true,
    bool confirmedOnly = false,
  }) async {
    final data = await _api.getJson(
      '/api/auto-discovery/topology',
      query: <String, Object?>{
        'include_monitored': includeMonitored ? 'true' : 'false',
        if (confirmedOnly) 'confirmed_only': 'true',
      },
    );
    return TopologyGraph.fromJson(data);
  }

  Future<void> startDiscoveryScan({
    required String targetSubnet,
    String scanName = 'Mobile Discovery Scan',
  }) async {
    await _api.postJson(
      '/api/auto-discovery/start',
      body: <String, Object?>{
        'name': scanName,
        'targets': targetSubnet,
        'subnet': targetSubnet,
      },
    );
  }

  Future<void> adoptDiscoveredDevice(int deviceId) async {
    await _api.postJson('/api/auto-discovery/devices/$deviceId/import');
  }

  // --- Services ---
  Future<List<ServiceProbeItem>> fetchServices() async {
    final data = await _api.getJson('/api/network/services');
    return _list(data['items'] ?? data['services']).map(ServiceProbeItem.fromJson).toList();
  }

  Future<void> pingService(int id) async {
    await _api.postJson('/api/network/services/$id/ping');
  }

  // --- Notifications ---
  Future<List<Map<String, Object?>>> fetchNotificationRules() async {
    final data = await _api.getJson('/api/notifications/rules');
    return _list(data['items'] ?? data['rules']);
  }

  Future<List<Map<String, Object?>>> fetchNotificationLogs() async {
    final data = await _api.getJson('/api/admin/notifications/logs', query: const {'per_page': 50});
    return _list(data['items'] ?? data['logs']);
  }

  Future<void> testNotificationRule(int ruleId) async {
    await _api.postJson('/api/admin/notifications/rules/$ruleId/test');
  }

  // --- Workbench ---
  Future<({bool enabled, List<Map<String, Object?>> items})> fetchTraps() async {
    final results = await Future.wait([
      _api.getJson('/api/network/traps/status'),
      _api.getJson('/api/network/traps/recent'),
    ]);
    final st = results[0];
    final enabled = st['running'] == true || st['enabled'] == true;
    return (enabled: enabled, items: _list(results[1]['items'] ?? results[1]['traps']));
  }

  Future<({bool enabled, List<Map<String, Object?>> items})> fetchSyslog() async {
    final results = await Future.wait([
      _api.getJson('/api/network/syslog/status'),
      _api.getJson('/api/network/syslog/recent'),
    ]);
    final st = results[0];
    final enabled = st['running'] == true || st['enabled'] == true;
    return (enabled: enabled, items: _list(results[1]['items'] ?? results[1]['logs']));
  }

  Future<List<Map<String, Object?>>> fetchMaintenanceWindows() async {
    final data = await _api.getJson('/api/network/maintenance-windows');
    return _list(data['items'] ?? data['windows']);
  }

  Future<void> createMaintenanceWindow({
    required String scope,
    required String reason,
    required DateTime start,
    required DateTime end,
  }) async {
    await _api.postJson(
      '/api/network/maintenance-windows',
      body: <String, Object?>{
        'name': reason.isNotEmpty ? reason : 'Scheduled Maintenance',
        'scope': scope,
        'reason': reason,
        'start_time': start.toUtc().toIso8601String(),
        'end_time': end.toUtc().toIso8601String(),
      },
    );
  }

  Future<void> deleteMaintenanceWindow(int id) async {
    await _api.deleteJson('/api/network/maintenance-windows/$id');
  }

  Future<List<Map<String, Object?>>> lookupMibs(String query) async {
    final data = await _api.getJson('/api/network/mibs/lookup', query: {'q': query.trim()});
    return _list(data['items'] ?? data['results'] ?? data['oids']);
  }

  Future<List<Map<String, Object?>>> fetchRwAuditLogs() async {
    final data = await _api.getJson('/api/network/write-audit-logs', query: const {'per_page': 50});
    return _list(data['items'] ?? data['logs']);
  }

  // --- Orbi AI ---
  Future<OrbiResponse> askOrbi(
    String prompt, {
    Map<String, Object?>? context,
    Map<String, Object?>? sessionState,
    CancelToken? cancelToken,
  }) async {
    final data = await _api.postJson(
      '/api/network/orbi/ask',
      body: <String, Object?>{
        'message': prompt,
        'client': 'mobile',
        if (context != null && context.isNotEmpty) 'context': context,
        if (sessionState != null && sessionState.isNotEmpty) 'session_state': sessionState,
      },
      cancelToken: cancelToken,
    );
    return OrbiResponse.fromJson(data);
  }

  Future<OrbiResponse> executeOrbiAction({
    required String actionId,
    required int deviceId,
    int? onuId,
  }) async {
    final data = await _api.postJson(
      '/api/network/orbi/actions/execute',
      body: <String, Object?>{
        'action_id': actionId,
        'confirmed': true,
        'device_id': deviceId,
        'onu_id': ?onuId,
      },
    );
    return OrbiResponse.fromJson(data);
  }

  Future<void> sendOrbiFeedback(String interactionId, bool helpful) async {
    final parsedId = int.tryParse(interactionId);
    await _api.postJson(
      '/api/network/orbi/feedback',
      body: <String, Object?>{
        'interaction_id': parsedId ?? interactionId,
        'feedback': helpful ? 'helpful' : 'not_helpful',
      },
    );
  }

  List<Map<String, Object?>> _list(Object? raw) {
    if (raw is! List<Object?>) return const <Map<String, Object?>>[];
    return <Map<String, Object?>>[
      for (final item in raw)
        if (item is Map<Object?, Object?>)
          item.map((k, v) => MapEntry(k.toString(), v)),
    ];
  }
}

int _int(Object? v) => v is int ? v : (v is num ? v.toInt() : (int.tryParse(v?.toString() ?? '') ?? 0));
int? _nullInt(Object? v) => v == null ? null : (v is int ? v : int.tryParse(v.toString()));
double? _double(Object? v) => v is num && v.isFinite ? v.toDouble() : double.tryParse(v?.toString() ?? '');

final toolsRepositoryProvider = Provider<ToolsRepository>(
  (ref) => ToolsRepository(ref.watch(apiClientProvider)),
);
