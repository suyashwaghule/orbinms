import 'dart:collection';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Severity level for internal sanitized diagnostic entries.
enum DiagnosticLevel { info, warning, error, fatal }

class DiagnosticEntry {
  const DiagnosticEntry({
    required this.timestamp,
    required this.level,
    required this.source,
    required this.message,
    this.stackPreview,
  });

  final DateTime timestamp;
  final DiagnosticLevel level;
  final String source;
  final String message;
  final String? stackPreview;

  String toLogLine() {
    final ts = timestamp.toUtc().toIso8601String();
    final lvl = level.name.toUpperCase().padRight(7);
    final base = '$ts [$lvl] [$source] $message';
    if (stackPreview == null || stackPreview!.isEmpty) return base;
    return '$base\n$stackPreview';
  }
}

/// Sanitized ring-buffer diagnostics log for Settings -> Export Debug Log.
/// Strips bearer tokens, JWTs, refresh tokens, passwords, and pairing codes before storage.
class DiagnosticsLog {
  DiagnosticsLog({this.maxEntries = 250});

  final int maxEntries;
  final ListQueue<DiagnosticEntry> _entries = ListQueue<DiagnosticEntry>();

  static final RegExp _bearerRe = RegExp(
    r'Bearer\s+[A-Za-z0-9\-._~+/]+=*',
    caseSensitive: false,
  );
  static final RegExp _jwtRe = RegExp(
    r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{6,}',
  );
  static final RegExp _secretFieldRe = RegExp(
    r'((?:password|passwd|secret|token|device_refresh_token|refresh_token|access_token|api_?key|authorization|code)\s*[=:]\s*)(?!Bearer\s)([^\s,&;"\x27}]+)',
    caseSensitive: false,
  );
  static final RegExp _pairingCodeRe = RegExp(
    r'\bORBI-[A-Z0-9]{4}-[A-Z0-9]{4}\b',
    caseSensitive: false,
  );

  static String sanitize(String input) {
    var out = input;
    out = out.replaceAll(_bearerRe, 'Bearer [REDACTED]');
    out = out.replaceAll(_jwtRe, '[REDACTED_JWT]');
    out = out.replaceAll(_pairingCodeRe, 'ORBI-XXXX-XXXX');
    out = out.replaceAllMapped(
      _secretFieldRe,
      (m) => '${m.group(1)}[REDACTED]',
    );
    return out;
  }

  void record(
    DiagnosticLevel level,
    String source,
    String message, {
    StackTrace? stackTrace,
    DateTime? timestamp,
  }) {
    final cleanMsg = sanitize(message).trim();
    final stackText = stackTrace == null
        ? null
        : sanitize(
            stackTrace.toString().split('\n').take(6).join('\n'),
          );

    if (_entries.length >= maxEntries) {
      _entries.removeFirst();
    }
    _entries.addLast(
      DiagnosticEntry(
        timestamp: timestamp ?? DateTime.now(),
        level: level,
        source: source,
        message: cleanMsg.length > 600 ? '${cleanMsg.substring(0, 600)}...' : cleanMsg,
        stackPreview: stackText,
      ),
    );
  }

  void info(String source, String message) =>
      record(DiagnosticLevel.info, source, message);

  void warning(String source, String message) =>
      record(DiagnosticLevel.warning, source, message);

  void error(String source, Object error, [StackTrace? stackTrace]) =>
      record(DiagnosticLevel.error, source, error.toString(), stackTrace: stackTrace);

  void fatal(String source, Object error, [StackTrace? stackTrace]) =>
      record(DiagnosticLevel.fatal, source, error.toString(), stackTrace: stackTrace);

  List<DiagnosticEntry> get entries => List<DiagnosticEntry>.unmodifiable(_entries);

  int get length => _entries.length;

  void clear() => _entries.clear();

  String exportText({String? appVersion, String? deviceLabel}) {
    final header = <String>[
      'OrbiNMS Mobile Diagnostics Export',
      if (appVersion != null) 'App Version: $appVersion',
      if (deviceLabel != null) 'Device: $deviceLabel',
      'Exported At (UTC): ${DateTime.now().toUtc().toIso8601String()}',
      'Entries: ${_entries.length}',
      '---',
    ];
    final lines = _entries.map((e) => e.toLogLine());
    return <String>[...header, ...lines].join('\n');
  }

  /// Installs global Flutter and isolate error hooks without crashing the UI shell.
  void installGlobalErrorHandlers() {
    final prevFlutterError = FlutterError.onError;
    FlutterError.onError = (FlutterErrorDetails details) {
      record(
        DiagnosticLevel.error,
        'FlutterError',
        details.exceptionAsString(),
        stackTrace: details.stack,
      );
      if (kDebugMode) {
        prevFlutterError?.call(details);
      }
    };

    PlatformDispatcher.instance.onError = (Object err, StackTrace stack) {
      fatal('PlatformDispatcher', err, stack);
      // Returning true prevents unhandled crash dialog after recording diagnostics.
      return true;
    };
  }
}

final diagnosticsLogProvider = Provider<DiagnosticsLog>((ref) {
  return DiagnosticsLog();
});
