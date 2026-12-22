import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/features/tools/orbi_models.dart';

void main() {
  test('OrbiResponse parses rich cards, actions, playbook, targets, and pagination', () {
    final res = OrbiResponse.fromJson(<String, Object?>{
      'reply': 'Health check complete.',
      'interaction_id': 42,
      'state': 'warning',
      'intent': 'device_health',
      'suggestions': <Object?>['Poll now', 'Show fleet overview'],
      'cards': <Object?>[
        <String, Object?>{
          'type': 'metrics',
          'title': 'Live Vitals',
          'items': <Object?>[
            <String, Object?>{'label': 'CPU', 'value': '82%', 'tone': 'warning'},
          ],
        },
        <String, Object?>{
          'type': 'table',
          'title': 'MAC Table',
          'columns': <Object?>['MAC', 'PON'],
          'rows': <Object?>[
            <Object?>['AA:BB:CC:DD:EE:FF', '1/1'],
          ],
        },
        <String, Object?>{
          'type': 'steps',
          'title': 'Checklist',
          'steps': <Object?>['Check ping', 'Check SNMP'],
          'tips': <Object?>['UDP/161 must be open'],
        },
        <String, Object?>{
          'type': 'cli',
          'title': 'SNMP Test',
          'code': 'snmpget -v2c -c public 10.0.0.1 1.3.6.1.2.1.1.1.0',
        },
      ],
      'actions': <Object?>[
        <String, Object?>{
          'type': 'orbi_action',
          'action_id': 'onu_reboot',
          'device_id': 5,
          'onu_id': 12,
          'label': 'Reboot ONU',
          'confirm_text': 'Confirm reboot?',
        },
        <String, Object?>{
          'label': 'Open OLT',
          'href': '/portals/network/olt-details.html',
        },
      ],
      'playbook_state': <String, Object?>{
        'playbook_id': 'pon_mass_los',
        'title': 'PON LOS Triage',
        'step': 'scope_check',
        'step_num': 1,
        'total_steps': 4,
      },
      'resolved_device': <String, Object?>{
        'id': 5,
        'name': 'OLT-1',
        'ip_address': '10.0.0.1',
      },
      'resolved_onu': <String, Object?>{
        'id': 12,
        'serial_number': 'HWTC1234ABCD',
        'status': 'LOS',
      },
      'pagination': <String, Object?>{
        'offset': 0,
        'limit': 20,
        'total': 55,
        'has_more': true,
        'next_token': 'cur_20',
      },
    });

    expect(res.answer, 'Health check complete.');
    expect(res.interactionId, '42');
    expect(res.state, 'warning');
    expect(res.cards.length, 4);
    expect(res.cards[0].items.first.value, '82%');
    expect(res.cards[1].columns, <String>['MAC', 'PON']);
    expect(res.cards[1].rows.first, <String>['AA:BB:CC:DD:EE:FF', '1/1']);
    expect(res.cards[2].steps.length, 2);
    expect(res.cards[2].tips.first, 'UDP/161 must be open');
    expect(res.cards[3].code, contains('snmpget'));
    expect(res.actions[0].isExecutable, isTrue);
    expect(res.actions[0].isSensitiveWrite, isTrue);
    expect(res.actions[1].isExecutable, isFalse);
    expect(res.playbookState?.stepNum, 1);
    expect(res.resolvedDevice?.name, 'OLT-1');
    expect(res.resolvedOnu?.serialNumber, 'HWTC1234ABCD');
    expect(res.pagination?.hasMore, isTrue);
    expect(res.pagination?.nextToken, 'cur_20');
  });
}
