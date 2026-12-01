import 'package:flutter/material.dart';

import 'api.dart';
import 'screens/home_screen.dart';
import 'screens/login_screen.dart';

const purple = Color(0xFF7B3FF2);
const indigo = Color(0xFF201B8B);
const richBlack = Color(0xFF0B0F1A);

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Api.instance.load();
  runApp(const SynqraApp());
}

class SynqraApp extends StatelessWidget {
  const SynqraApp({super.key, this.signedIn});

  /// Overrides the stored session state (used by tests).
  final bool? signedIn;

  ThemeData _theme(Brightness b) => ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(seedColor: purple, brightness: b, primary: purple),
        scaffoldBackgroundColor: b == Brightness.dark ? richBlack : const Color(0xFFF8FAFC),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(minimumSize: const Size(48, 48), backgroundColor: purple),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final isIn = signedIn ?? Api.instance.signedIn;
    return MaterialApp(
      title: 'SYNQRA',
      debugShowCheckedModeBanner: false,
      theme: _theme(Brightness.light),
      darkTheme: _theme(Brightness.dark),
      home: isIn ? const HomeScreen() : const LoginScreen(),
    );
  }
}
