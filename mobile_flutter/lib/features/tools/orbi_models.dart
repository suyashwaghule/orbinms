/// Typed models for Orbi AI Assistant responses, cards, actions, and playbooks.
class OrbiMetricItem {
  const OrbiMetricItem({
    required this.label,
    required this.value,
    this.tone = 'neutral',
  });

  final String label;
  final String value;
  final String tone;

  Map<String, Object?> toJson() => <String, Object?>{
        'label': label,
        'value': value,
        'tone': tone,
      };

  static OrbiMetricItem fromJson(Map<String, Object?> m) => OrbiMetricItem(
        label: (m['label'] ?? '').toString(),
        value: (m['value'] ?? '').toString(),
        tone: (m['tone'] ?? 'neutral').toString(),
      );
}

class OrbiListItem {
  const OrbiListItem({required this.title, this.meta = ''});

  final String title;
  final String meta;

  Map<String, Object?> toJson() => <String, Object?>{
        'title': title,
        'meta': meta,
      };

  static OrbiListItem fromJson(Map<String, Object?> m) => OrbiListItem(
        title: (m['title'] ?? '').toString(),
        meta: (m['meta'] ?? '').toString(),
      );
}

class OrbiCard {
  const OrbiCard({
    required this.type,
    required this.title,
    this.items = const <OrbiMetricItem>[],
    this.listItems = const <OrbiListItem>[],
    this.steps = const <String>[],
    this.tips = const <String>[],
    this.code = '',
    this.columns = const <String>[],
    this.rows = const <List<String>>[],
  });

  /// One of: 'metrics', 'list', 'steps', 'cli', 'table', 'timeline'.
  final String type;
  final String title;
  final List<OrbiMetricItem> items;
  final List<OrbiListItem> listItems;
  final List<String> steps;
  final List<String> tips;
  final String code;
  final List<String> columns;
  final List<List<String>> rows;

  Map<String, Object?> toJson() => <String, Object?>{
        'type': type,
        'title': title,
        if (type == 'metrics')
          'items': items.map((e) => e.toJson()).toList()
        else if (type == 'list' || type == 'timeline')
          'items': listItems.map((e) => e.toJson()).toList(),
        if (steps.isNotEmpty) 'steps': steps,
        if (tips.isNotEmpty) 'tips': tips,
        if (code.isNotEmpty) 'code': code,
        if (columns.isNotEmpty) 'columns': columns,
        if (rows.isNotEmpty) 'rows': rows,
      };

  static OrbiCard fromJson(Map<String, Object?> m) {
    final type = (m['type'] ?? 'list').toString().toLowerCase();
    final rawItems = m['items'];
    final metricItems = <OrbiMetricItem>[];
    final listItems = <OrbiListItem>[];
    if (rawItems is List<Object?>) {
      for (final raw in rawItems) {
        if (raw is Map<Object?, Object?>) {
          final map = raw.map((k, v) => MapEntry(k.toString(), v));
          if (type == 'metrics') {
            metricItems.add(OrbiMetricItem.fromJson(map));
          } else {
            listItems.add(OrbiListItem.fromJson(map));
          }
        }
      }
    }
    final rawCols = m['columns'];
    final rawRows = m['rows'];
    final rows = <List<String>>[];
    if (rawRows is List<Object?>) {
      for (final r in rawRows) {
        if (r is List<Object?>) {
          rows.add(r.map((cell) => (cell ?? '').toString()).toList());
        }
      }
    }
    return OrbiCard(
      type: type,
      title: (m['title'] ?? '').toString(),
      items: metricItems,
      listItems: listItems,
      steps: _toStringList(m['steps']),
      tips: _toStringList(m['tips']),
      code: (m['code'] ?? '').toString(),
      columns: _toStringList(rawCols),
      rows: rows,
    );
  }
}

class OrbiAction {
  const OrbiAction({
    required this.label,
    this.type = '',
    this.actionId = '',
    this.href = '',
    this.confirmText = '',
    this.deviceId,
    this.onuId,
    this.category = '',
  });

  final String label;
  final String type;
  final String actionId;
  final String href;
  final String confirmText;
  final int? deviceId;
  final int? onuId;
  final String category;

  bool get isExecutable => type == 'orbi_action' && actionId.isNotEmpty && deviceId != null;

  bool get isSensitiveWrite =>
      actionId == 'onu_reboot' ||
      actionId == 'config_backup' ||
      actionId.contains('reboot') ||
      actionId.contains('write') ||
      actionId.contains('provision');

  Map<String, Object?> toJson() => <String, Object?>{
        'label': label,
        if (type.isNotEmpty) 'type': type,
        if (actionId.isNotEmpty) 'action_id': actionId,
        if (href.isNotEmpty) 'href': href,
        if (confirmText.isNotEmpty) 'confirm_text': confirmText,
        if (deviceId != null) 'device_id': deviceId,
        if (onuId != null) 'onu_id': onuId,
        if (category.isNotEmpty) 'category': category,
      };

  static OrbiAction fromJson(Map<String, Object?> m) => OrbiAction(
        label: (m['label'] ?? 'Action').toString(),
        type: (m['type'] ?? '').toString(),
        actionId: (m['action_id'] ?? m['action'] ?? '').toString(),
        href: (m['href'] ?? '').toString(),
        confirmText: (m['confirm_text'] ?? '').toString(),
        deviceId: _toNullInt(m['device_id']),
        onuId: _toNullInt(m['onu_id']),
        category: (m['category'] ?? '').toString(),
      );
}

class OrbiPlaybookState {
  const OrbiPlaybookState({
    required this.playbookId,
    required this.title,
    required this.step,
    this.stepNum = 1,
    this.totalSteps = 1,
  });

  final String playbookId;
  final String title;
  final String step;
  final int stepNum;
  final int totalSteps;

  Map<String, Object?> toJson() => <String, Object?>{
        'playbook_id': playbookId,
        'title': title,
        'step': step,
        'step_num': stepNum,
        'total_steps': totalSteps,
      };

  static OrbiPlaybookState? fromJson(Object? raw) {
    if (raw is! Map<Object?, Object?>) return null;
    final m = raw.map((k, v) => MapEntry(k.toString(), v));
    final pbId = (m['playbook_id'] ?? '').toString();
    final step = (m['step'] ?? '').toString();
    if (pbId.isEmpty || step.isEmpty) return null;
    return OrbiPlaybookState(
      playbookId: pbId,
      title: (m['title'] ?? pbId).toString(),
      step: step,
      stepNum: _toInt(m['step_num'], fallback: 1),
      totalSteps: _toInt(m['total_steps'], fallback: 1),
    );
  }
}

class OrbiResolvedDevice {
  const OrbiResolvedDevice({
    required this.id,
    required this.name,
    this.ipAddress = '',
  });

  final int id;
  final String name;
  final String ipAddress;

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'name': name,
        'ip_address': ipAddress,
      };

  static OrbiResolvedDevice? fromJson(Object? raw) {
    if (raw is! Map<Object?, Object?>) return null;
    final m = raw.map((k, v) => MapEntry(k.toString(), v));
    final id = _toNullInt(m['id']);
    if (id == null) return null;
    return OrbiResolvedDevice(
      id: id,
      name: (m['name'] ?? 'Device #$id').toString(),
      ipAddress: (m['ip_address'] ?? '').toString(),
    );
  }
}

class OrbiResolvedOnu {
  const OrbiResolvedOnu({
    required this.id,
    required this.serialNumber,
    this.status = '',
  });

  final int id;
  final String serialNumber;
  final String status;

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'serial_number': serialNumber,
        'status': status,
      };

  static OrbiResolvedOnu? fromJson(Object? raw) {
    if (raw is! Map<Object?, Object?>) return null;
    final m = raw.map((k, v) => MapEntry(k.toString(), v));
    final id = _toNullInt(m['id']);
    if (id == null) return null;
    return OrbiResolvedOnu(
      id: id,
      serialNumber: (m['serial_number'] ?? 'ONU #$id').toString(),
      status: (m['status'] ?? '').toString(),
    );
  }
}

class OrbiPagination {
  const OrbiPagination({
    required this.offset,
    required this.limit,
    required this.total,
    required this.hasMore,
    this.nextToken,
  });

  final int offset;
  final int limit;
  final int total;
  final bool hasMore;
  final String? nextToken;

  Map<String, Object?> toJson() => <String, Object?>{
        'offset': offset,
        'limit': limit,
        'total': total,
        'has_more': hasMore,
        if (nextToken != null) 'next_token': nextToken,
      };

  static OrbiPagination? fromJson(Object? raw) {
    if (raw is! Map<Object?, Object?>) return null;
    final m = raw.map((k, v) => MapEntry(k.toString(), v));
    final total = _toInt(m['total']);
    final hasMore = m['has_more'] == true;
    return OrbiPagination(
      offset: _toInt(m['offset']),
      limit: _toInt(m['limit'], fallback: 20),
      total: total,
      hasMore: hasMore,
      nextToken: m['next_token']?.toString(),
    );
  }
}

class OrbiResponse {
  const OrbiResponse({
    required this.answer,
    this.interactionId,
    this.state = 'idle',
    this.intent = '',
    this.cards = const <OrbiCard>[],
    this.actions = const <OrbiAction>[],
    this.suggestions = const <String>[],
    this.playbookState,
    this.resolvedDevice,
    this.resolvedOnu,
    this.pagination,
    this.sessionState = const <String, Object?>{},
    this.freshnessLabel = '',
    this.dataScope = 'summary',
  });

  final String answer;
  final String? interactionId;
  final String state;
  final String intent;
  final List<OrbiCard> cards;
  final List<OrbiAction> actions;
  final List<String> suggestions;
  final OrbiPlaybookState? playbookState;
  final OrbiResolvedDevice? resolvedDevice;
  final OrbiResolvedOnu? resolvedOnu;
  final OrbiPagination? pagination;
  final Map<String, Object?> sessionState;
  final String freshnessLabel;
  final String dataScope;

  static OrbiResponse fromJson(Map<String, Object?> data) {
    final answer = (data['reply'] ?? data['answer'] ?? data['message'] ?? '').toString();
    final cards = <OrbiCard>[];
    final rawCards = data['cards'];
    if (rawCards is List<Object?>) {
      for (final raw in rawCards) {
        if (raw is Map<Object?, Object?>) {
          cards.add(OrbiCard.fromJson(raw.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    final actions = <OrbiAction>[];
    final rawActions = data['actions'];
    if (rawActions is List<Object?>) {
      for (final raw in rawActions) {
        if (raw is Map<Object?, Object?>) {
          actions.add(OrbiAction.fromJson(raw.map((k, v) => MapEntry(k.toString(), v))));
        }
      }
    }
    final rawSess = data['session_state'];
    final sessionState = rawSess is Map<Object?, Object?>
        ? rawSess.map((k, v) => MapEntry(k.toString(), v))
        : const <String, Object?>{};
    final rawFresh = data['freshness'];
    final freshnessLabel = rawFresh is Map<Object?, Object?>
        ? (rawFresh['label'] ?? '').toString()
        : '';
    return OrbiResponse(
      answer: answer,
      interactionId: data['interaction_id']?.toString(),
      state: (data['state'] ?? 'idle').toString().toLowerCase(),
      intent: (data['intent'] ?? '').toString(),
      cards: cards,
      actions: actions,
      suggestions: _toStringList(data['suggestions']),
      playbookState: OrbiPlaybookState.fromJson(data['playbook_state']),
      resolvedDevice: OrbiResolvedDevice.fromJson(data['resolved_device']),
      resolvedOnu: OrbiResolvedOnu.fromJson(data['resolved_onu']),
      pagination: OrbiPagination.fromJson(data['pagination']),
      sessionState: sessionState,
      freshnessLabel: freshnessLabel,
      dataScope: (data['data_scope'] ?? 'summary').toString(),
    );
  }
}

class OrbiLaunchArgs {
  const OrbiLaunchArgs({
    this.initialContext = const <String, Object?>{},
    this.initialPrompt,
  });

  final Map<String, Object?> initialContext;
  final String? initialPrompt;
}

List<String> _toStringList(Object? raw) {
  if (raw is! List<Object?>) return const <String>[];
  return raw.map((e) => e.toString()).toList();
}

int _toInt(Object? v, {int fallback = 0}) {
  if (v is int) return v;
  if (v is num) return v.toInt();
  return int.tryParse(v?.toString() ?? '') ?? fallback;
}

int? _toNullInt(Object? v) {
  if (v == null) return null;
  if (v is int) return v;
  if (v is num) return v.toInt();
  return int.tryParse(v.toString());
}
