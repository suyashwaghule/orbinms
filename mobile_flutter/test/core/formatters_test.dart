import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/utils/formatters.dart';

void main() {
  group('Formatters', () {
    test('never renders fake 0 ms for offline devices', () {
      expect(Formatters.latencyMs(0, isOnline: false), '--');
      expect(Formatters.latencyMs(null, isOnline: true), '--');
      expect(Formatters.latencyMs(4.26, isOnline: true), '4.3 ms');
      expect(Formatters.latencyMs(24.7, isOnline: true), '25 ms');
    });

    test('formats dBm, delta dB, temperature, and speeds consistently', () {
      expect(Formatters.dbm(-24.126), '-24.13 dBm');
      expect(Formatters.dbm(null), '--');
      expect(Formatters.deltaDb(2.4), '+2.4 dB');
      expect(Formatters.deltaDb(-3.1), '-3.1 dB');
      expect(Formatters.temp(48.2), '48.2°C');
      expect(Formatters.temp(0, fahrenheit: true, decimals: 0), '32°F');
      expect(Formatters.mbps(1500), '1.50 Gbps');
      expect(Formatters.mbps(0.5), '500 Kbps');
      expect(Formatters.mbps(12.34), '12.3 Mbps');
      expect(Formatters.bytesPerSecToRate(125000), '1.0 Mbps');
      expect(Formatters.pps(14500), '14.5k pps');
      expect(Formatters.dataSizeGb(1536), '1.50 TB');
      expect(Formatters.dataSizeGb(0.5), '512 MB');
      expect(Formatters.linkSpeedMbps(10000), '10G');
      expect(Formatters.linkSpeedMbps(100), '100M');
    });

    test('formats uptime and handles clock skew on relativeTime', () {
      expect(Formatters.uptime(45), '45s');
      expect(Formatters.uptime(0, treatZeroAsUnknown: true), '--');
      expect(Formatters.uptime(3665), '1h 1m');
      expect(Formatters.uptime(90000), '1d 1h');
      expect(Formatters.uptime(400 * 86400), '1y 35d');

      final now = DateTime(2026, 12, 20, 12, 0, 0);
      expect(Formatters.relativeTime(now.add(const Duration(seconds: 10)), now: now), 'just now');
      expect(Formatters.relativeTime(now.subtract(const Duration(minutes: 14)), now: now), '14m ago');
      expect(Formatters.relativeTime(now.subtract(const Duration(days: 400)), now: now), '1y ago');
    });

    test('pluralize, MAC normalization, and pairing code formatting', () {
      expect(Formatters.pluralize(1, 'alert'), '1 alert');
      expect(Formatters.pluralize(3, 'alert'), '3 alerts');
      expect(Formatters.normalizeMac('AA:BB-CC.dd ee'), 'aabbccddee');
      expect(Formatters.formatPairingCode('orbi-abcd1234'), 'ORBI-ABCD-1234');
    });
  });

  group('OpticalMath', () {
    test('classifies GPON zones including overload and noDdm', () {
      expect(OpticalMath.classify(-28.5), OpticalZone.criticalLow);
      expect(OpticalMath.classify(-25.0), OpticalZone.marginalLow);
      expect(OpticalMath.classify(-18.0), OpticalZone.optimal);
      expect(OpticalMath.classify(-6.5), OpticalZone.marginalHigh);
      expect(OpticalMath.classify(-3.0), OpticalZone.criticalHigh);
      expect(OpticalMath.classify(null), OpticalZone.noDdm);
      expect(OpticalMath.classify(-50.0), OpticalZone.noDdm);
    });

    test('computes exact linear scale fractions on -32..-4 dBm', () {
      expect(OpticalMath.linearPosition(-32), closeTo(0.0, 0.001));
      expect(OpticalMath.linearPosition(-27), closeTo(5 / 28, 0.001)); // 17.9%
      expect(OpticalMath.linearPosition(-24), closeTo(8 / 28, 0.001)); // 28.6%
      expect(OpticalMath.linearPosition(-20), closeTo(12 / 28, 0.001)); // 42.9%
      expect(OpticalMath.linearPosition(-8), closeTo(24 / 28, 0.001)); // 85.7%
      expect(OpticalMath.linearPosition(-4), closeTo(1.0, 0.001));
    });
  });
}
