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
}
