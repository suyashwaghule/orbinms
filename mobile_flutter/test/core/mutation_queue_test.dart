import 'package:flutter_test/flutter_test.dart';
import 'package:orbinms_mobile/core/storage/mutation_queue.dart';

void main() {
  test('MutationQueue deduplicates, replays, retries, and drops after maxAttempts', () async {
    final queue = MutationQueue(maxAttempts: 2);
    final t = DateTime(2026, 12, 20);

    await queue.enqueue(
      QueuedMutation(id: 'ack-1', method: 'POST', path: '/api/mobile/alerts/1/ack', body: const {}, createdAt: t),
    );
    await queue.enqueue(
      QueuedMutation(id: 'ack-1', method: 'POST', path: '/api/mobile/alerts/1/ack', body: const {}, createdAt: t),
    );
    await queue.enqueue(
      QueuedMutation(id: 'ack-2', method: 'POST', path: '/api/mobile/alerts/2/ack', body: const {}, createdAt: t),
    );
    expect(queue.length, 2);

    final r1 = await queue.replay((m) async {
      if (m.id == 'ack-2') throw Exception('network down');
    });
    expect(r1.succeeded, 1);
    expect(r1.failed, 1);
    expect(r1.remaining, 1);

    final r2 = await queue.replay((_) async {
      throw Exception('still down');
    });
    expect(r2.succeeded, 0);
    expect(r2.failed, 1);
    expect(r2.remaining, 0); // Dropped after hitting maxAttempts=2
  });
}
