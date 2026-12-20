import 'package:material_ui/material_ui.dart';

import '../theme/app_tokens.dart';

/// Accessible 48dp search bar with clear button and optional QR scan trigger.
class AppSearchBar extends StatefulWidget {
  const AppSearchBar({
    super.key,
    required this.controller,
    required this.hintText,
    this.onChanged,
    this.onSubmitted,
    this.onClear,
    this.onQrTap,
    this.autofocus = false,
  });

  final TextEditingController controller;
  final String hintText;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;
  final VoidCallback? onClear;
  final VoidCallback? onQrTap;
  final bool autofocus;

  @override
  State<AppSearchBar> createState() => _AppSearchBarState();
}

class _AppSearchBarState extends State<AppSearchBar> {
  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_sync);
  }

  @override
  void didUpdateWidget(covariant AppSearchBar oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.controller != widget.controller) {
      oldWidget.controller.removeListener(_sync);
      widget.controller.addListener(_sync);
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(_sync);
    super.dispose();
  }

  void _sync() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final c = context.orbi;
    final hasText = widget.controller.text.isNotEmpty;

    return TextField(
      controller: widget.controller,
      autofocus: widget.autofocus,
      autocorrect: false,
      enableSuggestions: false,
      textInputAction: TextInputAction.search,
      onChanged: widget.onChanged,
      onSubmitted: widget.onSubmitted,
      style: Theme.of(context).textTheme.bodyLarge?.copyWith(color: c.textPrimary),
      decoration: InputDecoration(
        hintText: widget.hintText,
        prefixIcon: Icon(Icons.search_rounded, color: c.textMuted, size: 20),
        constraints: const BoxConstraints(minHeight: AppSpace.tapMin),
        suffixIcon: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (hasText)
              IconButton(
                tooltip: 'Clear search',
                constraints: const BoxConstraints(
                  minWidth: AppSpace.tapMin,
                  minHeight: AppSpace.tapMin,
                ),
                icon: Icon(Icons.close_rounded, color: c.textSecondary, size: 20),
                onPressed: () {
                  widget.controller.clear();
                  widget.onChanged?.call('');
                  widget.onClear?.call();
                },
              ),
            if (widget.onQrTap != null)
              IconButton(
                tooltip: 'Scan QR or barcode',
                constraints: const BoxConstraints(
                  minWidth: AppSpace.tapMin,
                  minHeight: AppSpace.tapMin,
                ),
                icon: Icon(Icons.qr_code_scanner_rounded, color: c.accentText, size: 20),
                onPressed: widget.onQrTap,
              ),
          ],
        ),
      ),
    );
  }
}
