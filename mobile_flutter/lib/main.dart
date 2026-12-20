import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'core/native/diagnostics_log.dart';
import 'core/storage/cache_store.dart';
import 'core/storage/mutation_queue.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final diagnostics = DiagnosticsLog();
  diagnostics.installGlobalErrorHandlers();

  final cacheStore = await createDiskCacheStore();
  final mutationQueue = await createDiskMutationQueue();

  runApp(
    ProviderScope(
      overrides: [
        diagnosticsLogProvider.overrideWithValue(diagnostics),
        cacheStoreProvider.overrideWithValue(cacheStore),
        mutationQueueProvider.overrideWithValue(mutationQueue),
      ],
      child: const OrbiNmsApp(),
    ),
  );
}
