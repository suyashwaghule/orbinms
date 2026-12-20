/// Typed models matching `/api/auto-discovery/topology?include_monitored=true`
/// (Cytoscape `nodes`/`edges` + NetworkX `stats` + discovered `subnets`).
class TopologyNode {
  const TopologyNode({
    required this.id,
    required this.label,
    required this.ipAddress,
    required this.deviceType,
    required this.status,
    this.vendor = 'Unknown',
    this.model = 'Unknown',
    this.macAddress = '',
    this.subnetCidr = '',
    this.site = '',
    this.importStatus = 'NEW',
    this.discoveredId,
    this.monitoringDeviceId,
    this.latencyMs,
    this.degree = 0,
    this.isExternal = false,
  });

  final String id;
  final String label;
  final String ipAddress;
  final String deviceType;
  final String status;
  final String vendor;
  final String model;
  final String macAddress;
  final String subnetCidr;
  final String site;
  final String importStatus;
  final int? discoveredId;
  final int? monitoringDeviceId;
  final double? latencyMs;
  final int degree;
  final bool isExternal;

  /// Mirrors `mapDeviceKind()` in `assets/js/modules/isometric-topology.js`.
  String get kind {
    final raw = '$deviceType $label'.toLowerCase();
    if (raw.contains('internet') || raw.contains('cloud') || raw.contains('wan')) return 'internet';
    if (raw.contains('camera') || raw.contains('cctv') || raw.contains('ipcam') || raw.contains('nvr')) return 'camera';
    if (raw.contains('firewall') || raw.contains('forti') || raw.contains('pfsense') || raw.contains('sophos')) return 'firewall';
    if (raw.contains('olt') || raw.contains('gpon') || raw.contains('epon')) return 'olt';
    if (raw.contains('router') || raw.contains('mikrotik') || raw.contains('ccr') || raw.contains('gateway')) return 'router';
    if (raw.contains('switch')) return 'switch';
    if (raw.contains('wireless') || raw.contains('wifi') || raw.contains('ptp') || raw.contains(' ap')) return 'wireless';
    if (raw.contains('power') || raw.contains('ups') || raw.contains('pdu')) return 'power';
    if (raw.contains('server') || raw.contains('dns') || raw.contains('web') || raw.contains('radius')) return 'server';
    if (raw.contains('onu') || raw.contains('ont') || raw.contains('client') || raw.contains('workstation')) return 'client';
    return 'router';
  }

  /// Hierarchy tier matching web isometric layout (0 = core, 1 = aggregation, 2 = access/edge).
  int get tier {
    final k = kind;
    if (k == 'internet' || k == 'firewall' || k == 'router') return 0;
    if (k == 'olt' || k == 'switch' || k == 'server') return 1;
    return 2;
  }

  bool get isOnline {
    final s = status.toUpperCase();
    return s == 'ONLINE' || s == 'MONITORED' || s == 'UP';
  }

  bool get isOffline {
    final s = status.toUpperCase();
    return s == 'OFFLINE' || s == 'DOWN' || s == 'CRITICAL' || s == 'PING_UNAVAILABLE';
  }

  bool get isDegraded {
    final s = status.toUpperCase();
    return s == 'DEGRADED' || s == 'WARNING' || s == 'MAINTENANCE' || s == 'SNMP_UNAVAILABLE';
  }

  static TopologyNode fromJson(Map<String, Object?> raw) {
    final m = _unwrapData(raw);
    final id = (m['id'] ?? '').toString();
    final ip = (m['ip_address'] ?? m['ip'] ?? '').toString();
    final label = (m['label'] ?? m['hostname'] ?? m['name'] ?? ip).toString();
    return TopologyNode(
      id: id.isNotEmpty ? id : label,
      label: label.isNotEmpty ? label : 'Node',
      ipAddress: ip,
      deviceType: (m['device_type'] ?? m['device_category'] ?? 'Network Appliance').toString(),
      status: (m['status'] ?? 'UNKNOWN').toString().toUpperCase(),
      vendor: (m['vendor'] ?? 'Unknown').toString(),
      model: (m['model'] ?? 'Unknown').toString(),
      macAddress: (m['mac_address'] ?? '').toString(),
      subnetCidr: (m['subnet_cidr'] ?? '').toString(),
      site: (m['site'] ?? '').toString(),
      importStatus: (m['import_status'] ?? 'NEW').toString().toUpperCase(),
      discoveredId: _nullInt(m['discovered_id']),
      monitoringDeviceId: _nullInt(m['monitoring_device_id']),
      latencyMs: _nullDouble(m['latency_ms']),
      degree: _toInt(m['degree']),
      isExternal: id.startsWith('ext_') || m['is_external'] == true,
    );
  }
}

class TopologyEdge {
  const TopologyEdge({
    required this.id,
    required this.source,
    required this.target,
    this.sourcePort = '',
    this.targetPort = '',
    this.protocol = '',
    this.linkType = '',
    this.confidence = 0.0,
    this.isConfirmed = false,
  });

  final String id;
  final String source;
  final String target;
  final String sourcePort;
  final String targetPort;
  final String protocol;
  final String linkType;
  final double confidence;
  final bool isConfirmed;

  String get portLabel {
    if (sourcePort.isNotEmpty && targetPort.isNotEmpty) {
      return '$sourcePort <-> $targetPort';
    }
    if (sourcePort.isNotEmpty) return sourcePort;
    if (targetPort.isNotEmpty) return targetPort;
    return protocol.isNotEmpty ? protocol : 'LINK';
  }

  static TopologyEdge? fromJson(Map<String, Object?> raw) {
    final m = _unwrapData(raw);
    final src = (m['source'] ?? m['source_name'] ?? m['from'] ?? '').toString();
    final dst = (m['target'] ?? m['target_name'] ?? m['to'] ?? '').toString();
    if (src.isEmpty || dst.isEmpty) return null;
    final id = (m['id'] ?? '${src}_$dst').toString();
    return TopologyEdge(
      id: id,
      source: src,
      target: dst,
      sourcePort: (m['source_port'] ?? m['local_port'] ?? '').toString(),
      targetPort: (m['target_port'] ?? m['remote_port'] ?? '').toString(),
      protocol: (m['protocol'] ?? '').toString().toUpperCase(),
      linkType: (m['link_type'] ?? '').toString(),
      confidence: _nullDouble(m['confidence']) ?? 0.0,
      isConfirmed: m['is_confirmed'] == true,
    );
  }
}

class TopologyStats {
  const TopologyStats({
    this.nodeCount = 0,
    this.edgeCount = 0,
    this.confirmedEdges = 0,
    this.inferredEdges = 0,
    this.connectedComponents = 0,
  });

  final int nodeCount;
  final int edgeCount;
  final int confirmedEdges;
  final int inferredEdges;
  final int connectedComponents;

  static TopologyStats fromJson(Map<String, Object?>? m, {int fallbackNodes = 0, int fallbackEdges = 0, int fallbackConfirmed = 0}) {
    if (m == null) {
      return TopologyStats(
        nodeCount: fallbackNodes,
        edgeCount: fallbackEdges,
        confirmedEdges: fallbackConfirmed,
        inferredEdges: fallbackEdges - fallbackConfirmed,
      );
    }
    return TopologyStats(
      nodeCount: _toInt(m['node_count'], fallback: fallbackNodes),
      edgeCount: _toInt(m['edge_count'], fallback: fallbackEdges),
      confirmedEdges: _toInt(m['confirmed_edges'], fallback: fallbackConfirmed),
      inferredEdges: _toInt(m['inferred_edges'], fallback: fallbackEdges - fallbackConfirmed),
      connectedComponents: _toInt(m['connected_components']),
    );
  }
}

class TopologyGraph {
  const TopologyGraph({
    this.nodes = const <TopologyNode>[],
    this.edges = const <TopologyEdge>[],
    this.subnets = const <String>[],
    this.stats = const TopologyStats(),
  });

  final List<TopologyNode> nodes;
  final List<TopologyEdge> edges;
  final List<String> subnets;
  final TopologyStats stats;

  TopologyNode? nodeById(String id) {
    for (final n in nodes) {
      if (n.id == id) return n;
    }
    return null;
  }

  /// Returns a filtered subgraph matching search query, confirmed-only, and subnet CIDR.
  TopologyGraph filter({
    String query = '',
    bool confirmedOnly = false,
    String? subnetCidr,
  }) {
    final q = query.trim().toLowerCase();
    final filteredNodes = nodes.where((n) {
      if (subnetCidr != null && subnetCidr.isNotEmpty && n.subnetCidr != subnetCidr) {
        return false;
      }
      if (q.isEmpty) return true;
      return n.label.toLowerCase().contains(q) ||
          n.ipAddress.toLowerCase().contains(q) ||
          n.vendor.toLowerCase().contains(q) ||
          n.deviceType.toLowerCase().contains(q) ||
          n.subnetCidr.toLowerCase().contains(q);
    }).toList();

    final nodeIds = filteredNodes.map((n) => n.id).toSet();
    final filteredEdges = edges.where((e) {
      if (confirmedOnly && !e.isConfirmed) return false;
      return nodeIds.contains(e.source) && nodeIds.contains(e.target);
    }).toList();

    final confirmedCount = filteredEdges.where((e) => e.isConfirmed).length;
    return TopologyGraph(
      nodes: filteredNodes,
      edges: filteredEdges,
      subnets: subnets,
      stats: TopologyStats(
        nodeCount: filteredNodes.length,
        edgeCount: filteredEdges.length,
        confirmedEdges: confirmedCount,
        inferredEdges: filteredEdges.length - confirmedCount,
        connectedComponents: stats.connectedComponents,
      ),
    );
  }

  static TopologyGraph fromJson(Map<String, Object?> json) {
    final rawNodes = json['nodes'];
    final rawEdges = json['edges'] ?? json['links'];
    final rawSubnets = json['subnets'];
    final rawStats = json['stats'];

    final nodes = <TopologyNode>[];
    if (rawNodes is List<Object?>) {
      for (final item in rawNodes) {
        if (item is Map<Object?, Object?>) {
          nodes.add(TopologyNode.fromJson(item.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }

    final edges = <TopologyEdge>[];
    if (rawEdges is List<Object?>) {
      for (final item in rawEdges) {
        if (item is Map<Object?, Object?>) {
          final parsed = TopologyEdge.fromJson(item.map((k, v) => MapEntry(k.toString(), v)));
          if (parsed != null) edges.add(parsed);
        }
      }
    }

    // If backend returned only flat links without nodes, synthesize nodes so graph still renders.
    if (nodes.isEmpty && edges.isNotEmpty) {
      final seen = <String>{};
      for (final e in edges) {
        for (final id in <String>[e.source, e.target]) {
          if (seen.add(id)) {
            nodes.add(
              TopologyNode(
                id: id,
                label: id,
                ipAddress: '',
                deviceType: 'Network Appliance',
                status: 'UNKNOWN',
              ),
            );
          }
        }
      }
    }

    final subnets = rawSubnets is List<Object?>
        ? rawSubnets.map((e) => e.toString()).where((s) => s.isNotEmpty).toList()
        : const <String>[];

    final statsMap = rawStats is Map<Object?, Object?>
        ? rawStats.map((k, v) => MapEntry(k.toString(), v))
        : null;
    final confirmedCount = edges.where((e) => e.isConfirmed).length;

    return TopologyGraph(
      nodes: nodes,
      edges: edges,
      subnets: subnets,
      stats: TopologyStats.fromJson(
        statsMap,
        fallbackNodes: nodes.length,
        fallbackEdges: edges.length,
        fallbackConfirmed: confirmedCount,
      ),
    );
  }
}

Map<String, Object?> _unwrapData(Map<String, Object?> m) {
  final inner = m['data'];
  if (inner is Map<Object?, Object?>) {
    return inner.map((k, v) => MapEntry(k.toString(), v));
  }
  return m;
}

int _toInt(Object? v, {int fallback = 0}) =>
    v is int ? v : (v is num ? v.toInt() : (int.tryParse(v?.toString() ?? '') ?? fallback));

int? _nullInt(Object? v) =>
    v == null ? null : (v is int ? v : int.tryParse(v.toString()));

double? _nullDouble(Object? v) =>
    v is num && v.isFinite ? v.toDouble() : double.tryParse(v?.toString() ?? '');
