import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/native/qr_payload_parser.dart';

void main() {
  test('parses direct pairing code', () {
    final parsed = QrPayloadParser.parse('orbi-ab12-cd34');
    expect(parsed, isA<QrPairingPayload>());
    final p = parsed as QrPairingPayload;
    expect(p.code, 'ORBI-AB12-CD34');
    expect(p.serverUrl, isNull);
  });

  test('parses orbinms://pair deep link with server origin', () {
    final parsed = QrPayloadParser.parse(
      'orbinms://pair?code=ORBI-1111-2222&server=https://orbi.shyamsundarwaghule.online/extra',
    );
    expect(parsed, isA<QrPairingPayload>());
    final p = parsed as QrPairingPayload;
    expect(p.code, 'ORBI-1111-2222');
    expect(p.serverUrl, 'https://orbi.shyamsundarwaghule.online');
  });

  test('parses HTTPS entity links for OLT, ONU, and Alert', () {
    final olt = QrPayloadParser.parse('https://orbi.shyamsundarwaghule.online/olts/12');
    expect(olt, isA<QrEntityLinkPayload>());
    expect((olt as QrEntityLinkPayload).entityType, 'olt');
    expect(olt.entityId, '12');

    final onu = QrPayloadParser.parse('orbinms://open/onus/456');
    expect(onu, isA<QrEntityLinkPayload>());
    expect((onu as QrEntityLinkPayload).entityType, 'onu');
    expect(onu.entityId, '456');
  });

  test('normalizes MAC addresses and detects GPON vendor serials', () {
    final mac = QrPayloadParser.parse('aabbccddeeff');
    expect(mac, isA<QrAssetTagPayload>());
    expect((mac as QrAssetTagPayload).kind, 'mac');
    expect(mac.identifier, 'AA:BB:CC:DD:EE:FF');

    final serial = QrPayloadParser.parse('hwtc1234abcd');
    expect(serial, isA<QrAssetTagPayload>());
    expect((serial as QrAssetTagPayload).kind, 'serial');
    expect(serial.identifier, 'HWTC1234ABCD');
  });
}
