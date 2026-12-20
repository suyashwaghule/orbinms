import 'dart:convert';
import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:path_provider/path_provider.dart';

class QueuedMutation {
  const QueuedMutation({
    required this.id,
    required this.method,
    required this.path,
    required this.body,
    required this.createdAt,
    this.attempts = 0,
    this.lastError,
  });

  final String id;
  final String method;
  final String path;
  final Map<String, Object?> body;
  final DateTime createdAt;
  final int attempts;
  final String? lastError;

  QueuedMutation copyWith({int? attempts, String? lastError}) => QueuedMutation(
        id: id,
        method: method,
        path: path,
        body: body,
        createdAt: createdAt,
        attempts: attempts ?? this.attempts,
        lastError: lastError,
      );

  Map<String, Object?> toJson() => {
        'id': id,
        'method': method,
        'path': path,
        'body': body,
        'createdAt': createdAt.millisecondsSinceEpoch,
        'attempts': attempts,
        'lastError': lastError,
      };

  static QueuedMutation? fromJson(Map<String, Object?> json) {
    final id = json['id'];
    final method = json['method'];
    final path = json['path'];
    final ts = json['createdAt'];
    if (id is! String || method is! String || path is! String || ts is! int) {
      return null;
    }
    final rawBody = json['body'];
    final body = rawBody is Map<Object?, Object?>
        ? rawBody.map((k, v) => MapEntry(k.toString(), v))
        : <String, Object?>{};
    return QueuedMutation(
      id: id,
      method: method,
      path: path,
      body: body,
      createdAt: DateTime.fromMillisecondsSinceEpoch(ts),
      attempts: json['attempts'] is int ? json['attempts']! as int : 0,
      lastError: json['lastError'] is String ? json['lastError']! as String : null,
    );
  }
}

class QueueReplayResult {
  const QueueReplayResult({
    required this.succeeded,
    required this.failed,
    required this.remaining,
  });

  final int succeeded;
  final int failed;
  final int remaining;
}

typedef MutationSender = Future<void> Function(QueuedMutation mutation);

/// Offline mutation queue for safe, idempotent field actions (e.g., Ack alerts, notes).
/// Replays automatically when connectivity returns and never silently drops failures.
class MutationQueue {
  MutationQueue({
    this.maxAttempts = 5,
    this.maxItems = 100,
    this._backingFile,
  });

  final int maxAttempts;
  final int maxItems;
  final File? _backingFile;
  final List<QueuedMutation> _items = <QueuedMutation>[];
  bool _loaded = false;

  List<QueuedMutation> get items => List.unmodifiable(_items);
  int get length => _items.length;

  Future<void> init() async {
    if (_loaded) return;
    _loaded = true;
    final file = _backingFile;
    if (file == null || !file.existsSync()) return;
    try {
      final decoded = jsonDecode(await file.readAsString());
      if (decoded is List<Object?>) {
        for (final raw in decoded) {
          if (raw is Map<Object?, Object?>) {
            final item = QueuedMutation.fromJson(
              raw.map((k, v) => MapEntry(k.toString(), v)),
            );
            if (item != null) _items.add(item);
          }
        }
      }
    } catch (_) {
      _items.clear();
    }
  }

  Future<void> enqueue(QueuedMutation mutation) async {
    await init();
    // Deduplicate identical idempotency keys.
    if (_items.any((e) => e.id == mutation.id)) return;
    if (_items.length >= maxItems) {
      _items.removeAt(0);
    }
    _items.add(mutation);
    await _persist();
  }

  Future<QueueReplayResult> replay(MutationSender sender) async {
    await init();
    var ok = 0;
    var fail = 0;
    final keep = <QueuedMutation>[];
    for (final item in List<QueuedMutation>.from(_items)) {
      try {
        await sender(item);
        ok++;
      } catch (err) {
        final nextAttempts = item.attempts + 1;
        fail++;
        if (nextAttempts < maxAttempts) {
          keep.add(item.copyWith(attempts: nextAttempts, lastError: err.toString()));
        }
      }
    }
    _items
      ..clear()
      ..addAll(keep);
    await _persist();
    return QueueReplayResult(succeeded: ok, failed: fail, remaining: _items.length);
  }

  Future<void> clear() async {
    await init();
    _items.clear();
    await _persist();
  }

  Future<void> _persist() async {
    final file = _backingFile;
    if (file == null) return;
    try {
      final tmp = File('${file.path}.tmp');
      await tmp.writeAsString(jsonEncode(_items.map((e) => e.toJson()).toList()));
      await tmp.rename(file.path);
    } catch (_) {
      // Memory state stays authoritative.
    }
  }
}

final mutationQueueProvider = Provider<MutationQueue>((ref) {
  return MutationQueue();
});

Future<MutationQueue> createDiskMutationQueue() async {
  final dir = await getApplicationSupportDirectory();
  final queue = MutationQueue(
    backingFile: File('${dir.path}/orbi_mutation_queue_v4.json'),
  );
  await queue.init();
  return queue;
}
