import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/errors/app_failure.dart';
import '../../core/native/haptics.dart';
import '../../core/native/qr_payload_parser.dart';
import '../../core/native/qr_scanner_sheet.dart';
import '../../core/network/connectivity_state.dart';
import '../../core/router/app_router.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/utils/formatters.dart';
import '../../core/widgets/widgets.dart';
import 'recent_entities_store.dart';
import 'search_models.dart';
import 'search_repository.dart';

class UniversalSearchPage extends ConsumerStatefulWidget {
  const UniversalSearchPage({super.key, this.initialQuery});

  final String? initialQuery;

  @override
  ConsumerState<UniversalSearchPage> createState() => _UniversalSearchPageState();
}

class _UniversalSearchPageState extends ConsumerState<UniversalSearchPage> {
  final TextEditingController _queryCtrl = TextEditingController();
  Timer? _debounce;
  CancelToken? _cancelToken;

  SearchScope _scope = SearchScope.all;
  SearchResults _results = const SearchResults();
  List<RecentEntity> _recent = const <RecentEntity>[];
  bool _loading = false;
  AppFailure? _failure;

  @override
  void initState() {
    super.initState();
    unawaited(_loadRecent());
    final initQ = widget.initialQuery?.trim() ?? '';
    if (initQ.isNotEmpty) {
      _queryCtrl.text = initQ;
      unawaited(_runSearch(initQ));
    }
  }

  Future<void> _loadRecent() async {
    final items = await ref.read(recentEntitiesStoreProvider).load();
    if (mounted) setState(() => _recent = items);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _cancelToken?.cancel('Search screen closed');
    _queryCtrl.dispose();
    super.dispose();
  }

  void _onQueryChanged(String value) {
    _debounce?.cancel();
    _cancelToken?.cancel('Query updated');

    final trimmed = value.trim();
    if (trimmed.isEmpty) {
      setState(() {
        _results = const SearchResults();
        _loading = false;
        _failure = null;
      });
      return;
    }

    if (trimmed.length < 2) {
      setState(() {
        _results = const SearchResults();
        _loading = false;
        _failure = null;
      });
      return;
    }

    setState(() {
      _loading = true;
      _failure = null;
    });

    _debounce = Timer(const Duration(milliseconds: 280), () {
      unawaited(_runSearch(trimmed));
    });
  }

  Future<void> _runSearch(String query) async {
    _cancelToken?.cancel('Superseded search');
    final token = CancelToken();
    _cancelToken = token;

    setState(() {
      _loading = true;
      _failure = null;
    });

    try {
      final res = await ref.read(searchRepositoryProvider).search(
            query,
            cancelToken: token,
          );
      if (!mounted || token.isCancelled) return;
      setState(() {
        _results = res;
        _loading = false;
      });
    } on CancelledFailure {
      // Ignored cleanly when user keeps typing or clears input.
    } on AppFailure catch (e) {
      if (!mounted || token.isCancelled) return;
      setState(() {
        _loading = false;
        _failure = e;
      });
    } catch (_) {
      if (!mounted || token.isCancelled) return;
      setState(() {
        _loading = false;
        _failure = const UnknownFailure();
      });
    }
  }

  Future<void> _scanQr() async {
    final payload = await showQrScannerSheet(
      context,
      title: 'Scan Asset or ONU QR',
      hint: 'Scan an ONU serial, MAC barcode, or OrbiNMS entity QR.',
    );
    if (!mounted || payload == null) return;

    if (payload is QrEntityLinkPayload) {
      final target = switch (payload.entityType) {
        'alert' => '${AppRoutes.alerts}?highlight=${payload.entityId}',
        'onu' => '${AppRoutes.network}?entity=onu&id=${payload.entityId}',
        'olt' => '${AppRoutes.network}?entity=olt&id=${payload.entityId}',
        'device' => '${AppRoutes.network}?entity=device&id=${payload.entityId}',
        _ => AppRoutes.network,
      };
      context.go(target);
      return;
    }

    if (payload is QrPairingPayload) {
      AppSnack.showInfo(context, 'This device is already paired.');
      return;
    }

    if (payload is QrAssetTagPayload && payload.identifier.isNotEmpty) {
      _queryCtrl.text = payload.identifier;
      _queryCtrl.selection = TextSelection.collapsed(offset: payload.identifier.length);
      unawaited(_runSearch(payload.identifier));
    }
  }

  Future<void> _openHit(SearchHit hit) async {
    unawaited(ref.read(appHapticsProvider).selection());
    final updated = await ref.read(recentEntitiesStoreProvider).recordHit(hit);
    if (!mounted) return;
    setState(() => _recent = updated);
    context.go(hit.resolveRoute());
  }

  Future<void> _clearRecent() async {
    await ref.read(recentEntitiesStoreProvider).clear();
    if (mounted) setState(() => _recent = const <RecentEntity>[]);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    final net = ref.watch(connectivityProvider);
    final query = _queryCtrl.text.trim();
    final quickMatches = QuickNavAction.match(query);
    final scopedHits = _results.forScope(_scope);

    return Scaffold(
      backgroundColor: c.bgCanvas,
      appBar: AppBar(
        leading: IconButton(
          tooltip: 'Back',
          constraints: const BoxConstraints(
            minWidth: AppSpace.tapMin,
            minHeight: AppSpace.tapMin,
          ),
          icon: const Icon(Icons.arrow_back_rounded),
          onPressed: () {
            if (context.canPop()) {
              context.pop();
            } else {
              context.go(AppRoutes.pulse);
            }
          },
        ),
        titleSpacing: 0,
        title: Padding(
          padding: const EdgeInsets.only(right: AppSpace.x3),
          child: AppSearchBar(
            controller: _queryCtrl,
            hintText: 'Search devices, ONUs, MAC, alerts...',
            autofocus: true,
            onChanged: _onQueryChanged,
            onSubmitted: (v) {
              final clean = v.trim();
              if (clean.length >= 2) {
                unawaited(_runSearch(clean));
              }
            },
            onQrTap: _scanQr,
          ),
        ),
      ),
      body: Column(
        children: [
          if (net.isOffline)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpace.x4,
                vertical: AppSpace.x2,
              ),
              color: c.warnSoft,
              child: Row(
                children: [
                  Icon(Icons.cloud_off_rounded, size: 16, color: c.warnText),
                  const SizedBox(width: AppSpace.x2),
                  Expanded(
                    child: Text(
                      'Offline - showing recent items and quick navigation only.',
                      style: text.bodySmall?.copyWith(color: c.warnText),
                    ),
                  ),
                ],
              ),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(AppSpace.x3, AppSpace.x2, AppSpace.x3, AppSpace.x1),
            child: AppFilterChips<SearchScope>(
              selected: _scope,
              onSelected: (next) => setState(() => _scope = next),
              items: SearchScope.values
                  .map(
                    (s) => AppChipItem<SearchScope>(
                      value: s,
                      label: s.label,
                      count: query.length >= 2 ? _results.countForScope(s) : null,
                    ),
                  )
                  .toList(),
            ),
          ),
          Divider(color: c.border, height: 1),
          Expanded(
            child: _buildBody(context, query, scopedHits, quickMatches),
          ),
        ],
      ),
    );
  }

  Widget _buildBody(
    BuildContext context,
    String query,
    List<SearchHit> scopedHits,
    List<QuickNavAction> quickMatches,
  ) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;

    // Empty query: Quick actions + real recently viewed entities
    if (query.isEmpty) {
      return ListView(
        padding: const EdgeInsets.all(AppSpace.x4),
        children: [
          Text('Quick Navigation', style: text.labelMedium),
          const SizedBox(height: AppSpace.x2),
          for (final action in quickMatches) ...[
            _QuickActionTile(
              action: action,
              onTap: () => context.go(action.route),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
          if (_recent.isNotEmpty) ...[
            const SizedBox(height: AppSpace.x4),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text('Recently Viewed', style: text.labelMedium),
                TextButton(
                  onPressed: _clearRecent,
                  child: Text('Clear', style: text.labelMedium?.copyWith(color: c.accentText)),
                ),
              ],
            ),
            const SizedBox(height: AppSpace.x1),
            for (final item in _recent) ...[
              StatusCard(
                onTap: () => context.go(item.route),
                padding: const EdgeInsets.symmetric(
                  horizontal: AppSpace.x3,
                  vertical: AppSpace.x3,
                ),
                child: Row(
                  children: [
                    CategoryIconTile(icon: _iconForEntity(item.entityType)),
                    const SizedBox(width: AppSpace.x3),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            item.title,
                            style: text.bodyLarge,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          if (item.subtitle.isNotEmpty)
                            Text(
                              item.subtitle,
                              style: text.bodySmall,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                        ],
                      ),
                    ),
                    Icon(Icons.history_rounded, size: 18, color: c.textMuted),
                  ],
                ),
              ),
              const SizedBox(height: AppSpace.x2),
            ],
          ],
        ],
      );
    }

    // 1-char guard
    if (query.length < 2) {
      return const EmptyState(
        icon: Icons.search_rounded,
        title: 'Type at least 2 characters',
        message: 'Search by hostname, IP, ONU serial, MAC address, or alert message.',
      );
    }

    // Dedicated loading skeletons
    if (_loading) {
      return const Padding(
        padding: EdgeInsets.all(AppSpace.x4),
        child: SkeletonCardList(count: 5),
      );
    }

    // Error with Retry
    if (_failure != null) {
      return ErrorState(
        message: _failure!.message,
        technicalDetail: _failure!.technicalDetail,
        onRetry: () => unawaited(_runSearch(query)),
      );
    }

    // Scopes pending Phase 14 backend endpoints (honest, zero fake results)
    if ((_scope == SearchScope.ipam ||
            _scope == SearchScope.circuits ||
            _scope == SearchScope.services) &&
        scopedHits.isEmpty) {
      return EmptyState(
        icon: Icons.layers_outlined,
        title: '${_scope.label} search arrives in Phase 14',
        message: 'Live search currently covers Devices, OLTs, ONUs, and active Alerts.',
        actionLabel: 'Browse ${_scope.label}',
        onAction: () => context.go(
          _scope == SearchScope.circuits ? AppRoutes.network : AppRoutes.tools,
        ),
      );
    }

    // Zero matches (still offer quick nav matches if any)
    if (scopedHits.isEmpty && quickMatches.isEmpty) {
      return EmptyState(
        icon: Icons.search_off_rounded,
        title: 'No matches for "$query"',
        message: 'Try a shorter keyword, normalized MAC, or switch the scope filter.',
        actionLabel: 'Clear Search',
        onAction: () {
          _queryCtrl.clear();
          _onQueryChanged('');
        },
      );
    }

    return ListView(
      padding: const EdgeInsets.all(AppSpace.x4),
      children: [
        if (quickMatches.isNotEmpty) ...[
          Text('Jump To', style: text.labelMedium),
          const SizedBox(height: AppSpace.x2),
          for (final action in quickMatches) ...[
            _QuickActionTile(
              action: action,
              onTap: () => context.go(action.route),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
          const SizedBox(height: AppSpace.x2),
        ],
        if (scopedHits.isNotEmpty) ...[
          Text(
            '${Formatters.pluralize(scopedHits.length, 'result')} in ${_scope.label}',
            style: text.labelMedium,
          ),
          const SizedBox(height: AppSpace.x2),
          for (final hit in scopedHits) ...[
            _SearchHitCard(
              hit: hit,
              query: query,
              onTap: () => unawaited(_openHit(hit)),
            ),
            const SizedBox(height: AppSpace.x2),
          ],
        ],
      ],
    );
  }

  static IconData _iconForEntity(String entityType) {
    return switch (entityType) {
      'olt' => Icons.router_rounded,
      'onu' => Icons.settings_input_hdmi_outlined,
      'alert' => Icons.notifications_active_outlined,
      'ipam' => Icons.lan_outlined,
      'circuit' => Icons.cable_rounded,
      'service' => Icons.http_rounded,
      _ => Icons.dns_outlined,
    };
  }
}

class _QuickActionTile extends StatelessWidget {
  const _QuickActionTile({required this.action, required this.onTap});

  final QuickNavAction action;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final text = Theme.of(context).textTheme;
    return StatusCard(
      onTap: onTap,
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpace.x3,
        vertical: AppSpace.x3,
      ),
      child: Row(
        children: [
          Container(
            width: 36,
            height: 36,
            decoration: BoxDecoration(
              color: c.accentSoft,
              borderRadius: AppRadius.smAll,
            ),
            child: Icon(Icons.arrow_forward_rounded, size: 18, color: c.accentText),
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(action.label, style: text.bodyLarge),
                Text(action.subtitle, style: text.bodySmall),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _SearchHitCard extends StatelessWidget {
  const _SearchHitCard({
    required this.hit,
    required this.query,
    required this.onTap,
  });

  final SearchHit hit;
  final String query;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final statusLabel = hit.severity ?? hit.status;
    final tone = StatusPill.toneFromStatus(statusLabel);

    return StatusCard(
      tone: hit.entityType == 'alert' ? tone : OrbiTone.neutral,
      onTap: onTap,
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpace.x3,
        vertical: AppSpace.x3,
      ),
      child: Row(
        children: [
          CategoryIconTile(
            icon: _UniversalSearchPageState._iconForEntity(hit.entityType),
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _HighlightedText(
                  text: hit.title,
                  query: query,
                  baseStyle: text.bodyLarge ?? const TextStyle(fontSize: 15),
                ),
                const SizedBox(height: 2),
                _HighlightedText(
                  text: hit.subtitle,
                  query: query,
                  baseStyle: text.bodySmall ?? const TextStyle(fontSize: 12),
                ),
              ],
            ),
          ),
          if (statusLabel != null && statusLabel.isNotEmpty) ...[
            const SizedBox(width: AppSpace.x2),
            StatusPill(label: statusLabel, tone: tone),
          ],
        ],
      ),
    );
  }
}

class _HighlightedText extends StatelessWidget {
  const _HighlightedText({
    required this.text,
    required this.query,
    required this.baseStyle,
  });

  final String text;
  final String query;
  final TextStyle baseStyle;

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final lowerText = text.toLowerCase();
    final lowerQ = query.trim().toLowerCase();
    final idx = lowerQ.isEmpty ? -1 : lowerText.indexOf(lowerQ);

    if (idx < 0) {
      return Text(
        text,
        style: baseStyle,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
      );
    }

    return Text.rich(
      TextSpan(
        style: baseStyle,
        children: [
          TextSpan(text: text.substring(0, idx)),
          TextSpan(
            text: text.substring(idx, idx + lowerQ.length),
            style: baseStyle.copyWith(
              color: c.accentText,
              backgroundColor: c.accentSoft,
              fontWeight: FontWeight.w700,
            ),
          ),
          TextSpan(text: text.substring(idx + lowerQ.length)),
        ],
      ),
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
    );
  }
}
