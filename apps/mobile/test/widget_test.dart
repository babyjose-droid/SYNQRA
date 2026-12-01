import 'package:flutter_test/flutter_test.dart';
import 'package:synqra/api.dart';
import 'package:synqra/main.dart';

void main() {
  testWidgets('shows the sign-in screen when signed out', (tester) async {
    await tester.pumpWidget(const SynqraApp(signedIn: false));
    expect(find.text('SYNQRA'), findsOneWidget);
    expect(find.text('Welcome back'), findsOneWidget);
    await tester.tap(find.text('Create an account'));
    await tester.pump();
    expect(find.text('Create your workspace'), findsOneWidget);
  });

  test('formats credits with Indian digit grouping', () {
    expect(formatCredits(999), '999');
    expect(formatCredits(20000), '20,000');
    expect(formatCredits(1234567), '12,34,567');
  });

  test('parses file status from the API', () {
    final f = FileItem.fromJson({
      'id': 'f1', 'filename': 'plan.pdf', 'status': 'processing', 'size_bytes': 2048, 'error': null, 'chunk_count': 0,
    });
    expect(f.pending, isTrue);
    expect(f.ready, isFalse);
    expect(formatBytes(f.sizeBytes), '2 KB');
    expect(FileItem.fromJson({'id': 'f2', 'filename': 'x.txt', 'status': 'ready', 'size_bytes': 10}).ready, isTrue);
    expect(uploadExtensions, contains('xlsx'));
  });
}
