import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';
import 'discovery_models.dart';

enum _TopologyViewMode { network, sequence, list }

class TopologyExplorerView extends StatefulWidget {
  const TopologyExplorerView({
    super.key,
    required this.graph,
    required this.canWrite,
    required this.onAdoptNode,
    required this.onRefresh,
  });

  final TopologyGraph graph;
  final bool canWrite;
  final Future<void> Function(int discoveredId, String label) onAdoptNode;
  final Future<void> Function() onRefresh;

  @override
  State<TopologyExplorerView> createState() => _TopologyExplorerViewState();
}

class _TopologyExplorerViewState extends State<TopologyExplorerView> {
  final TransformationController _transformCtrl = TransformationController();
  final TextEditingController _searchCtrl = TextEditingController();

  _TopologyViewMode _mode = _TopologyViewMode.network;
  bool _confirmedOnly = false;
  String _selectedSubnet = '';
  String? _selectedNodeId;
  String? _selectedEdgeId;

  @override
  void dispose() {
    _transformCtrl.dispose();
    _searchCtrl.dispose();
    super.dispose();
  }

  void _zoomBy(double factor) {
    final next = _transformCtrl.value.clone();
    next.scaleByDouble(factor, factor, 1.0, 1.0);
    _transformCtrl.value = next;
  }

  void _fitToScreen() {
    _transformCtrl.value = Matrix4.identity();
  }

  TopologyGraph get _filtered => widget.graph.filter(
        query: _searchCtrl.text,
        confirmedOnly: _confirmedOnly,
        subnetCidr: _selectedSubnet.isEmpty ? null : _selectedSubnet,
      );

  _TopologyLayout _computeLayout(TopologyGraph graph) {
    final tier0 = <TopologyNode>[];
    final tier1 = <TopologyNode>[];
    final tier2 = <TopologyNode>[];

    for (final n in graph.nodes) {
      switch (n.tier) {
        case 0:
          tier0.add(n);
        case 1:
          tier1.add(n);
        default:
          tier2.add(n);
      }
    }

    int byLabel(TopologyNode a, TopologyNode b) => a.label.toLowerCase().compareTo(b.label.toLowerCase());
    tier0.sort(byLabel);
    tier1.sort(byLabel);
    tier2.sort(byLabel);

    const double colSpacing = 178;
    const double rowSpacing = 152;
    const double tierGap = 36;
    const int maxPerRow = 5;
    const double padX = 110;
    const double padY = 96;

    final positions = <String, Offset>{};
    double maxWidth = 640;
    double curY = padY;

    void placeTier(List<TopologyNode> items) {
      if (items.isEmpty) return;
      final rows = (items.length / maxPerRow).ceil();
      final tierWidth = math.min(items.length, maxPerRow) * colSpacing;
      if (tierWidth + padX * 2 > maxWidth) {
        maxWidth = tierWidth + padX * 2;
      }
      for (var r = 0; r < rows; r++) {
        final start = r * maxPerRow;
        final end = math.min(start + maxPerRow, items.length);
        final count = end - start;
        final rowW = (count - 1) * colSpacing;
        final startX = (maxWidth - rowW) / 2;
        for (var i = 0; i < count; i++) {
          final n = items[start + i];
          // Slight isometric stagger for natural 3D depth
          final staggerY = (i.isOdd ? 18.0 : 0.0);
          positions[n.id] = Offset(startX + i * colSpacing, curY + staggerY);
        }
        curY += rowSpacing;
      }
      curY += tierGap;
    }

    // First pass to compute true widest tier width so tier 0 centers cleanly
    for (final t in <List<TopologyNode>>[tier0, tier1, tier2]) {
      final w = math.min(t.length, maxPerRow) * colSpacing + padX * 2;
      if (w > maxWidth) maxWidth = w;
    }

    placeTier(tier0);
    placeTier(tier1);
    placeTier(tier2);

    final totalHeight = math.max(460.0, curY + padY * 0.4);
    return _TopologyLayout(
      size: Size(maxWidth, totalHeight),
      positions: positions,
      tier0: tier0,
      tier1: tier1,
      tier2: tier2,
    );
  }

  void _openNodeSheet(TopologyNode node, TopologyGraph graph) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final connected = graph.edges
        .where((e) => e.source == node.id || e.target == node.id)
        .toList();
    final statusTone = node.isOnline
        ? OrbiTone.ok
        : (node.isOffline ? OrbiTone.err : (node.isDegraded ? OrbiTone.warn : OrbiTone.accent));

    AppBottomSheet.show<void>(
      context: context,
      title: node.label,
      subtitle: '${node.deviceType}  |  ${node.vendor}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Wrap(
            spacing: AppSpace.x2,
            runSpacing: AppSpace.x1,
            children: [
              StatusPill(label: node.status, tone: statusTone, compact: true),
              StatusPill(label: node.kind.toUpperCase(), tone: OrbiTone.neutral, compact: true),
              if (node.subnetCidr.isNotEmpty)
                StatusPill(label: node.subnetCidr, tone: OrbiTone.info, compact: true),
            ],
          ),
          const SizedBox(height: AppSpace.x3),
          if (node.ipAddress.isNotEmpty)
            _InfoRow(
              label: 'IP Address',
              value: node.ipAddress,
              mono: true,
              onCopy: () async {
                await Clipboard.setData(ClipboardData(text: node.ipAddress));
                if (mounted) AppSnack.showSuccess(context, 'Copied ${node.ipAddress}');
              },
            ),
          if (node.macAddress.isNotEmpty) _InfoRow(label: 'MAC', value: node.macAddress, mono: true),
          if (node.model.isNotEmpty && node.model != 'Unknown') _InfoRow(label: 'Model', value: node.model),
          if (node.site.isNotEmpty) _InfoRow(label: 'Site', value: node.site),
          if (node.latencyMs != null && node.latencyMs! > 0)
            _InfoRow(label: 'Latency', value: '${node.latencyMs!.toStringAsFixed(1)} ms', mono: true),
          const SizedBox(height: AppSpace.x3),
          Text('Connected Links (${connected.length})', style: text.labelMedium),
          const SizedBox(height: AppSpace.x2),
          if (connected.isEmpty)
            Text('No links attached in current filter.', style: text.bodySmall?.copyWith(color: c.textMuted))
          else
            for (final edge in connected.take(12)) ...[
              Builder(
                builder: (_) {
                  final peerId = edge.source == node.id ? edge.target : edge.source;
                  final peer = graph.nodeById(peerId);
                  return Padding(
                    padding: const EdgeInsets.only(bottom: AppSpace.x2),
                    child: StatusCard(
                      onTap: () {
                        Navigator.of(context).pop();
                        _openEdgeSheet(edge, graph);
                      },
                      padding: const EdgeInsets.symmetric(horizontal: AppSpace.x3, vertical: AppSpace.x2),
                      child: Row(
                        children: [
                          Icon(
                            edge.isConfirmed ? Icons.link_rounded : Icons.polyline_rounded,
                            size: 16,
                            color: edge.isConfirmed ? c.okText : c.warnText,
                          ),
                          const SizedBox(width: AppSpace.x2),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  peer?.label ?? peerId,
                                  style: text.bodyMedium?.copyWith(color: c.textPrimary),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                ),
                                Text(
                                  edge.portLabel,
                                  style: AppText.mono(context, size: 12, color: c.textMuted),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ],
                            ),
                          ),
                          StatusPill(
                            label: edge.protocol.isNotEmpty ? edge.protocol : (edge.isConfirmed ? 'L2' : 'INF'),
                            tone: edge.isConfirmed ? OrbiTone.ok : OrbiTone.warn,
                            compact: true,
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ],
          const SizedBox(height: AppSpace.x3),
          if (node.monitoringDeviceId != null && node.monitoringDeviceId! > 0)
            AppButton(
              label: node.kind == 'olt' ? 'Open OLT Detail' : 'Open Device Detail',
              icon: Icons.open_in_new_rounded,
              expand: true,
              onPressed: () {
                final id = node.monitoringDeviceId!;
                Navigator.of(context).pop();
                if (node.kind == 'olt') {
                  context.push('/network/olt/$id');
                } else {
                  context.push('/network/device/$id');
                }
              },
            )
          else if (node.discoveredId != null && node.discoveredId! > 0 && widget.canWrite)
            AppButton(
              label: 'Adopt to Monitoring',
              icon: Icons.add_circle_outline_rounded,
              expand: true,
              onPressed: () {
                Navigator.of(context).pop();
                widget.onAdoptNode(node.discoveredId!, node.label);
              },
            ),
        ],
      ),
    );
  }

  void _openEdgeSheet(TopologyEdge edge, TopologyGraph graph) {
    final src = graph.nodeById(edge.source);
    final dst = graph.nodeById(edge.target);
    final pct = (edge.confidence * 100).round();

    AppBottomSheet.show<void>(
      context: context,
      title: 'Link Details',
      subtitle: edge.protocol.isNotEmpty ? edge.protocol : edge.linkType,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          StatusPill(
            label: edge.isConfirmed ? 'CONFIRMED LINK' : 'INFERRED LINK',
            tone: edge.isConfirmed ? OrbiTone.ok : OrbiTone.warn,
          ),
          const SizedBox(height: AppSpace.x3),
          _InfoRow(label: 'Source', value: src?.label ?? edge.source),
          _InfoRow(label: 'Source Port', value: edge.sourcePort.isNotEmpty ? edge.sourcePort : '--', mono: true),
          _InfoRow(label: 'Target', value: dst?.label ?? edge.target),
          _InfoRow(label: 'Target Port', value: edge.targetPort.isNotEmpty ? edge.targetPort : '--', mono: true),
          _InfoRow(label: 'Protocol', value: edge.protocol.isNotEmpty ? edge.protocol : '--'),
          _InfoRow(label: 'Confidence', value: '$pct%', mono: true),
        ],
      ),
    );
  }

  void _handleCanvasTap(TapUpDetails details, TopologyGraph graph, _TopologyLayout layout) {
    final p = details.localPosition;

    // Hit-test nodes first (generous 46px radius for thumbs)
    String? hitNode;
    double bestDist = 48.0;
    for (final node in graph.nodes) {
      final pos = layout.positions[node.id];
      if (pos == null) continue;
      final d = (pos - p).distance;
      if (d < bestDist) {
        bestDist = d;
        hitNode = node.id;
      }
    }
    if (hitNode != null) {
      setState(() {
        _selectedNodeId = hitNode;
        _selectedEdgeId = null;
      });
      final node = graph.nodeById(hitNode);
      if (node != null) _openNodeSheet(node, graph);
      return;
    }

    // Hit-test edges
    for (final edge in graph.edges) {
      final a = layout.positions[edge.source];
      final b = layout.positions[edge.target];
      if (a == null || b == null) continue;
      if (_distanceToSegment(p, a, b) < 18.0) {
        setState(() {
          _selectedEdgeId = edge.id;
          _selectedNodeId = null;
        });
        _openEdgeSheet(edge, graph);
        return;
      }
    }

    setState(() {
      _selectedNodeId = null;
      _selectedEdgeId = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final graph = _filtered;

    if (widget.graph.nodes.isEmpty && widget.graph.edges.isEmpty) {
      return RefreshIndicator(
        color: c.accentFill,
        onRefresh: widget.onRefresh,
        child: ListView(
          children: const [
            SizedBox(height: 48),
            EmptyState(
              icon: Icons.hub_outlined,
              title: 'No topology discovered yet',
              message: 'Run a discovery scan or add monitored devices with uplink parents to view the live topology.',
            ),
          ],
        ),
      );
    }

    final layout = _computeLayout(graph);

    return Column(
      children: [
        // Stats strip + mode toggle
        Padding(
          padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x3, AppSpace.x3, AppSpace.x2),
          child: Column(
            children: [
              MetricStrip(
                items: [
                  MetricStripItem(label: 'Nodes', value: '${graph.stats.nodeCount}', tone: OrbiTone.accent),
                  MetricStripItem(label: 'Links', value: '${graph.stats.edgeCount}'),
                  MetricStripItem(label: 'Confirmed', value: '${graph.stats.confirmedEdges}', tone: OrbiTone.ok),
                  MetricStripItem(label: 'Inferred', value: '${graph.stats.inferredEdges}', tone: OrbiTone.warn),
                ],
              ),
              const SizedBox(height: AppSpace.x2),
              Row(
                children: [
                  Expanded(
                    child: SegmentedButton<_TopologyViewMode>(
                      showSelectedIcon: false,
                      segments: const [
                        ButtonSegment(value: _TopologyViewMode.network, label: Text('Network'), icon: Icon(Icons.layers_outlined, size: 16)),
                        ButtonSegment(value: _TopologyViewMode.sequence, label: Text('Sequence'), icon: Icon(Icons.account_tree_outlined, size: 16)),
                        ButtonSegment(value: _TopologyViewMode.list, label: Text('Links'), icon: Icon(Icons.format_list_bulleted_rounded, size: 16)),
                      ],
                      selected: <_TopologyViewMode>{_mode},
                      onSelectionChanged: (s) => setState(() => _mode = s.first),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: AppSpace.x2),
              AppSearchBar(
                controller: _searchCtrl,
                hintText: 'Search hostname, IP, vendor, subnet...',
                onChanged: (_) => setState(() {}),
              ),
            ],
          ),
        ),

        // Subnet + Confirmed-only filters
        SizedBox(
          height: 44,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: AppSpace.x3),
            children: [
              FilterChip(
                label: const Text('Confirmed only'),
                selected: _confirmedOnly,
                onSelected: (v) => setState(() => _confirmedOnly = v),
              ),
              const SizedBox(width: AppSpace.x2),
              if (widget.graph.subnets.isNotEmpty) ...[
                ChoiceChip(
                  label: const Text('All Subnets'),
                  selected: _selectedSubnet.isEmpty,
                  onSelected: (_) => setState(() => _selectedSubnet = ''),
                ),
                const SizedBox(width: AppSpace.x2),
                for (final sub in widget.graph.subnets) ...[
                  ChoiceChip(
                    label: Text(sub),
                    selected: _selectedSubnet == sub,
                    onSelected: (_) => setState(() => _selectedSubnet = _selectedSubnet == sub ? '' : sub),
                  ),
                  const SizedBox(width: AppSpace.x2),
                ],
              ],
            ],
          ),
        ),

        const SizedBox(height: AppSpace.x1),

        // Main stage
        Expanded(
          child: switch (_mode) {
            _TopologyViewMode.network => _buildIsometricCanvas(context, graph, layout, c),
            _TopologyViewMode.sequence => _buildSequenceView(context, graph, layout, c),
            _TopologyViewMode.list => _buildLinksList(context, graph, c),
          },
        ),
      ],
    );
  }

  Widget _buildIsometricCanvas(
    BuildContext context,
    TopologyGraph graph,
    _TopologyLayout layout,
    OrbiColors c,
  ) {
    return Stack(
      children: [
        Container(
          color: c.bgCanvas,
          child: InteractiveViewer(
            transformationController: _transformCtrl,
            constrained: false,
            boundaryMargin: const EdgeInsets.all(240),
            minScale: 0.3,
            maxScale: 3.0,
            child: GestureDetector(
              onTapUp: (d) => _handleCanvasTap(d, graph, layout),
              child: CustomPaint(
                size: layout.size,
                painter: _IsometricTopologyPainter(
                  graph: graph,
                  layout: layout,
                  colors: c,
                  selectedNodeId: _selectedNodeId,
                  selectedEdgeId: _selectedEdgeId,
                ),
              ),
            ),
          ),
        ),
        // Legend pill (top-left)
        Positioned(
          top: AppSpace.x2,
          left: AppSpace.x3,
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: AppSpace.x2, vertical: 5),
            decoration: BoxDecoration(
              color: c.bgSurface.withValues(alpha: 0.92),
              borderRadius: AppRadius.pill,
              border: Border.all(color: c.border),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                _LegendDot(color: c.ok, label: 'Confirmed'),
                const SizedBox(width: AppSpace.x2),
                _LegendDot(color: c.warn, label: 'Inferred', dashed: true),
              ],
            ),
          ),
        ),
        // Zoom HUD (bottom-right)
        Positioned(
          right: AppSpace.x3,
          bottom: AppSpace.x3,
          child: Container(
            decoration: BoxDecoration(
              color: c.bgSurface.withValues(alpha: 0.94),
              borderRadius: AppRadius.mdAll,
              border: Border.all(color: c.borderStrong),
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                IconButton(
                  tooltip: 'Zoom in',
                  constraints: const BoxConstraints(minWidth: 42, minHeight: 42),
                  icon: const Icon(Icons.add_rounded, size: 20),
                  onPressed: () => _zoomBy(1.25),
                ),
                Divider(height: 1, color: c.border),
                IconButton(
                  tooltip: 'Zoom out',
                  constraints: const BoxConstraints(minWidth: 42, minHeight: 42),
                  icon: const Icon(Icons.remove_rounded, size: 20),
                  onPressed: () => _zoomBy(0.8),
                ),
                Divider(height: 1, color: c.border),
                IconButton(
                  tooltip: 'Fit to screen',
                  constraints: const BoxConstraints(minWidth: 42, minHeight: 42),
                  icon: const Icon(Icons.fit_screen_rounded, size: 18),
                  onPressed: _fitToScreen,
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildSequenceView(
    BuildContext context,
    TopologyGraph graph,
    _TopologyLayout layout,
    OrbiColors c,
  ) {
    final text = Theme.of(context).textTheme;
    Widget buildTierSection(String title, String subtitle, List<TopologyNode> nodes) {
      if (nodes.isEmpty) return const SizedBox.shrink();
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(child: Text(title, style: text.labelLarge?.copyWith(color: c.accentText))),
              Text(subtitle, style: text.bodySmall),
            ],
          ),
          const SizedBox(height: AppSpace.x2),
          for (final n in nodes) ...[
            Builder(
              builder: (_) {
                final tone = n.isOnline
                    ? OrbiTone.ok
                    : (n.isOffline ? OrbiTone.err : (n.isDegraded ? OrbiTone.warn : OrbiTone.accent));
                final outLinks = graph.edges.where((e) => e.source == n.id || e.target == n.id).length;
                return Padding(
                  padding: const EdgeInsets.only(bottom: AppSpace.x2),
                  child: StatusCard(
                    onTap: () => _openNodeSheet(n, graph),
                    padding: const EdgeInsets.all(AppSpace.x3),
                    child: Row(
                      children: [
                        CategoryIconTile(icon: _iconForKind(n.kind)),
                        const SizedBox(width: AppSpace.x3),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(n.label, style: text.bodyLarge, maxLines: 1, overflow: TextOverflow.ellipsis),
                              Text(
                                '${n.ipAddress.isNotEmpty ? n.ipAddress : n.deviceType}  |  $outLinks link(s)',
                                style: AppText.mono(context, size: 12, color: c.textMuted),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ],
                          ),
                        ),
                        StatusPill(label: n.status, tone: tone, compact: true),
                      ],
                    ),
                  ),
                );
              },
            ),
          ],
          const SizedBox(height: AppSpace.x2),
        ],
      );
    }

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: widget.onRefresh,
      child: ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          buildTierSection('TIER 1 - CORE & EDGE', 'Internet / Firewall / Router', layout.tier0),
          if (layout.tier0.isNotEmpty && layout.tier1.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpace.x2),
              child: Icon(Icons.arrow_downward_rounded, color: c.accentText),
            ),
          buildTierSection('TIER 2 - AGGREGATION', 'OLT / Switch / Server', layout.tier1),
          if (layout.tier1.isNotEmpty && layout.tier2.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpace.x2),
              child: Icon(Icons.arrow_downward_rounded, color: c.accentText),
            ),
          buildTierSection('TIER 3 - ACCESS & ENDPOINTS', 'AP / UPS / Camera / ONU', layout.tier2),
        ],
      ),
    );
  }

  Widget _buildLinksList(BuildContext context, TopologyGraph graph, OrbiColors c) {
    final text = Theme.of(context).textTheme;
    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: widget.onRefresh,
      child: graph.edges.isEmpty
          ? ListView(
              children: const [
                SizedBox(height: 48),
                EmptyState(
                  icon: Icons.link_off_rounded,
                  title: 'No links match filter',
                  message: 'Clear Confirmed-only or Subnet filters to inspect inferred edges.',
                ),
              ],
            )
          : ListView.separated(
              padding: const EdgeInsets.all(AppSpace.x4),
              itemCount: graph.edges.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
              itemBuilder: (context, idx) {
                final e = graph.edges[idx];
                final src = graph.nodeById(e.source)?.label ?? e.source;
                final dst = graph.nodeById(e.target)?.label ?? e.target;
                return StatusCard(
                  onTap: () => _openEdgeSheet(e, graph),
                  padding: const EdgeInsets.all(AppSpace.x3),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(child: Text(src, style: text.bodyMedium?.copyWith(color: c.textPrimary), maxLines: 1, overflow: TextOverflow.ellipsis)),
                          Padding(
                            padding: const EdgeInsets.symmetric(horizontal: AppSpace.x2),
                            child: Icon(Icons.compare_arrows_rounded, size: 18, color: e.isConfirmed ? c.okText : c.warnText),
                          ),
                          Expanded(child: Text(dst, style: text.bodyMedium?.copyWith(color: c.textPrimary), textAlign: TextAlign.end, maxLines: 1, overflow: TextOverflow.ellipsis)),
                        ],
                      ),
                      const SizedBox(height: AppSpace.x2),
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              e.portLabel,
                              style: AppText.mono(context, size: 12, color: c.textMuted),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          StatusPill(
                            label: e.protocol.isNotEmpty ? e.protocol : (e.isConfirmed ? 'CONFIRMED' : 'INFERRED'),
                            tone: e.isConfirmed ? OrbiTone.ok : OrbiTone.warn,
                            compact: true,
                          ),
                        ],
                      ),
                    ],
                  ),
                );
              },
            ),
    );
  }

  static IconData _iconForKind(String kind) => switch (kind) {
        'olt' => Icons.router_rounded,
        'router' => Icons.device_hub_rounded,
        'switch' => Icons.settings_ethernet_rounded,
        'firewall' => Icons.shield_outlined,
        'server' => Icons.dns_outlined,
        'wireless' => Icons.wifi_rounded,
        'power' => Icons.battery_charging_full_rounded,
        'camera' => Icons.videocam_outlined,
        'internet' => Icons.cloud_outlined,
        _ => Icons.devices_other_rounded,
      };
}

class _TopologyLayout {
  const _TopologyLayout({
    required this.size,
    required this.positions,
    required this.tier0,
    required this.tier1,
    required this.tier2,
  });

  final Size size;
  final Map<String, Offset> positions;
  final List<TopologyNode> tier0;
  final List<TopologyNode> tier1;
  final List<TopologyNode> tier2;
}

class _IsometricTopologyPainter extends CustomPainter {
  const _IsometricTopologyPainter({
    required this.graph,
    required this.layout,
    required this.colors,
    required this.selectedNodeId,
    required this.selectedEdgeId,
  });

  final TopologyGraph graph;
  final _TopologyLayout layout;
  final OrbiColors colors;
  final String? selectedNodeId;
  final String? selectedEdgeId;

  @override
  void paint(Canvas canvas, Size size) {
    _drawIsometricGrid(canvas, size);
    _drawEdges(canvas);
    _drawNodes(canvas);
  }

  void _drawIsometricGrid(Canvas canvas, Size size) {
    final p = Paint()
      ..color = colors.border.withValues(alpha: colors.isDark ? 0.35 : 0.45)
      ..strokeWidth = 0.8
      ..style = PaintingStyle.stroke;

    const double tileW = 84;
    const double tileH = 48.5;
    for (double y = -tileH; y < size.height + tileH; y += tileH) {
      for (double x = -tileW; x < size.width + tileW; x += tileW) {
        final path = Path()
          ..moveTo(x + tileW / 2, y)
          ..lineTo(x + tileW, y + tileH / 2)
          ..lineTo(x + tileW / 2, y + tileH)
          ..lineTo(x, y + tileH / 2)
          ..close();
        canvas.drawPath(path, p);
      }
    }
  }

  void _drawEdges(Canvas canvas) {
    for (final edge in graph.edges) {
      final a = layout.positions[edge.source];
      final b = layout.positions[edge.target];
      if (a == null || b == null) continue;

      final isSelected = edge.id == selectedEdgeId;
      final lineColor = isSelected
          ? colors.accentFill
          : (edge.isConfirmed ? colors.ok : colors.warn);

      final paint = Paint()
        ..color = lineColor.withValues(alpha: isSelected ? 1.0 : 0.82)
        ..strokeWidth = isSelected ? 3.0 : (edge.isConfirmed ? 2.0 : 1.5)
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round;

      if (edge.isConfirmed) {
        canvas.drawLine(a, b, paint);
      } else {
        _drawDashedLine(canvas, a, b, paint);
      }

      // Draw protocol pill on midpoint when edge is confirmed or selected
      if (edge.isConfirmed || isSelected) {
        final mid = Offset((a.dx + b.dx) / 2, (a.dy + b.dy) / 2);
        final tag = edge.protocol.isNotEmpty ? edge.protocol : 'LINK';
        final tp = TextPainter(
          text: TextSpan(
            text: tag,
            style: TextStyle(
              fontSize: 9.5,
              fontWeight: FontWeight.w700,
              color: lineColor,
            ),
          ),
          textDirection: TextDirection.ltr,
        )..layout();
        final rect = Rect.fromCenter(
          center: mid,
          width: tp.width + 10,
          height: tp.height + 4,
        );
        canvas.drawRRect(
          RRect.fromRectAndRadius(rect, const Radius.circular(6)),
          Paint()..color = colors.bgSurface.withValues(alpha: 0.94),
        );
        canvas.drawRRect(
          RRect.fromRectAndRadius(rect, const Radius.circular(6)),
          Paint()
            ..color = lineColor.withValues(alpha: 0.55)
            ..style = PaintingStyle.stroke
            ..strokeWidth = 0.8,
        );
        tp.paint(canvas, Offset(mid.dx - tp.width / 2, mid.dy - tp.height / 2));
      }
    }
  }

  void _drawDashedLine(Canvas canvas, Offset a, Offset b, Paint paint) {
    final total = (b - a).distance;
    if (total <= 0) return;
    final dir = (b - a) / total;
    const double dash = 7;
    const double gap = 5;
    double dist = 0;
    while (dist < total) {
      final end = math.min(dist + dash, total);
      canvas.drawLine(a + dir * dist, a + dir * end, paint);
      dist += dash + gap;
    }
  }

  void _drawNodes(Canvas canvas) {
    for (final node in graph.nodes) {
      final pos = layout.positions[node.id];
      if (pos == null) continue;
      final isSelected = node.id == selectedNodeId;
      final statusColor = node.isOnline
          ? colors.ok
          : (node.isOffline ? colors.err : (node.isDegraded ? colors.warn : colors.accentFill));

      // Subtle glow halo for selected or offline nodes
      if (isSelected || node.isOffline) {
        canvas.drawCircle(
          pos,
          44,
          Paint()..color = (isSelected ? colors.accentFill : colors.err).withValues(alpha: 0.16),
        );
      }

      // Draw crisp isometric 3D wireframe hardware box
      _drawIsometricSymbol(canvas, pos, node.kind, isSelected ? colors.accentFill : statusColor);

      // Status LED dot on top-right
      canvas.drawCircle(Offset(pos.dx + 32, pos.dy - 18), 5.5, Paint()..color = colors.bgCanvas);
      canvas.drawCircle(Offset(pos.dx + 32, pos.dy - 18), 4.0, Paint()..color = statusColor);

      // Label plate beneath node
      final nameTp = TextPainter(
        text: TextSpan(
          text: node.label.length > 18 ? '${node.label.substring(0, 17)}...' : node.label,
          style: TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w700,
            color: colors.textPrimary,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout(maxWidth: 140);

      final ipText = node.ipAddress.isNotEmpty ? node.ipAddress : node.deviceType;
      final ipTp = TextPainter(
        text: TextSpan(
          text: ipText,
          style: TextStyle(
            fontSize: 9.5,
            fontFamily: 'JetBrainsMono',
            color: colors.textMuted,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout(maxWidth: 140);

      final plateW = math.max(nameTp.width, ipTp.width) + 14;
      final plateH = nameTp.height + ipTp.height + 7;
      final plateTop = pos.dy + 34;
      final plateRect = RRect.fromRectAndRadius(
        Rect.fromLTWH(pos.dx - plateW / 2, plateTop, plateW, plateH),
        const Radius.circular(6),
      );
      canvas.drawRRect(plateRect, Paint()..color = colors.bgSurface.withValues(alpha: 0.94));
      canvas.drawRRect(
        plateRect,
        Paint()
          ..color = isSelected ? colors.accentFill : colors.border
          ..style = PaintingStyle.stroke
          ..strokeWidth = isSelected ? 1.5 : 0.9,
      );
      nameTp.paint(canvas, Offset(pos.dx - nameTp.width / 2, plateTop + 3));
      ipTp.paint(canvas, Offset(pos.dx - ipTp.width / 2, plateTop + 3 + nameTp.height));
    }
  }

  void _drawIsometricSymbol(Canvas canvas, Offset c, String kind, Color stroke) {
    final fillTop = colors.bgElevated;
    final fillLeft = colors.bgSubtle;
    final fillRight = colors.bgSurface;
    final shadow = Colors.black.withValues(alpha: colors.isDark ? 0.42 : 0.12);

    final strokePaint = Paint()
      ..color = stroke
      ..strokeWidth = 1.6
      ..style = PaintingStyle.stroke
      ..strokeJoin = StrokeJoin.round;

    if (kind == 'internet') {
      final oval = Rect.fromCenter(center: c, width: 64, height: 42);
      canvas.drawOval(oval.shift(const Offset(0, 8)), Paint()..color = shadow);
      canvas.drawOval(oval, Paint()..color = fillTop);
      canvas.drawOval(oval, strokePaint);
      canvas.drawCircle(c, 12, Paint()..color = fillLeft);
      canvas.drawCircle(c, 12, strokePaint..strokeWidth = 1.1);
      canvas.drawLine(Offset(c.dx - 12, c.dy), Offset(c.dx + 12, c.dy), strokePaint);
      return;
    }

    final bool isTall = kind == 'server' || kind == 'power';
    final double w = (kind == 'olt' || kind == 'switch') ? 36 : 30;
    final double h = isTall ? 38 : 16;
    final double topY = isTall ? c.dy - 26 : c.dy - 14;

    // Ground shadow diamond
    final shadowPath = Path()
      ..moveTo(c.dx - w, topY + 12 + h + 6)
      ..lineTo(c.dx, topY + 26 + h + 6)
      ..lineTo(c.dx + w, topY + 12 + h + 6)
      ..lineTo(c.dx, topY - 2 + h + 6)
      ..close();
    canvas.drawPath(shadowPath, Paint()..color = shadow);

    // Top face
    final topFace = Path()
      ..moveTo(c.dx, topY - 12)
      ..lineTo(c.dx + w, topY + 4)
      ..lineTo(c.dx, topY + 20)
      ..lineTo(c.dx - w, topY + 4)
      ..close();
    canvas.drawPath(topFace, Paint()..color = fillTop);
    canvas.drawPath(topFace, strokePaint);

    // Left face
    final leftFace = Path()
      ..moveTo(c.dx - w, topY + 4)
      ..lineTo(c.dx, topY + 20)
      ..lineTo(c.dx, topY + 20 + h)
      ..lineTo(c.dx - w, topY + 4 + h)
      ..close();
    canvas.drawPath(leftFace, Paint()..color = fillLeft);
    canvas.drawPath(leftFace, strokePaint);

    // Right face
    final rightFace = Path()
      ..moveTo(c.dx, topY + 20)
      ..lineTo(c.dx + w, topY + 4)
      ..lineTo(c.dx + w, topY + 4 + h)
      ..lineTo(c.dx, topY + 20 + h)
      ..close();
    canvas.drawPath(rightFace, Paint()..color = fillRight);
    canvas.drawPath(rightFace, strokePaint);

    // Hardware details matching isometric-topology.js
    final detail = Paint()
      ..color = stroke
      ..strokeWidth = 1.3
      ..style = PaintingStyle.stroke;

    if (kind == 'router') {
      canvas.drawLine(Offset(c.dx + 8, topY - 4), Offset(c.dx + 8, topY - 24), detail..strokeWidth = 1.7);
      canvas.drawCircle(Offset(c.dx + 8, topY - 26), 2.8, Paint()..color = stroke);
    } else if (kind == 'wireless') {
      canvas.drawLine(Offset(c.dx, topY), Offset(c.dx, topY - 18), detail..strokeWidth = 1.6);
      canvas.drawArc(Rect.fromCircle(center: Offset(c.dx, topY - 14), radius: 10), -math.pi * 0.8, math.pi * 0.6, false, detail);
      canvas.drawArc(Rect.fromCircle(center: Offset(c.dx, topY - 14), radius: 16), -math.pi * 0.8, math.pi * 0.6, false, detail);
    } else if (kind == 'olt' || kind == 'switch') {
      for (var i = 0; i < 4; i++) {
        final px = c.dx - w + 7 + i * 7.0;
        final py = topY + 12 + i * 3.8;
        canvas.drawCircle(Offset(px, py + 4), 1.6, Paint()..color = stroke);
      }
      canvas.drawLine(Offset(c.dx + 8, topY + 24), Offset(c.dx + w - 6, topY + 11), detail);
    } else if (kind == 'server') {
      canvas.drawLine(Offset(c.dx - w + 5, topY + 16), Offset(c.dx - 5, topY + 30), detail);
      canvas.drawLine(Offset(c.dx - w + 5, topY + 28), Offset(c.dx - 5, topY + 42), detail);
      canvas.drawLine(Offset(c.dx - w + 5, topY + 40), Offset(c.dx - 5, topY + 54), detail);
    } else if (kind == 'firewall') {
      final shield = Path()
        ..moveTo(c.dx, topY - 5)
        ..lineTo(c.dx + 10, topY + 1)
        ..lineTo(c.dx + 7, topY + 11)
        ..lineTo(c.dx, topY + 15)
        ..lineTo(c.dx - 7, topY + 11)
        ..lineTo(c.dx - 10, topY + 1)
        ..close();
      canvas.drawPath(shield, detail);
    }
  }

  @override
  bool shouldRepaint(covariant _IsometricTopologyPainter old) =>
      old.graph != graph ||
      old.selectedNodeId != selectedNodeId ||
      old.selectedEdgeId != selectedEdgeId ||
      old.colors != colors;
}

class _LegendDot extends StatelessWidget {
  const _LegendDot({required this.color, required this.label, this.dashed = false});
  final Color color;
  final String label;
  final bool dashed;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 14,
          height: dashed ? 2 : 3,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(2),
          ),
        ),
        const SizedBox(width: 4),
        Text(label, style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11)),
      ],
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({required this.label, required this.value, this.mono = false, this.onCopy});
  final String label;
  final String value;
  final bool mono;
  final VoidCallback? onCopy;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpace.x2),
      child: Row(
        children: [
          Expanded(flex: 2, child: Text(label, style: text.bodySmall)),
          Expanded(
            flex: 3,
            child: Row(
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                Flexible(
                  child: Text(
                    value,
                    style: mono ? AppText.mono(context, size: 12) : text.bodyMedium,
                    textAlign: TextAlign.end,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                if (onCopy != null)
                  IconButton(
                    tooltip: 'Copy',
                    constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                    padding: EdgeInsets.zero,
                    icon: const Icon(Icons.copy_rounded, size: 14),
                    onPressed: onCopy,
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

double _distanceToSegment(Offset p, Offset a, Offset b) {
  final ab = b - a;
  final lenSq = ab.dx * ab.dx + ab.dy * ab.dy;
  if (lenSq == 0) return (p - a).distance;
  final t = (((p.dx - a.dx) * ab.dx + (p.dy - a.dy) * ab.dy) / lenSq).clamp(0.0, 1.0);
  final proj = Offset(a.dx + t * ab.dx, a.dy + t * ab.dy);
  return (p - proj).distance;
}
