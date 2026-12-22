import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/charts/charts.dart';
import '../../core/errors/app_failure.dart';
import '../../core/native/qr_payload_parser.dart';
import '../../core/native/qr_scanner_sheet.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_theme.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import '../tools/orbi_models.dart';
import 'olt_models.dart';
import 'olt_repository.dart';

/// Flagship 5-tab OLT Detail console: Summary | ONUs | PONs | Optics | Alarms.
/// Fixes substring PON matching (uses exact integer pon_id) and removes 60-item ONU cap.
class OltDetailPage extends ConsumerStatefulWidget {
  const OltDetailPage({super.key, required this.oltId});
  final int oltId;

  @override
  ConsumerState<OltDetailPage> createState() => _OltDetailPageState();
}

class _OltDetailPageState extends ConsumerState<OltDetailPage>
    with SingleTickerProviderStateMixin {
  late final TabController _tabCtrl;
  final TextEditingController _onuSearchCtrl = TextEditingController();
  final ScrollController _onuScrollCtrl = ScrollController();
  CancelToken? _onuCancel;
  Timer? _searchDebounce;

  OltOverviewData? _overview;
  bool _loadingOverview = true;
  bool _polling = false;
  AppFailure? _overviewError;

  // ONUs paginated state (exact pon_id filter!)
  List<OltOnuListItem> _onus = const <OltOnuListItem>[];
  int? _selectedPonId;
  String _onuStatus = ''; // '', ONLINE, OFFLINE
  int _onuPage = 1;
  int _onuTotal = 0;
  bool _onuHasMore = false;
  bool _loadingOnus = false;
  bool _loadingMoreOnus = false;
  String _ponSort = 'los'; // los, rx, temp

  @override
  void initState() {
    super.initState();
    _tabCtrl = TabController(length: 5, vsync: this);
    _onuScrollCtrl.addListener(_onOnuScroll);
    unawaited(_loadOverview());
    unawaited(_loadOnus(reset: true));
  }

  @override
  void dispose() {
    _searchDebounce?.cancel();
    _onuCancel?.cancel('OLT screen closed');
    _onuScrollCtrl.dispose();
    _onuSearchCtrl.dispose();
    _tabCtrl.dispose();
    super.dispose();
  }

  void _onOnuScroll() {
    if (!_onuScrollCtrl.hasClients || _loadingMoreOnus || !_onuHasMore) return;
    if (_onuScrollCtrl.position.pixels >= _onuScrollCtrl.position.maxScrollExtent - 280) {
      unawaited(_loadOnus(reset: false));
    }
  }

  Future<void> _loadOverview() async {
    setState(() {
      _loadingOverview = _overview == null;
      _overviewError = null;
    });
    try {
      final data = await ref.read(oltRepositoryProvider).fetchOverview(widget.oltId);
      if (!mounted) return;
      setState(() {
        _overview = data;
        _loadingOverview = false;
      });
    } on AppFailure catch (e) {
      if (!mounted) return;
      setState(() {
        _overviewError = e;
        _loadingOverview = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _overviewError = const UnknownFailure(message: 'Unable to load OLT overview.');
        _loadingOverview = false;
      });
    }
  }

  Future<void> _loadOnus({required bool reset}) async {
    if (reset) {
      _onuCancel?.cancel('Superseded ONU query');
      _onuCancel = CancelToken();
      setState(() => _loadingOnus = true);
    } else {
      if (_loadingMoreOnus || !_onuHasMore) return;
      setState(() => _loadingMoreOnus = true);
    }

    final targetPage = reset ? 1 : _onuPage + 1;
    try {
      final res = await ref.read(oltRepositoryProvider).fetchOnus(
            widget.oltId,
            ponId: _selectedPonId,
            status: _onuStatus.isEmpty ? null : _onuStatus,
            search: _onuSearchCtrl.text,
            page: targetPage,
            perPage: 50,
            cancelToken: _onuCancel,
          );
      if (!mounted) return;
      setState(() {
        if (reset) {
          _onus = res.items;
        } else {
          final seen = _onus.map((o) => o.id).toSet();
          _onus = <OltOnuListItem>[
            ..._onus,
            ...res.items.where((o) => seen.add(o.id)),
          ];
        }
        _onuPage = res.page;
        _onuTotal = res.total;
        _onuHasMore = res.hasMore;
        _loadingOnus = false;
        _loadingMoreOnus = false;
      });
    } on CancelledFailure {
      // Ignored cleanly
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loadingOnus = false;
        _loadingMoreOnus = false;
      });
    }
  }

  Future<void> _triggerPoll() async {
    setState(() => _polling = true);
    try {
      await ref.read(oltRepositoryProvider).triggerPoll(widget.oltId);
      await _loadOverview();
      if (mounted) AppSnack.showSuccess(context, 'OLT poll completed.');
    } on AppFailure catch (e) {
      if (mounted) AppSnack.showError(context, e.message);
    } catch (_) {
      if (mounted) AppSnack.showError(context, 'Poll failed.');
    } finally {
      if (mounted) setState(() => _polling = false);
    }
  }

  void _jumpToPonOnus(int ponId) {
    setState(() {
      _selectedPonId = ponId;
      _onuStatus = '';
    });
    _tabCtrl.animateTo(1);
    unawaited(_loadOnus(reset: true));
  }

  Future<void> _openMacsSheet() async {
    unawaited(
      AppBottomSheet.show<void>(
        context: context,
        title: 'MAC Table',
        subtitle: 'Normalized separator-insensitive lookup',
        child: _MacTableSheetBody(oltId: widget.oltId),
      ),
    );
  }

  Future<void> _openAutofindSheet() async {
    unawaited(
      AppBottomSheet.show<void>(
        context: context,
        title: 'Auto-Find ONUs',
        subtitle: 'Unregistered ONUs detected on this OLT',
        child: _AutofindSheetBody(oltId: widget.oltId),
      ),
    );
  }

  Future<void> _scanOnuSerial() async {
    final payload = await showQrScannerSheet(
      context,
      title: 'Scan ONU Serial or MAC',
      hint: 'Filter this OLT by scanned serial or MAC barcode.',
    );
    if (!mounted || payload == null) return;
    if (payload is QrAssetTagPayload && payload.identifier.isNotEmpty) {
      _onuSearchCtrl.text = payload.identifier;
      _tabCtrl.animateTo(1);
      unawaited(_loadOnus(reset: true));
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final overview = _overview;
    final olt = overview?.olt;
    final alarmCount = overview?.alarms.length ?? 0;

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        titleSpacing: 0,
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Flexible(
                  child: Text(
                    olt?.name ?? 'OLT #${widget.oltId}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w700,
                          fontSize: 16.5,
                        ),
                  ),
                ),
                if (olt != null) ...[
                  const SizedBox(width: 8),
                  _OltInlineStatus(status: olt.status),
                ],
              ],
            ),
            if (olt != null) ...[
              const SizedBox(height: 1),
              Text(
                _subtitleForOlt(olt),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: AppText.mono(context, size: 11.5, color: c.textMuted),
              ),
            ],
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Ask Orbi about this OLT',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            icon: const Icon(Icons.auto_awesome_outlined, size: 20),
            onPressed: () {
              final targetName = olt?.name ?? 'OLT #${widget.oltId}';
              unawaited(
                context.push(
                  AppRoutes.assistant,
                  extra: OrbiLaunchArgs(
                    initialContext: <String, Object?>{
                      'screen': 'olt-details',
                      'olt_id': widget.oltId,
                      'device_id': widget.oltId,
                    },
                    initialPrompt: 'Check health of $targetName',
                  ),
                ),
              );
            },
          ),
          IconButton(
            tooltip: 'Poll OLT now',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            onPressed: _polling ? null : () => unawaited(_triggerPoll()),
            icon: _polling
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.refresh_rounded, size: 21),
          ),
        ],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(44),
          child: Container(
            decoration: BoxDecoration(
              border: Border(bottom: BorderSide(color: c.border, width: 1)),
            ),
            child: TabBar(
              controller: _tabCtrl,
              isScrollable: false,
              labelPadding: EdgeInsets.zero,
              dividerColor: Colors.transparent,
              indicatorSize: TabBarIndicatorSize.label,
              indicatorColor: c.accentFill,
              indicatorWeight: 2.5,
              labelColor: c.accentText,
              unselectedLabelColor: c.textMuted,
              labelStyle: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700),
              unselectedLabelStyle: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w500),
              tabs: [
                const Tab(height: 44, text: 'Summary'),
                const Tab(height: 44, text: 'ONUs'),
                const Tab(height: 44, text: 'PONs'),
                const Tab(height: 44, text: 'Optics'),
                Tab(
                  height: 44,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      const Text('Alarms'),
                      if (alarmCount > 0) ...[
                        const SizedBox(width: 4),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                          decoration: BoxDecoration(
                            color: const Color(0xFFDC2626),
                            borderRadius: AppRadius.pill,
                          ),
                          child: Text(
                            '$alarmCount',
                            style: const TextStyle(
                              fontSize: 9.5,
                              fontWeight: FontWeight.w800,
                              color: Colors.white,
                              height: 1.2,
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
      body: _loadingOverview
          ? const Padding(
              padding: EdgeInsets.all(AppSpace.x4),
              child: SkeletonCardList(count: 4),
            )
          : _overviewError != null && overview == null
              ? ErrorState(
                  message: _overviewError!.message,
                  technicalDetail: _overviewError!.technicalDetail,
                  onRetry: () => unawaited(_loadOverview()),
                )
              : overview == null
                  ? const EmptyState(
                      icon: Icons.router_rounded,
                      title: 'OLT unavailable',
                      message: 'Could not load OLT overview.',
                    )
                  : TabBarView(
                      controller: _tabCtrl,
                      children: [
                        _buildSummaryTab(overview),
                        _buildOnusTab(overview),
                        _buildPonsTab(overview),
                        _buildOpticsTab(overview),
                        _buildAlarmsTab(overview),
                      ],
                    ),
    );
  }

  Widget _buildSummaryTab(OltOverviewData data) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final olt = data.olt;
    final opt = data.opticalSummary;
    final otherOffline = (olt.offlineOnus - olt.losOnus).clamp(0, olt.totalOnus);
    final onlinePct = olt.totalOnus > 0 ? (olt.onlineOnus / olt.totalOnus * 100) : null;
    final vendorModel = [
      _cleanText(olt.vendor),
      _cleanText(olt.model),
    ].where((s) => s.isNotEmpty).join(' ');

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: _loadOverview,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x4, AppSpace.x4, AppSpace.x8),
        children: [
          if (data.alarms.isNotEmpty) ...[
            _MinimalAlarmBanner(
              count: data.alarms.length,
              onTap: () => _tabCtrl.animateTo(4),
            ),
            const SizedBox(height: AppSpace.x3),
          ],

          // Clean 3-column typographic vitals (zero redundant horizontal bars)
          _MinimalSurface(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                IntrinsicHeight(
                  child: Row(
                    children: [
                      Expanded(
                        child: _VitalCell(
                          label: 'CPU',
                          value: olt.cpuUsage != null ? '${olt.cpuUsage!.round()}%' : Formatters.missing,
                          sublabel: 'Load',
                          color: _thresholdColor(context, olt.cpuUsage, warn: 75, crit: 90),
                        ),
                      ),
                      VerticalDivider(width: 1, thickness: 1, color: c.border),
                      Expanded(
                        child: _VitalCell(
                          label: 'MEMORY',
                          value: olt.memoryUsage != null ? '${olt.memoryUsage!.round()}%' : Formatters.missing,
                          sublabel: 'RAM',
                          color: _thresholdColor(context, olt.memoryUsage, warn: 80, crit: 92),
                        ),
                      ),
                      VerticalDivider(width: 1, thickness: 1, color: c.border),
                      Expanded(
                        child: _VitalCell(
                          label: 'TEMP',
                          value: olt.temperature != null ? '${olt.temperature!.round()}°C' : Formatters.missing,
                          sublabel: 'Chassis',
                          color: _thresholdColor(context, olt.temperature, warn: 55, crit: 65),
                        ),
                      ),
                    ],
                  ),
                ),
                if (vendorModel.isNotEmpty || olt.uptimeSeconds > 0 || (olt.latencyMs ?? 0) > 0) ...[
                  Divider(height: 1, color: c.border),
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                    child: Wrap(
                      spacing: 12,
                      runSpacing: 4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        if (vendorModel.isNotEmpty)
                          Text(
                            vendorModel,
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: c.textSecondary,
                            ),
                          ),
                        if (olt.uptimeSeconds > 0)
                          Text(
                            'Up ${Formatters.uptime(olt.uptimeSeconds)}',
                            style: AppText.mono(context, size: 11.5, color: c.textMuted),
                          ),
                        if (olt.latencyMs != null && olt.latencyMs! > 0)
                          Text(
                            Formatters.latencyMs(olt.latencyMs, isOnline: olt.isOnline),
                            style: AppText.mono(
                              context,
                              size: 11.5,
                              weight: FontWeight.w600,
                              color: _thresholdColor(context, olt.latencyMs, warn: 50, crit: 150),
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),

          // Minimal ONU Fleet Summary (clean numbers + balanced action strip)
          _MinimalSurface(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 14, 16, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Text(
                            'ONU State',
                            style: text.titleSmall?.copyWith(fontWeight: FontWeight.w700),
                          ),
                          const Spacer(),
                          if (onlinePct != null)
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                              decoration: BoxDecoration(
                                color: c.ok.withValues(alpha: 0.12),
                                borderRadius: AppRadius.pill,
                              ),
                              child: Text(
                                '${onlinePct.toStringAsFixed(0)}% online',
                                style: AppText.mono(
                                  context,
                                  size: 11,
                                  weight: FontWeight.w700,
                                  color: c.okText,
                                ),
                              ),
                            ),
                          const SizedBox(width: 8),
                          Text(
                            '${olt.onlineOnus}/${olt.totalOnus}',
                            style: AppText.mono(
                              context,
                              size: 13,
                              weight: FontWeight.w700,
                              color: c.textPrimary,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 14),
                      Row(
                        children: [
                          Expanded(
                            child: _OnuStatColumn(
                              dotColor: const Color(0xFF059669),
                              label: 'Online',
                              value: olt.onlineOnus,
                              valueColor: c.textPrimary,
                            ),
                          ),
                          Expanded(
                            child: _OnuStatColumn(
                              dotColor: olt.losOnus > 0 ? const Color(0xFFDC2626) : c.textMuted,
                              label: 'LOS',
                              value: olt.losOnus,
                              valueColor: olt.losOnus > 0 ? const Color(0xFFDC2626) : c.textMuted,
                            ),
                          ),
                          Expanded(
                            child: _OnuStatColumn(
                              dotColor: otherOffline > 0 ? const Color(0xFFD97706) : c.textMuted,
                              label: 'Offline',
                              value: otherOffline,
                              valueColor: otherOffline > 0 ? const Color(0xFFD97706) : c.textMuted,
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                Divider(height: 1, color: c.border),
                IntrinsicHeight(
                  child: Row(
                    children: [
                      Expanded(
                        child: _InlineCardAction(
                          icon: Icons.lan_outlined,
                          label: 'MAC Table',
                          onTap: _openMacsSheet,
                        ),
                      ),
                      VerticalDivider(width: 1, thickness: 1, color: c.border),
                      Expanded(
                        child: _InlineCardAction(
                          icon: Icons.radar_rounded,
                          label: 'Auto-Find',
                          onTap: _openAutofindSheet,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),

          // Optical Health: clean 2x2 tabular grid (no fat redundant bar!)
          if (opt.total > 0) ...[
            _MinimalSurface(
              onTap: () => _tabCtrl.animateTo(1),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 14, 14, 10),
                    child: Row(
                      children: [
                        Text(
                          'Optical Health',
                          style: text.titleSmall?.copyWith(fontWeight: FontWeight.w700),
                        ),
                        const Spacer(),
                        Text(
                          '${opt.total} ONUs',
                          style: AppText.mono(context, size: 11.5, color: c.textMuted),
                        ),
                        const SizedBox(width: 4),
                        Icon(Icons.chevron_right_rounded, size: 18, color: c.textMuted),
                      ],
                    ),
                  ),
                  Divider(height: 1, color: c.border),
                  IntrinsicHeight(
                    child: Row(
                      children: [
                        Expanded(
                          child: _OpticalCell(
                            label: 'Optimal',
                            count: opt.optimal,
                            total: opt.total,
                            color: const Color(0xFF059669),
                          ),
                        ),
                        VerticalDivider(width: 1, thickness: 1, color: c.border),
                        Expanded(
                          child: _OpticalCell(
                            label: 'Marginal',
                            count: opt.marginal,
                            total: opt.total,
                            color: const Color(0xFFD97706),
                          ),
                        ),
                      ],
                    ),
                  ),
                  Divider(height: 1, color: c.border),
                  IntrinsicHeight(
                    child: Row(
                      children: [
                        Expanded(
                          child: _OpticalCell(
                            label: 'Critical',
                            count: opt.critical,
                            total: opt.total,
                            color: const Color(0xFFDC2626),
                          ),
                        ),
                        VerticalDivider(width: 1, thickness: 1, color: c.border),
                        Expanded(
                          child: _OpticalCell(
                            label: 'No DDM',
                            count: opt.noddm,
                            total: opt.total,
                            color: const Color(0xFF64748B),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: AppSpace.x4),
          ],

          // PON Ports: crisp grouped list with hairline dividers
          if (data.pons.isNotEmpty) ...[
            Padding(
              padding: const EdgeInsets.only(left: 2, bottom: 8, right: 2),
              child: Row(
                children: [
                  Text(
                    'PON Ports',
                    style: text.titleSmall?.copyWith(fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(width: 8),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 1.5),
                    decoration: BoxDecoration(
                      color: c.bgElevated,
                      borderRadius: AppRadius.pill,
                      border: Border.all(color: c.border),
                    ),
                    child: Text(
                      '${data.pons.length}',
                      style: AppText.mono(context, size: 11, weight: FontWeight.w700, color: c.textSecondary),
                    ),
                  ),
                ],
              ),
            ),
            _MinimalSurface(
              child: Column(
                children: [
                  for (var i = 0; i < data.pons.length; i++) ...[
                    if (i > 0) Divider(height: 1, indent: 16, endIndent: 16, color: c.border),
                    _PonSummaryRow(
                      pon: data.pons[i],
                      onTap: () => _jumpToPonOnus(data.pons[i].id),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildOnusTab(OltOverviewData data) {
    final c = context.orbi;
    final selectedPon = data.pons.where((p) => p.id == _selectedPonId).firstOrNull;

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(AppSpace.x4, AppSpace.x2, AppSpace.x4, AppSpace.x1),
          child: AppSearchBar(
            controller: _onuSearchCtrl,
            hintText: 'Search ONU name, serial, MAC...',
            onQrTap: _scanOnuSerial,
            onChanged: (_) {
              _searchDebounce?.cancel();
              _searchDebounce = Timer(const Duration(milliseconds: 280), () {
                unawaited(_loadOnus(reset: true));
              });
            },
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(AppSpace.x3, 0, AppSpace.x3, AppSpace.x1),
          child: AppFilterChips<String>(
            selected: _onuStatus,
            onSelected: (next) {
              setState(() => _onuStatus = next);
              unawaited(_loadOnus(reset: true));
            },
            items: const <AppChipItem<String>>[
              AppChipItem<String>(value: '', label: 'All'),
              AppChipItem<String>(value: 'ONLINE', label: 'Online'),
              AppChipItem<String>(value: 'OFFLINE', label: 'Offline'),
            ],
          ),
        ),
        if (selectedPon != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(AppSpace.x4, 0, AppSpace.x4, AppSpace.x1),
            child: Align(
              alignment: Alignment.centerLeft,
              child: InputChip(
                label: Text('Exact PON: ${selectedPon.name}'),
                onDeleted: () {
                  setState(() => _selectedPonId = null);
                  unawaited(_loadOnus(reset: true));
                },
              ),
            ),
          ),
        Divider(color: c.border, height: 1),
        Expanded(
          child: _loadingOnus
              ? ListView(
                  padding: const EdgeInsets.all(AppSpace.x4),
                  children: const [SkeletonCardList(count: 6)],
                )
              : _onus.isEmpty
                  ? const EmptyState(
                      icon: Icons.settings_input_hdmi_outlined,
                      title: 'No ONUs match',
                      message: 'Adjust PON filter or search keyword.',
                    )
                  : ListView.builder(
                      controller: _onuScrollCtrl,
                      padding: const EdgeInsets.all(AppSpace.x4),
                      itemCount: _onus.length + 1,
                      itemBuilder: (context, idx) {
                        if (idx >= _onus.length) {
                          if (_loadingMoreOnus) {
                            return const Padding(
                              padding: EdgeInsets.all(AppSpace.x4),
                              child: Center(child: CircularProgressIndicator(strokeWidth: 2)),
                            );
                          }
                          return Padding(
                            padding: const EdgeInsets.symmetric(vertical: AppSpace.x3),
                            child: Text(
                              'Showing ${_onus.length} of $_onuTotal ONUs',
                              textAlign: TextAlign.center,
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          );
                        }
                        final onu = _onus[idx];
                        return Padding(
                          padding: const EdgeInsets.only(bottom: AppSpace.x2),
                          child: _OnuRowCard(
                            onu: onu,
                            onTap: () => unawaited(context.push('${AppRoutes.network}/onus/${onu.id}')),
                          ),
                        );
                      },
                    ),
        ),
      ],
    );
  }

  Widget _buildPonsTab(OltOverviewData data) {
    final c = context.orbi;
    final sorted = List<OltPonSummary>.from(data.pons);
    sorted.sort((a, b) {
      if (_ponSort == 'rx') {
        return (a.lowestRxPowerDbm ?? 0).compareTo(b.lowestRxPowerDbm ?? 0);
      }
      if (_ponSort == 'temp') {
        return (b.temperatureC ?? -99).compareTo(a.temperatureC ?? -99);
      }
      return b.losCount.compareTo(a.losCount);
    });

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x3, AppSpace.x1),
          child: AppFilterChips<String>(
            selected: _ponSort,
            onSelected: (next) => setState(() => _ponSort = next),
            items: const <AppChipItem<String>>[
              AppChipItem<String>(value: 'los', label: 'Sort: LOS'),
              AppChipItem<String>(value: 'rx', label: 'Lowest Rx'),
              AppChipItem<String>(value: 'temp', label: 'Temp'),
            ],
          ),
        ),
        Divider(color: c.border, height: 1),
        Expanded(
          child: sorted.isEmpty
              ? const EmptyState(
                  icon: Icons.lan_outlined,
                  title: 'No PON ports discovered',
                  message: 'Poll this OLT to populate PON port telemetry.',
                )
              : ListView(
                  padding: const EdgeInsets.all(AppSpace.x4),
                  children: [
                    _MinimalSurface(
                      child: Column(
                        children: [
                          for (var i = 0; i < sorted.length; i++) ...[
                            if (i > 0) Divider(height: 1, indent: 16, endIndent: 16, color: c.border),
                            _PonDetailRow(
                              pon: sorted[i],
                              onTap: () => _jumpToPonOnus(sorted[i].id),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                ),
        ),
      ],
    );
  }

  Widget _buildOpticsTab(OltOverviewData data) {
    final c = context.orbi;
    final ranges = data.pons
        .map(
          (p) => PonOpticalRange(
            ponName: p.name,
            minRxDbm: p.lowestRxPowerDbm,
            avgRxDbm: p.avgRxPowerDbm,
            maxRxDbm: p.rxPowerDbm ?? p.avgRxPowerDbm,
            txDbm: p.txPowerDbm,
            onuCount: p.registeredOnus,
          ),
        )
        .toList();

    return ListView(
      padding: const EdgeInsets.all(AppSpace.x4),
      children: [
        StatusCard(
          padding: const EdgeInsets.all(AppSpace.x4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('PON Rx Range & SFP Tx', style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: AppSpace.x3),
              PonRangeLollipopChart(
                ports: ranges,
                onPortTap: (port) {
                  final match = data.pons.where((p) => p.name == port.ponName).firstOrNull;
                  if (match != null) _jumpToPonOnus(match.id);
                },
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpace.x3),
        for (final p in data.pons) ...[
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x3),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${p.name} SFP', style: Theme.of(context).textTheme.bodyLarge),
                const SizedBox(height: 2),
                Text(
                  [
                    if (p.sfpVendor.isNotEmpty) p.sfpVendor,
                    if (p.sfpPartNumber.isNotEmpty) p.sfpPartNumber,
                    if (p.wavelength.isNotEmpty) p.wavelength,
                  ].join(' - '),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                const SizedBox(height: AppSpace.x2),
                Text(
                  'Tx ${Formatters.dbm(p.txPowerDbm, decimals: 1)} | '
                  'Temp ${Formatters.temp(p.temperatureC)} | '
                  '${p.voltageV != null ? '${p.voltageV!.toStringAsFixed(2)}V' : Formatters.missing} | '
                  '${p.biasCurrentMa != null ? '${p.biasCurrentMa!.toStringAsFixed(1)}mA' : Formatters.missing}',
                  style: AppText.mono(context, size: 12, color: c.textSecondary),
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x2),
        ],
      ],
    );
  }

  Widget _buildAlarmsTab(OltOverviewData data) {
    if (data.alarms.isEmpty) {
      return const EmptyState(
        icon: Icons.verified_outlined,
        title: 'No active alarms',
        message: 'This OLT has zero unresolved alarms.',
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.all(AppSpace.x4),
      itemCount: data.alarms.length,
      separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
      itemBuilder: (context, idx) {
        final a = data.alarms[idx];
        final tone = StatusPill.toneFromStatus(a.severity);
        return StatusCard(
          tone: tone,
          padding: const EdgeInsets.all(AppSpace.x3),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(a.message, style: Theme.of(context).textTheme.bodyLarge),
                    Text(
                      '${a.source} - ${Formatters.relativeTime(a.createdAt)}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
              if (!a.isAcknowledged)
                TextButton(
                  onPressed: () async {
                    try {
                      await ref.read(oltRepositoryProvider).ackAlarm(a.id);
                      await _loadOverview();
                      if (context.mounted) AppSnack.showSuccess(context, 'Alarm acknowledged.');
                    } catch (_) {
                      if (context.mounted) AppSnack.showError(context, 'Ack failed.');
                    }
                  },
                  child: const Text('Ack'),
                ),
            ],
          ),
        );
      },
    );
  }
}

class _OltInlineStatus extends StatelessWidget {
  const _OltInlineStatus({required this.status});
  final String status;

  @override
  Widget build(BuildContext context) {
    final color = switch (status.toUpperCase()) {
      'ONLINE' || 'UP' => const Color(0xFF059669),
      'OFFLINE' || 'DOWN' => const Color(0xFFDC2626),
      'DEGRADED' || 'WARN' || 'WARNING' => const Color(0xFFD97706),
      _ => const Color(0xFF64748B),
    };
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 7,
          height: 7,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 4),
        Text(
          status.toUpperCase(),
          style: TextStyle(
            fontSize: 10.5,
            fontWeight: FontWeight.w800,
            letterSpacing: 0.4,
            color: color,
          ),
        ),
      ],
    );
  }
}

class _MinimalSurface extends StatelessWidget {
  const _MinimalSurface({required this.child, this.onTap});
  final Widget child;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final box = Container(
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: c.bgSurface,
        borderRadius: AppRadius.lgAll,
        border: Border.all(color: c.border),
      ),
      child: child,
    );
    if (onTap == null) return box;
    return Material(
      color: c.bgSurface,
      borderRadius: AppRadius.lgAll,
      child: InkWell(
        borderRadius: AppRadius.lgAll,
        onTap: onTap,
        child: Container(
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(
            borderRadius: AppRadius.lgAll,
            border: Border.all(color: c.border),
          ),
          child: child,
        ),
      ),
    );
  }
}

class _MinimalAlarmBanner extends StatelessWidget {
  const _MinimalAlarmBanner({required this.count, required this.onTap});
  final int count;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    const red = Color(0xFFDC2626);
    return Material(
      color: red.withValues(alpha: isDark ? 0.14 : 0.06),
      borderRadius: AppRadius.mdAll,
      child: InkWell(
        borderRadius: AppRadius.mdAll,
        onTap: onTap,
        child: Container(
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(
            borderRadius: AppRadius.mdAll,
            border: Border.all(color: red.withValues(alpha: 0.30)),
          ),
          child: IntrinsicHeight(
            child: Row(
              children: [
                Container(width: 3, color: red),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
                    child: Row(
                      children: [
                        const Icon(Icons.warning_amber_rounded, size: 17, color: red),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            '${Formatters.pluralize(count, 'active alarm')} on this OLT',
                            style: TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w600,
                              color: isDark ? const Color(0xFFFCA5A5) : const Color(0xFF991B1B),
                            ),
                          ),
                        ),
                        Icon(Icons.chevron_right_rounded, size: 18, color: c.textMuted),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _VitalCell extends StatelessWidget {
  const _VitalCell({
    required this.label,
    required this.value,
    required this.sublabel,
    required this.color,
  });

  final String label;
  final String value;
  final String sublabel;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            label,
            style: TextStyle(
              fontSize: 10.5,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.5,
              color: c.textMuted,
            ),
          ),
          const SizedBox(height: 5),
          Text(
            value,
            style: AppText.mono(
              context,
              size: 20,
              weight: FontWeight.w800,
              color: color,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            sublabel,
            style: TextStyle(
              fontSize: 11,
              color: c.textMuted,
            ),
          ),
        ],
      ),
    );
  }
}

class _OnuStatColumn extends StatelessWidget {
  const _OnuStatColumn({
    required this.dotColor,
    required this.label,
    required this.value,
    required this.valueColor,
  });

  final Color dotColor;
  final String label;
  final int value;
  final Color valueColor;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 7,
              height: 7,
              decoration: BoxDecoration(color: dotColor, shape: BoxShape.circle),
            ),
            const SizedBox(width: 5),
            Text(
              label,
              style: TextStyle(
                fontSize: 11.5,
                fontWeight: FontWeight.w600,
                color: c.textMuted,
              ),
            ),
          ],
        ),
        const SizedBox(height: 4),
        Text(
          '$value',
          style: AppText.mono(
            context,
            size: 19,
            weight: FontWeight.w800,
            color: valueColor,
          ),
        ),
      ],
    );
  }
}

class _InlineCardAction extends StatelessWidget {
  const _InlineCardAction({
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 10),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(icon, size: 16, color: c.accentText),
            const SizedBox(width: 6),
            Text(
              label,
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: c.textPrimary,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _OpticalCell extends StatelessWidget {
  const _OpticalCell({
    required this.label,
    required this.count,
    required this.total,
    required this.color,
  });

  final String label;
  final int count;
  final int total;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final pct = total > 0 ? (count / total * 100).round() : 0;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 7,
                height: 7,
                decoration: BoxDecoration(color: color, shape: BoxShape.circle),
              ),
              const SizedBox(width: 6),
              Text(
                label,
                style: TextStyle(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w600,
                  color: c.textMuted,
                ),
              ),
              const Spacer(),
              Text(
                '$pct%',
                style: AppText.mono(
                  context,
                  size: 11,
                  weight: FontWeight.w600,
                  color: c.textMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: 5),
          Text(
            '$count',
            style: AppText.mono(
              context,
              size: 18,
              weight: FontWeight.w800,
              color: count > 0 ? c.textPrimary : c.textMuted,
            ),
          ),
        ],
      ),
    );
  }
}

class _PonSummaryRow extends StatelessWidget {
  const _PonSummaryRow({required this.pon, required this.onTap});
  final OltPonSummary pon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final dotColor = pon.losCount > 0
        ? const Color(0xFFDC2626)
        : (pon.isUp ? const Color(0xFF059669) : const Color(0xFFD97706));
    final offline = (pon.registeredOnus - pon.onlineOnus).clamp(0, pon.registeredOnus);

    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        child: Row(
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(color: dotColor, shape: BoxShape.circle),
            ),
            const SizedBox(width: 11),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    pon.name,
                    style: AppText.mono(
                      context,
                      size: 13.5,
                      weight: FontWeight.w700,
                      color: c.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    [
                      if (pon.losCount > 0) '${pon.losCount} LOS'
                      else if (offline > 0) '$offline offline'
                      else 'All online',
                      if (pon.avgRxPowerDbm != null)
                        'Avg ${Formatters.dbm(pon.avgRxPowerDbm, decimals: 1)}',
                    ].join(' · '),
                    style: TextStyle(
                      fontSize: 11.5,
                      fontWeight: pon.losCount > 0 ? FontWeight.w600 : FontWeight.w400,
                      color: pon.losCount > 0 ? const Color(0xFFDC2626) : c.textMuted,
                    ),
                  ),
                ],
              ),
            ),
            Text(
              '${pon.onlineOnus}/${pon.registeredOnus}',
              style: AppText.mono(
                context,
                size: 13,
                weight: FontWeight.w700,
                color: c.textPrimary,
              ),
            ),
            const SizedBox(width: 6),
            Icon(Icons.chevron_right_rounded, size: 18, color: c.textMuted),
          ],
        ),
      ),
    );
  }
}

String _subtitleForOlt(OltProfile olt) {
  final site = _cleanText(olt.site);
  if (site.isEmpty) return olt.ipAddress;
  return '${olt.ipAddress} · $site';
}

String _cleanText(String raw) {
  final trimmed = raw.trim();
  if (trimmed.length <= 1) return '';
  final lower = trimmed.toLowerCase();
  if (lower == 'none' ||
      lower == 'null' ||
      lower == 'n/a' ||
      lower == 'na' ||
      lower == 'unknown' ||
      lower == 'undefined' ||
      lower == '--' ||
      lower == 'nil') {
    return '';
  }
  return trimmed;
}

Color _thresholdColor(
  BuildContext context,
  double? value, {
  required double warn,
  required double crit,
}) {
  final c = context.orbi;
  if (value == null) return c.textMuted;
  if (value >= crit) return const Color(0xFFDC2626);
  if (value >= warn) return const Color(0xFFD97706);
  return c.textPrimary;
}

class _PonDetailRow extends StatelessWidget {
  const _PonDetailRow({required this.pon, required this.onTap});
  final OltPonSummary pon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final dotColor = pon.losCount > 0
        ? const Color(0xFFDC2626)
        : (pon.isUp ? const Color(0xFF059669) : const Color(0xFFD97706));

    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
        child: Row(
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(color: dotColor, shape: BoxShape.circle),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    pon.name,
                    style: AppText.mono(
                      context,
                      size: 14,
                      weight: FontWeight.w700,
                      color: c.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${pon.onlineOnus}/${pon.registeredOnus} ONUs'
                    '${pon.losCount > 0 ? ' · ${pon.losCount} LOS' : ''}',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: pon.losCount > 0 ? FontWeight.w600 : FontWeight.w400,
                      color: pon.losCount > 0 ? const Color(0xFFDC2626) : c.textMuted,
                    ),
                  ),
                ],
              ),
            ),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(
                  Formatters.dbm(pon.avgRxPowerDbm, decimals: 1),
                  style: AppText.mono(
                    context,
                    size: 12.5,
                    weight: FontWeight.w700,
                    color: c.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  Formatters.temp(pon.temperatureC),
                  style: AppText.mono(context, size: 11.5, color: c.textMuted),
                ),
              ],
            ),
            const SizedBox(width: 6),
            Icon(Icons.chevron_right_rounded, size: 18, color: c.textMuted),
          ],
        ),
      ),
    );
  }
}

class _OnuRowCard extends StatelessWidget {
  const _OnuRowCard({required this.onu, required this.onTap});
  final OltOnuListItem onu;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final stripeColor = onu.isOnline
        ? ((onu.isOverload || onu.isLowRx) ? const Color(0xFFD97706) : const Color(0xFF059669))
        : const Color(0xFFDC2626);
    final rxColor = switch (onu.opticalZone) {
      OpticalZone.optimal => c.okText,
      OpticalZone.marginalLow || OpticalZone.marginalHigh => c.warnText,
      OpticalZone.criticalLow || OpticalZone.criticalHigh => c.errText,
      OpticalZone.noDdm => c.textMuted,
    };

    return Material(
      color: c.bgSurface,
      borderRadius: AppRadius.mdAll,
      child: InkWell(
        borderRadius: AppRadius.mdAll,
        onTap: onTap,
        child: Container(
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(
            borderRadius: AppRadius.mdAll,
            border: Border.all(
              color: !onu.isOnline ? const Color(0xFFDC2626).withValues(alpha: 0.35) : c.border,
            ),
          ),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 3, color: stripeColor),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
                    child: Row(
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              Text(
                                onu.name,
                                style: text.bodyLarge?.copyWith(
                                  fontWeight: FontWeight.w600,
                                  fontSize: 14,
                                ),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                              const SizedBox(height: 2),
                              Text(
                                [
                                  if (onu.serialNumber.isNotEmpty) onu.serialNumber,
                                  if (onu.vlanId != null) 'VLAN ${onu.vlanId}',
                                  if (!onu.isOnline && onu.offlineReason.isNotEmpty) onu.offlineReason,
                                ].join(' · '),
                                style: AppText.mono(context, size: 11, color: c.textMuted),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 10),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            Text(
                              Formatters.dbm(onu.rxPowerDbm),
                              style: AppText.mono(
                                context,
                                size: 13,
                                weight: FontWeight.w700,
                                color: rxColor,
                              ),
                            ),
                            if (onu.isOverload) ...[
                              const SizedBox(height: 2),
                              const Text(
                                'OVERLOAD',
                                style: TextStyle(
                                  fontSize: 9.5,
                                  fontWeight: FontWeight.w800,
                                  letterSpacing: 0.3,
                                  color: Color(0xFFDC2626),
                                ),
                              ),
                            ] else if (onu.isLowRx) ...[
                              const SizedBox(height: 2),
                              const Text(
                                'LOW RX',
                                style: TextStyle(
                                  fontSize: 9.5,
                                  fontWeight: FontWeight.w800,
                                  letterSpacing: 0.3,
                                  color: Color(0xFFDC2626),
                                ),
                              ),
                            ],
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _MacTableSheetBody extends ConsumerStatefulWidget {
  const _MacTableSheetBody({required this.oltId});
  final int oltId;

  @override
  ConsumerState<_MacTableSheetBody> createState() => _MacTableSheetBodyState();
}

class _MacTableSheetBodyState extends ConsumerState<_MacTableSheetBody> {
  final TextEditingController _ctrl = TextEditingController();
  List<OltMacEntry> _rows = const <OltMacEntry>[];
  bool _loading = true;
  bool _refreshing = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _load({bool refresh = false}) async {
    setState(() {
      if (refresh) {
        _refreshing = true;
      } else {
        _loading = true;
      }
      _error = null;
    });
    try {
      final list = await ref.read(oltRepositoryProvider).fetchMacTable(
            widget.oltId,
            refresh: refresh,
          );
      if (!mounted) return;
      setState(() {
        _rows = list;
        _loading = false;
        _refreshing = false;
      });
    } on AppFailure catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.message;
        _loading = false;
        _refreshing = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Unable to load MAC forwarding table.';
        _loading = false;
        _refreshing = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final filtered = _rows.where((e) => e.matchesNormalized(_ctrl.text)).toList();
    final visible = filtered.take(100).toList();

    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: AppSearchBar(
                controller: _ctrl,
                hintText: 'MAC, PON, VLAN, or customer...',
                onChanged: (_) => setState(() {}),
              ),
            ),
            const SizedBox(width: AppSpace.x2),
            IconButton.outlined(
              tooltip: 'Refresh MAC table from OLT',
              onPressed: (_loading || _refreshing) ? null : () => unawaited(_load(refresh: true)),
              icon: _refreshing
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.refresh_rounded, size: 19),
            ),
          ],
        ),
        const SizedBox(height: AppSpace.x2),
        if (!_loading && _error == null && _rows.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpace.x2, left: 2),
            child: Text(
              filtered.length > visible.length
                  ? 'Showing ${visible.length} of ${filtered.length} MAC entries (${_rows.length} loaded)'
                  : '${filtered.length} ${filtered.length == 1 ? 'MAC entry' : 'MAC entries'}',
              style: AppText.mono(context, size: 11, color: c.textMuted),
            ),
          ),
        if (_loading)
          const SkeletonCardList(count: 3)
        else if (_error != null)
          ErrorState(
            message: _error!,
            onRetry: () => unawaited(_load()),
          )
        else if (filtered.isEmpty)
          EmptyState(
            icon: Icons.lan_outlined,
            title: _rows.isEmpty ? 'No MAC entries learned yet' : 'No matching MAC entries',
            message: _rows.isEmpty
                ? 'Tap refresh to poll the OLT bridge table.'
                : 'Try searching a different MAC, PON, or VLAN.',
          )
        else
          _MinimalSurface(
            child: Column(
              children: [
                for (var i = 0; i < visible.length; i++) ...[
                  if (i > 0) Divider(height: 1, indent: 14, endIndent: 14, color: c.border),
                  _MacEntryRow(
                    entry: visible[i],
                    onCopy: () async {
                      await Clipboard.setData(ClipboardData(text: visible[i].macAddress));
                      if (context.mounted) {
                        AppSnack.showSuccess(context, 'Copied ${visible[i].macAddress}');
                      }
                    },
                    onOpenOnu: visible[i].onuId != null
                        ? () {
                            Navigator.of(context).pop();
                            unawaited(context.push('${AppRoutes.network}/onus/${visible[i].onuId}'));
                          }
                        : null,
                  ),
                ],
              ],
            ),
          ),
      ],
    );
  }
}

class _MacEntryRow extends StatelessWidget {
  const _MacEntryRow({
    required this.entry,
    required this.onCopy,
    this.onOpenOnu,
  });

  final OltMacEntry entry;
  final VoidCallback onCopy;
  final VoidCallback? onOpenOnu;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final meta = [
      if (entry.ponName.isNotEmpty) entry.ponName,
      if (entry.vlanId != null) 'VLAN ${entry.vlanId}',
      if (entry.serialNumber.isNotEmpty) entry.serialNumber,
    ].join(' · ');

    return InkWell(
      onTap: onOpenOnu ?? onCopy,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        child: Row(
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    entry.macAddress.toUpperCase(),
                    style: AppText.mono(
                      context,
                      size: 13,
                      weight: FontWeight.w700,
                      color: c.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    entry.displaySubscriber,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w500,
                      color: c.textSecondary,
                    ),
                  ),
                  if (meta.isNotEmpty) ...[
                    const SizedBox(height: 1),
                    Text(
                      meta,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: AppText.mono(context, size: 10.5, color: c.textMuted),
                    ),
                  ],
                ],
              ),
            ),
            IconButton(
              tooltip: 'Copy MAC',
              visualDensity: VisualDensity.compact,
              icon: Icon(Icons.copy_rounded, size: 16, color: c.textMuted),
              onPressed: onCopy,
            ),
            if (onOpenOnu != null)
              Icon(Icons.chevron_right_rounded, size: 18, color: c.textMuted),
          ],
        ),
      ),
    );
  }
}

class _AutofindSheetBody extends ConsumerStatefulWidget {
  const _AutofindSheetBody({required this.oltId});
  final int oltId;

  @override
  ConsumerState<_AutofindSheetBody> createState() => _AutofindSheetBodyState();
}

class _AutofindSheetBodyState extends ConsumerState<_AutofindSheetBody> {
  List<OltAutofindOnu> _rows = const <OltAutofindOnu>[];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final list = await ref.read(oltRepositoryProvider).fetchAutofind(widget.oltId);
      if (mounted) setState(() { _rows = list; _loading = false; });
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) return const SkeletonCardList(count: 3);
    if (_rows.isEmpty) {
      return const EmptyState(
        icon: Icons.search_off_rounded,
        title: 'No unregistered ONUs',
        message: 'All connected ONUs are already provisioned.',
      );
    }
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (final u in _rows)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpace.x2),
            child: StatusCard(
              padding: const EdgeInsets.all(AppSpace.x3),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(u.serialNumber, style: AppText.mono(context, size: 13, weight: FontWeight.w700)),
                        Text('${u.ponName} ${u.model}'.trim(), style: Theme.of(context).textTheme.bodySmall),
                      ],
                    ),
                  ),
                  Text(Formatters.dbm(u.rxPowerDbm), style: AppText.mono(context, size: 13)),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
