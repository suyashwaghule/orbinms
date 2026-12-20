import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/native/biometric_guard.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/widgets.dart';

/// Protected SNMP RW confirmation flow (`AGENTS.md` Rule 6):
/// - Displays live traffic impact warning
/// - Collects optional immutable Change Reason for `device_write_audit_logs`
/// - ALWAYS prompts biometric / device-PIN verification before returning true
Future<({bool confirmed, String reason})> confirmProtectedSnmpWrite(
  BuildContext context,
  WidgetRef ref, {
  required String actionTitle,
  required String impactWarning,
}) async {
  final reasonCtrl = TextEditingController();
  try {
    final proceeded = await AppBottomSheet.show<bool>(
      context: context,
      title: actionTitle,
      subtitle: 'Protected SNMP RW Change',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          StatusCard(
            tone: OrbiTone.warn,
            padding: const EdgeInsets.all(AppSpace.x3),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.warning_amber_rounded, size: 18, color: context.orbi.warnText),
                const SizedBox(width: AppSpace.x2),
                Expanded(
                  child: Text(
                    impactWarning,
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                          color: context.orbi.warnText,
                        ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpace.x4),
          TextField(
            controller: reasonCtrl,
            maxLines: 2,
            textCapitalization: TextCapitalization.sentences,
            decoration: const InputDecoration(
              labelText: 'Change reason (audit log)',
              hintText: 'e.g. Ticket #4421 - flapping link isolation',
            ),
          ),
        ],
      ),
      footer: Row(
        children: [
          Expanded(
            child: AppButton(
              label: 'Cancel',
              variant: AppButtonVariant.secondary,
              onPressed: () => Navigator.of(context).pop(false),
            ),
          ),
          const SizedBox(width: AppSpace.x3),
          Expanded(
            child: AppButton(
              label: 'Verify & Apply',
              variant: AppButtonVariant.danger,
              icon: Icons.fingerprint_rounded,
              onPressed: () => Navigator.of(context).pop(true),
            ),
          ),
        ],
      ),
    );

    if (proceeded != true) {
      return (confirmed: false, reason: '');
    }

    final authOk = await ref
        .read(biometricGuardProvider.notifier)
        .confirmSensitiveWrite(actionTitle);
    if (!authOk) {
      return (confirmed: false, reason: '');
    }
    return (confirmed: true, reason: reasonCtrl.text.trim());
  } finally {
    reasonCtrl.dispose();
  }
}
