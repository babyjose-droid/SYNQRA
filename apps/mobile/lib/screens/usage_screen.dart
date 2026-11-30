import 'package:flutter/material.dart';

import '../api.dart';
import 'login_screen.dart';

class UsageScreen extends StatefulWidget {
  const UsageScreen({super.key});

  @override
  State<UsageScreen> createState() => _UsageScreenState();
}

class _UsageScreenState extends State<UsageScreen> {
  Map<String, dynamic>? _me;
  Map<String, dynamic>? _usage;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final me = await Api.instance.get('/v1/me') as Map<String, dynamic>;
      final usage = await Api.instance.get('/v1/usage') as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _me = me;
          _usage = usage;
        });
      }
    } catch (_) {
      // Shown as empty state; pull to refresh retries.
    }
  }

  Future<void> _logout() async {
    await Api.instance.logout();
    if (!mounted) return;
    Navigator.of(context).pushAndRemoveUntil(
      MaterialPageRoute<void>(builder: (_) => const LoginScreen()),
      (_) => false,
    );
  }

  @override
  Widget build(BuildContext context) {
    final u = _usage;
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(padding: const EdgeInsets.all(16), children: [
        ListTile(
          leading: CircleAvatar(child: Text(((_me?['display_name'] as String?) ?? '?').characters.first)),
          title: Text('${_me?['display_name'] ?? ''}'),
          subtitle: Text('${_me?['email'] ?? ''}'),
        ),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Credits left', style: Theme.of(context).textTheme.labelLarge),
              Text(u == null ? '—' : formatCredits(u['balance'] as num),
                  style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800)),
              Text('Plan: ${u?['plan_id'] ?? '—'} · manage plans on the web'),
            ]),
          ),
        ),
        const SizedBox(height: 8),
        Text('Recent usage', style: Theme.of(context).textTheme.titleMedium),
        for (final e in (u?['events'] as List? ?? const []).take(20))
          ListTile(dense: true, title: Text('${e['intent']} · ${e['model_id']}'), trailing: Text('${e['credits']} cr')),
        const SizedBox(height: 16),
        OutlinedButton.icon(onPressed: _logout, icon: const Icon(Icons.logout), label: const Text('Log out')),
      ]),
    );
  }
}
