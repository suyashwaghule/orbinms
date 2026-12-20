import 'dart:async';

import 'package:dio/dio.dart';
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
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              olt?.name ?? 'OLT #${widget.oltId}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            if (olt != null)
              Text(
                '${olt.ipAddress}${olt.site.isNotEmpty ? ' - ${olt.site}' : ''}',
                style: AppText.mono(context, size: 12, color: c.textMuted),
              ),
          ],
        ),
        actions: [
          if (olt != null)
            Padding(
              padding: const EdgeInsets.only(right: AppSpace.x1),
              child: Center(
                child: StatusPill(
                  label: olt.status,
                  tone: StatusPill.toneFromStatus(olt.status),
                  compact: true,
                ),
              ),
            ),
          IconButton(
            tooltip: 'Poll OLT now',
            constraints: const BoxConstraints(minWidth: AppSpace.tapMin, minHeight: AppSpace.tapMin),
            onPressed: _polling ? null : () => unawaited(_triggerPoll()),
            icon: _polling
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.refresh_rounded),
          ),
        ],
        bottom: TabBar(
          controller: _tabCtrl,
          isScrollable: false,
          labelStyle: Theme.of(context).textTheme.labelMedium?.copyWith(fontWeight: FontWeight.w700),
          tabs: [
            const Tab(text: 'Summary'),
            const Tab(text: 'ONUs'),
            const Tab(text: 'PONs'),
            const Tab(text: 'Optics'),
            Tab(text: alarmCount > 0 ? 'Alarms ($alarmCount)' : 'Alarms'),
          ],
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

    return RefreshIndicator(
      color: c.accentFill,
      onRefresh: _loadOverview,
      child: ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          if (data.alarms.isNotEmpty) ...[
            StatusCard(
              tone: OrbiTone.err,
              onTap: () => _tabCtrl.animateTo(4),
              padding: const EdgeInsets.all(AppSpace.x3),
              child: Row(
                children: [
                  Icon(Icons.warning_rounded, size: 18, color: c.errText),
                  const SizedBox(width: AppSpace.x2),
                  Expanded(
                    child: Text(
                      '${Formatters.pluralize(data.alarms.length, 'active alarm')} on this OLT',
                      style: text.bodyMedium?.copyWith(color: c.errText, fontWeight: FontWeight.w600),
                    ),
                  ),
                  Icon(Icons.chevron_right_rounded, color: c.errText),
                ],
              ),
            ),
            const SizedBox(height: AppSpace.x3),
          ],

          // Linear threshold bars — ZERO bogus circular gauges!
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              children: [
                MetricLinearBar(
                  label: 'CPU',
                  value: olt.cpuUsage,
                  max: 100,
                  unit: '%',
                  warnThreshold: 75,
                  critThreshold: 90,
                ),
                const SizedBox(height: AppSpace.x3),
                MetricLinearBar(
                  label: 'Memory',
                  value: olt.memoryUsage,
                  max: 100,
                  unit: '%',
                  warnThreshold: 80,
                  critThreshold: 92,
                ),
                const SizedBox(height: AppSpace.x3),
                MetricLinearBar(
                  label: 'Chassis Temp',
                  value: olt.temperature,
                  max: 75,
                  unit: 'C',
                  warnThreshold: 55,
                  critThreshold: 65,
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),

          // Single segmented ONU state bar
          StatusCard(
            padding: const EdgeInsets.all(AppSpace.x4),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(child: Text('ONU State', style: text.titleMedium)),
                    Text('${olt.onlineOnus}/${olt.totalOnus}', style: AppText.mono(context, size: 13, weight: FontWeight.w700)),
                  ],
                ),
                const SizedBox(height: AppSpace.x3),
                ProportionalBar(
                  height: 10,
                  segments: [
                    ProportionalSegment(count: olt.onlineOnus, color: c.ok, label: 'Online'),
                    ProportionalSegment(count: olt.losOnus, color: c.err, label: 'LOS'),
                    ProportionalSegment(
                      count: (olt.offlineOnus - olt.losOnus).clamp(0, olt.totalOnus),
                      color: c.warn,
                      label: 'Offline',
                    ),
                  ],
                ),
                const SizedBox(height: AppSpace.x3),
                Wrap(
                  spacing: AppSpace.x2,
                  runSpacing: AppSpace.x2,
                  children: [
                    AppButton(
                      label: 'MAC Table',
                      icon: Icons.lan_outlined,
                      variant: AppButtonVariant.secondary,
                      onPressed: _openMacsSheet,
                    ),
                    AppButton(
                      label: 'Auto-Find',
                      icon: Icons.search_rounded,
                      variant: AppButtonVariant.secondary,
                      onPressed: _openAutofindSheet,
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x3),

          // Server-counted Optical Health distribution
          if (opt.total > 0) ...[
            StatusCard(
              onTap: () => _tabCtrl.animateTo(1),
              padding: const EdgeInsets.all(AppSpace.x4),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(child: Text('Optical Health', style: text.titleMedium)),
                      Text('${opt.total} ONUs', style: AppText.mono(context, size: 12, color: c.textMuted)),
                    ],
                  ),
                  const SizedBox(height: AppSpace.x3),
                  ProportionalBar(
                    height: 10,
                    segments: [
                      ProportionalSegment(count: opt.optimal, color: c.ok, label: 'Optimal'),
                      ProportionalSegment(count: opt.marginal, color: c.warn, label: 'Marginal'),
                      ProportionalSegment(count: opt.critical, color: c.err, label: 'Critical'),
                      ProportionalSegment(count: opt.noddm, color: c.borderStrong, label: 'No DDM'),
                    ],
                  ),
                  const SizedBox(height: AppSpace.x2),
                  Text(
                    'Optimal ${opt.optimal} | Marginal ${opt.marginal} | Critical ${opt.critical} | No DDM ${opt.noddm}',
                    style: text.bodySmall,
                  ),
                ],
              ),
            ),
            const SizedBox(height: AppSpace.x3),
          ],

          // PON Health compact heat-grid
          if (data.pons.isNotEmpty) ...[
            Text('PON Ports', style: text.titleMedium),
            const SizedBox(height: AppSpace.x2),
            Wrap(
              spacing: AppSpace.x2,
              runSpacing: AppSpace.x2,
              children: [
                for (final pon in data.pons)
                  ActionChip(
                    avatar: StatusDot(
                      tone: pon.losCount > 0 ? OrbiTone.err : (pon.isUp ? OrbiTone.ok : OrbiTone.warn),
                      semanticLabel: pon.operStatus,
                    ),
                    label: Text('${pon.name} (${pon.onlineOnus}/${pon.registeredOnus})'),
                    onPressed: () => _jumpToPonOnus(pon.id),
                  ),
              ],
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
              : ListView.separated(
                  padding: const EdgeInsets.all(AppSpace.x4),
                  itemCount: sorted.length,
                  separatorBuilder: (_, _) => const SizedBox(height: AppSpace.x2),
                  itemBuilder: (context, idx) {
                    final pon = sorted[idx];
                    return StatusCard(
                      tone: pon.losCount > 0 ? OrbiTone.err : OrbiTone.neutral,
                      onTap: () => _jumpToPonOnus(pon.id),
                      padding: const EdgeInsets.all(AppSpace.x3),
                      child: Row(
                        children: [
                          StatusDot(
                            tone: pon.losCount > 0 ? OrbiTone.err : (pon.isUp ? OrbiTone.ok : OrbiTone.warn),
                            semanticLabel: pon.operStatus,
                          ),
                          const SizedBox(width: AppSpace.x3),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(pon.name, style: Theme.of(context).textTheme.bodyLarge),
                                Text(
                                  '${pon.onlineOnus}/${pon.registeredOnus} ONUs'
                                  '${pon.losCount > 0 ? ' - ${pon.losCount} LOS' : ''}',
                                  style: Theme.of(context).textTheme.bodySmall,
                                ),
                              ],
                            ),
                          ),
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.end,
                            children: [
                              Text(
                                'Avg ${Formatters.dbm(pon.avgRxPowerDbm, decimals: 1)}',
                                style: AppText.mono(context, size: 12, color: c.textPrimary),
                              ),
                              Text(
                                'Temp ${Formatters.temp(pon.temperatureC)}',
                                style: AppText.mono(context, size: 12, color: c.textMuted),
                              ),
                            ],
                          ),
                        ],
                      ),
                    );
                  },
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

class _OnuRowCard extends StatelessWidget {
  const _OnuRowCard({required this.onu, required this.onTap});
  final OltOnuListItem onu;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final rxColor = switch (onu.opticalZone) {
      OpticalZone.optimal => c.okText,
      OpticalZone.marginalLow || OpticalZone.marginalHigh => c.warnText,
      OpticalZone.criticalLow || OpticalZone.criticalHigh => c.errText,
      OpticalZone.noDdm => c.textMuted,
    };

    return StatusCard(
      tone: onu.isOnline
          ? (onu.isOverload || onu.isLowRx ? OrbiTone.warn : OrbiTone.neutral)
          : OrbiTone.err,
      onTap: onTap,
      padding: const EdgeInsets.all(AppSpace.x3),
      child: Row(
        children: [
          StatusDot(tone: onu.isOnline ? OrbiTone.ok : OrbiTone.err, semanticLabel: onu.status),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(onu.name, style: text.bodyLarge, maxLines: 1, overflow: TextOverflow.ellipsis),
                Text(
                  [
                    if (onu.serialNumber.isNotEmpty) onu.serialNumber,
                    if (onu.vlanId != null) 'VLAN ${onu.vlanId}',
                    if (!onu.isOnline && onu.offlineReason.isNotEmpty) onu.offlineReason,
                  ].join(' - '),
                  style: text.bodySmall,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ],
            ),
          ),
          const SizedBox(width: AppSpace.x2),
          Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text(
                Formatters.dbm(onu.rxPowerDbm),
                style: AppText.mono(context, size: 13, weight: FontWeight.w700, color: rxColor),
              ),
              if (onu.isOverload)
                const StatusPill(label: 'OVERLOAD', tone: OrbiTone.err, compact: true)
              else if (onu.isLowRx)
                const StatusPill(label: 'LOW RX', tone: OrbiTone.err, compact: true),
            ],
          ),
        ],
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

  Future<void> _load() async {
    try {
      final list = await ref.read(oltRepositoryProvider).fetchMacTable(widget.oltId);
      if (mounted) setState(() { _rows = list; _loading = false; });
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final filtered = _rows.where((e) => e.matchesNormalized(_ctrl.text)).toList();
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        AppSearchBar(
          controller: _ctrl,
          hintText: 'MAC (accepts : - . or plain hex)...',
          onChanged: (_) => setState(() {}),
        ),
        const SizedBox(height: AppSpace.x3),
        if (_loading)
          const SkeletonCardList(count: 3)
        else if (filtered.isEmpty)
          const EmptyState(icon: Icons.lan_outlined, title: 'No MAC entries', message: 'Try another search.')
        else
          for (final entry in filtered.take(40))
            CopyableValue(
              label: '${entry.ponName} ${entry.vlanId != null ? 'V${entry.vlanId}' : ''}'.trim(),
              value: entry.macAddress,
            ),
      ],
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
