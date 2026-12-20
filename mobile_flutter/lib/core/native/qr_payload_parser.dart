/// Parsed QR / barcode payloads shared by Activation and Asset/ONU Lookup.
sealed class QrPayload {
  const QrPayload(this.raw);
  final String raw;
}

final class QrPairingPayload extends QrPayload {
  const QrPairingPayload({
    required String raw,
    required this.code,
    this.serverUrl,
  }) : super(raw);

  final String code;
  final String? serverUrl;
}

final class QrEntityLinkPayload extends QrPayload {
  const QrEntityLinkPayload({
    required String raw,
    required this.entityType,
    required this.entityId,
  }) : super(raw);

  /// One of: olt, onu, alert, device
  final String entityType;
  final String entityId;
}

final class QrAssetTagPayload extends QrPayload {
  const QrAssetTagPayload({
    required String raw,
    required this.identifier,
    required this.kind,
  }) : super(raw);

  final String identifier;

  /// One of: mac, serial, generic
  final String kind;
}

class QrPayloadParser {
  const QrPayloadParser._();

  static final RegExp _pairingCodeRe = RegExp(
    r'\b(ORBI-[A-Z0-9]{4}-[A-Z0-9]{4})\b',
    caseSensitive: false,
  );
  static final RegExp _macRe = RegExp(
    r'^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$|^[0-9A-Fa-f]{12}$',
  );
  static final RegExp _ponSerialRe = RegExp(
    r'^[A-Z]{4}[0-9A-Fa-f]{8}$',
  );

  static QrPayload parse(String rawInput) {
    final trimmed = rawInput.trim();
    if (trimmed.isEmpty) {
      return const QrAssetTagPayload(raw: '', identifier: '', kind: 'generic');
    }

    // 1. Direct manual pairing code
    final codeMatch = _pairingCodeRe.firstMatch(trimmed);
    if (trimmed.length <= 20 && codeMatch != null) {
      return QrPairingPayload(
        raw: trimmed,
        code: codeMatch.group(1)!.toUpperCase(),
      );
    }

    // 2. URI formats: orbinms://pair?code=...&server=... or https://.../olts/12
    final uri = Uri.tryParse(trimmed);
    if (uri != null && (uri.scheme == 'orbinms' || uri.scheme == 'https' || uri.scheme == 'http')) {
      final qpCode = uri.queryParameters['code'] ?? uri.queryParameters['pairing_code'];
      if ((uri.scheme == 'orbinms' && uri.host == 'pair') || qpCode != null) {
        final extractedCode = (qpCode ?? codeMatch?.group(1) ?? '').trim().toUpperCase();
        if (extractedCode.isNotEmpty) {
          String? serverUrl = uri.queryParameters['server'] ?? uri.queryParameters['url'];
          if ((serverUrl == null || serverUrl.isEmpty) && uri.scheme == 'https') {
            serverUrl = '${uri.scheme}://${uri.authority}';
          }
          return QrPairingPayload(
            raw: trimmed,
            code: extractedCode,
            serverUrl: _sanitizeHttpsOrigin(serverUrl),
          );
        }
      }

      // Entity deep links (e.g. orbinms://open/olts/12 or https://host/onus/45)
      final segments = <String>[
        if (uri.scheme == 'orbinms' && uri.host != 'open' && uri.host != 'pair' && uri.host.isNotEmpty)
          uri.host,
        ...uri.pathSegments.where((s) => s.isNotEmpty),
      ];
      if (segments.length >= 2) {
        final head = segments[0].toLowerCase();
        final id = segments[1].trim();
        final mapped = switch (head) {
          'olt' || 'olts' => 'olt',
          'onu' || 'onus' => 'onu',
          'alert' || 'alerts' => 'alert',
          'device' || 'devices' => 'device',
          _ => null,
        };
        if (mapped != null && id.isNotEmpty) {
          return QrEntityLinkPayload(
            raw: trimmed,
            entityType: mapped,
            entityId: id,
          );
        }
      }
    }

    // 3. Hardware MAC address
    if (_macRe.hasMatch(trimmed)) {
      final hexOnly = trimmed.replaceAll(RegExp(r'[^0-9A-Fa-f]'), '').toUpperCase();
      final formatted = List<String>.generate(
        6,
        (i) => hexOnly.substring(i * 2, i * 2 + 2),
      ).join(':');
      return QrAssetTagPayload(raw: trimmed, identifier: formatted, kind: 'mac');
    }

    // 4. GPON vendor serial (e.g. HWTC1234ABCD)
    final upper = trimmed.toUpperCase();
    if (_ponSerialRe.hasMatch(upper)) {
      return QrAssetTagPayload(raw: trimmed, identifier: upper, kind: 'serial');
    }

    // 5. Fallback raw identifier
    return QrAssetTagPayload(raw: trimmed, identifier: trimmed, kind: 'generic');
  }

  static String? _sanitizeHttpsOrigin(String? raw) {
    if (raw == null || raw.trim().isEmpty) return null;
    final parsed = Uri.tryParse(raw.trim());
    if (parsed == null || !parsed.hasScheme || parsed.host.isEmpty) return null;
    if (parsed.scheme != 'https' && parsed.scheme != 'http') return null;
    final port = parsed.hasPort ? ':${parsed.port}' : '';
    return '${parsed.scheme}://${parsed.host}$port';
  }
}
