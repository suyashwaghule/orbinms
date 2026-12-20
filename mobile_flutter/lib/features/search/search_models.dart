import '../../core/router/app_router.dart';

enum SearchScope {
  all('All'),
  devices('Devices'),
  onus('ONUs'),
  alerts('Alerts'),
  ipam('IPAM'),
  circuits('Circuits'),
  services('Services');

  const SearchScope(this.label);
  final String label;
}

class SearchHit {
  const SearchHit({
    required this.entityType,
    required this.id,
    required this.title,
    required this.subtitle,
    this.status,
    this.severity,
    this.oltId,
    this.rxPowerDbm,
  });

  /// One of: device, olt, onu, alert, ipam, circuit, service
  final String entityType;
  final String id;
  final String title;
  final String subtitle;
  final String? status;
  final String? severity;
  final int? oltId;
  final double? rxPowerDbm;

  /// Canonical, safe deep-link route — never produces undefined IDs.
  String resolveRoute() {
    final cleanId = id.trim();
    if (cleanId.isEmpty || cleanId == 'undefined' || cleanId == 'null') {
      return switch (entityType) {
        'alert' => AppRoutes.alerts,
        'ipam' || 'service' => AppRoutes.tools,
        _ => AppRoutes.network,
      };
    }
    return switch (entityType) {
      'alert' => '${AppRoutes.alerts}?highlight=$cleanId',
      'onu' => '${AppRoutes.network}?entity=onu&id=$cleanId${oltId != null ? '&olt=$oltId' : ''}',
      'olt' => '${AppRoutes.network}?entity=olt&id=$cleanId',
      'device' => '${AppRoutes.network}?entity=device&id=$cleanId',
      'ipam' => '${AppRoutes.tools}?tool=ipam&id=$cleanId',
      'circuit' => '${AppRoutes.network}?entity=circuit&id=$cleanId',
      'service' => '${AppRoutes.tools}?tool=services&id=$cleanId',
      _ => AppRoutes.network,
    };
  }
}

class SearchResults {
  const SearchResults({
    this.devices = const <SearchHit>[],
    this.onus = const <SearchHit>[],
    this.alerts = const <SearchHit>[],
    this.ipam = const <SearchHit>[],
    this.circuits = const <SearchHit>[],
    this.services = const <SearchHit>[],
  });

  final List<SearchHit> devices;
  final List<SearchHit> onus;
  final List<SearchHit> alerts;
  final List<SearchHit> ipam;
  final List<SearchHit> circuits;
  final List<SearchHit> services;

  List<SearchHit> forScope(SearchScope scope) {
    return switch (scope) {
      SearchScope.all => <SearchHit>[
          ...devices,
          ...onus,
          ...alerts,
          ...ipam,
          ...circuits,
          ...services,
        ],
      SearchScope.devices => devices,
      SearchScope.onus => onus,
      SearchScope.alerts => alerts,
      SearchScope.ipam => ipam,
      SearchScope.circuits => circuits,
      SearchScope.services => services,
    };
  }

  int countForScope(SearchScope scope) => forScope(scope).length;
}

class RecentEntity {
  const RecentEntity({
    required this.entityType,
    required this.id,
    required this.title,
    required this.subtitle,
    required this.route,
    required this.viewedAtMs,
  });

  final String entityType;
  final String id;
  final String title;
  final String subtitle;
  final String route;
  final int viewedAtMs;

  String get dedupeKey => '$entityType:$id';

  Map<String, Object?> toJson() => <String, Object?>{
        't': entityType,
        'id': id,
        'title': title,
        'sub': subtitle,
        'r': route,
        'ts': viewedAtMs,
      };

  static RecentEntity? fromJson(Map<String, Object?> map) {
    final t = map['t'];
    final id = map['id'];
    final title = map['title'];
    final r = map['r'];
    if (t is! String || id is! String || title is! String || r is! String) {
      return null;
    }
    return RecentEntity(
      entityType: t,
      id: id,
      title: title,
      subtitle: (map['sub'] ?? '').toString(),
      route: r,
      viewedAtMs: map['ts'] is int ? map['ts']! as int : 0,
    );
  }
}

class QuickNavAction {
  const QuickNavAction({
    required this.label,
    required this.subtitle,
    required this.keywords,
    required this.route,
  });

  final String label;
  final String subtitle;
  final List<String> keywords;
  final String route;

  static const List<QuickNavAction> all = <QuickNavAction>[
    QuickNavAction(
      label: 'Fiber GIS Map',
      subtitle: 'Clustered node map and nearby sites',
      keywords: <String>['map', 'gis', 'gps', 'fiber', 'closure'],
      route: AppRoutes.map,
    ),
    QuickNavAction(
      label: 'Alerts & Downtime',
      subtitle: 'Grouped Mass LOS and unacked alarms',
      keywords: <String>['alert', 'alerts', 'alarm', 'los', 'down', 'downtime'],
      route: AppRoutes.alerts,
    ),
    QuickNavAction(
      label: 'OLT & Network Fleet',
      subtitle: 'Devices, OLTs, ONUs, and leased lines',
      keywords: <String>['olt', 'onu', 'device', 'fleet', 'switch', 'router', 'network'],
      route: AppRoutes.network,
    ),
    QuickNavAction(
      label: 'IPAM Pools',
      subtitle: 'IPv4/IPv6 capacity and free IP lookup',
      keywords: <String>['ip', 'ipam', 'subnet', 'pool', 'vlan'],
      route: '${AppRoutes.tools}?tool=ipam',
    ),
    QuickNavAction(
      label: 'External Services',
      subtitle: 'HTTP, DNS, and TLS probes',
      keywords: <String>['service', 'probe', 'tls', 'ssl', 'dns', 'http'],
      route: '${AppRoutes.tools}?tool=services',
    ),
    QuickNavAction(
      label: 'Settings & Diagnostics',
      subtitle: 'Theme, biometrics, push, and debug log',
      keywords: <String>['setting', 'settings', 'theme', 'push', 'biometric', 'log'],
      route: '${AppRoutes.tools}?tool=settings',
    ),
  ];

  static List<QuickNavAction> match(String query) {
    final q = query.trim().toLowerCase();
    if (q.isEmpty) return all.take(4).toList();
    return all
        .where(
          (a) =>
              a.label.toLowerCase().contains(q) ||
              a.keywords.any((k) => k.contains(q) || q.contains(k)),
        )
        .toList();
  }
}
