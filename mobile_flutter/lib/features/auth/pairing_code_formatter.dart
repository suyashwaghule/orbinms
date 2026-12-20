import 'package:flutter/services.dart';

import '../../core/native/qr_payload_parser.dart';
import '../../core/utils/formatters.dart';

/// Cursor-preserving input formatter for `ORBI-XXXX-XXXX` pairing codes.
/// Also parses pasted deep links (`orbinms://pair?code=...&server=...`).
class PairingCodeFormatter extends TextInputFormatter {
  const PairingCodeFormatter({this.onExtractedServerUrl});

  final void Function(String serverUrl)? onExtractedServerUrl;

  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final raw = newValue.text;
    // Detect smart paste of full URL or deep link.
    if (raw.contains('://') || raw.contains('code=')) {
      final parsed = QrPayloadParser.parse(raw);
      if (parsed is QrPairingPayload) {
        if (parsed.serverUrl != null && parsed.serverUrl!.isNotEmpty) {
          onExtractedServerUrl?.call(parsed.serverUrl!);
        }
        final formatted = Formatters.formatPairingCode(parsed.code);
        return TextEditingValue(
          text: formatted,
          selection: TextSelection.collapsed(offset: formatted.length),
        );
      }
    }

    // Count alphanumeric characters before cursor in newValue.
    final selEnd = newValue.selection.end.clamp(0, raw.length);
    final alnumBeforeCursor = raw
        .substring(0, selEnd)
        .replaceAll(RegExp(r'[^A-Za-z0-9]'), '')
        .length
        .clamp(0, 12);

    final formatted = Formatters.formatPairingCode(raw);

    // Map alphanumeric index back to formatted cursor offset (accounting for dashes).
    var count = 0;
    var targetOffset = formatted.length;
    for (var i = 0; i < formatted.length; i++) {
      if (count == alnumBeforeCursor) {
        targetOffset = i;
        break;
      }
      if (formatted[i] != '-') {
        count++;
      }
    }

    return TextEditingValue(
      text: formatted,
      selection: TextSelection.collapsed(offset: targetOffset),
    );
  }
}
