import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/native/diagnostics_log.dart';

void main() {
  test('DiagnosticsLog sanitizes tokens, JWTs, passwords, and pairing codes', () {
    const raw = 'Authorization: Bearer abc123def456 '
        'jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig123456 '
        'password=SuperSecret! device_refresh_token=rf_99999 '
        'pair=ORBI-A1B2-C3D4';

    final clean = DiagnosticsLog.sanitize(raw);
    expect(clean, isNot(contains('abc123def456')));
    expect(clean, isNot(contains('eyJhbGciOiJIUzI1NiJ9')));
    expect(clean, isNot(contains('SuperSecret!')));
    expect(clean, isNot(contains('rf_99999')));
    expect(clean, isNot(contains('ORBI-A1B2-C3D4')));
    expect(clean, contains('Bearer [REDACTED]'));
    expect(clean, contains('[REDACTED_JWT]'));
    expect(clean, contains('ORBI-XXXX-XXXX'));
  });

  test('DiagnosticsLog enforces ring buffer maxEntries and exports cleanly', () {
    final log = DiagnosticsLog(maxEntries: 3);
    log.info('S1', 'first');
    log.warning('S2', 'second');
    log.error('S3', 'third token=secret123');
    log.fatal('S4', 'fourth');

    expect(log.length, 3);
    final msgs = log.entries.map((e) => e.message).toList();
    expect(msgs, equals(['second', 'third token=[REDACTED]', 'fourth']));

    final exported = log.exportText(appVersion: '4.0.0+1', deviceLabel: 'Pixel 8');
    expect(exported, contains('OrbiNMS Mobile Diagnostics Export'));
    expect(exported, contains('App Version: 4.0.0+1'));
    expect(exported, contains('Entries: 3'));
  });
}
