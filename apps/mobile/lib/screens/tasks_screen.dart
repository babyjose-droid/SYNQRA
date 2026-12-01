import 'package:flutter/material.dart';

import '../api.dart';

class TasksScreen extends StatefulWidget {
  const TasksScreen({super.key});

  @override
  State<TasksScreen> createState() => _TasksScreenState();
}

class _TasksScreenState extends State<TasksScreen> {
  List<dynamic> _tasks = [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final t = await Api.instance.get('/v1/tasks') as List<dynamic>;
      if (mounted) setState(() => _tasks = t);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Could not load tasks');
    }
  }

  Future<void> _newResearch() async {
    final ctrl = TextEditingController();
    final q = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('New research'),
        content: TextField(controller: ctrl, autofocus: true, decoration: const InputDecoration(hintText: 'Your question')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, ctrl.text.trim()), child: const Text('Research')),
        ],
      ),
    );
    if (q == null || q.length < 5) return;
    try {
      await Api.instance.post('/v1/tasks', {'task_type': 'research', 'input': {'question': q}},
          {'Idempotency-Key': Api.idempotencyKey()});
      await _load();
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Research & agents')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _newResearch,
        icon: const Icon(Icons.travel_explore),
        label: const Text('Research'),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(children: [
          if (_error != null) Padding(padding: const EdgeInsets.all(16), child: Text(_error!)),
          if (_tasks.isEmpty && _error == null)
            const Padding(padding: EdgeInsets.all(24), child: Text('No tasks yet. Start research, or run agents on the web.')),
          for (final t in _tasks)
            ListTile(
              title: Text('${t['title']}', maxLines: 2, overflow: TextOverflow.ellipsis),
              subtitle: Text('${t['task_type']} · ${t['credits_used']} credits'),
              trailing: _StatusChip('${t['status']}'),
              onTap: () async {
                await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => TaskDetailScreen(id: '${t['id']}')));
                await _load();
              },
            ),
        ]),
      ),
    );
  }
}

class _StatusChip extends StatelessWidget {
  const _StatusChip(this.status);
  final String status;

  @override
  Widget build(BuildContext context) {
    final warn = status == 'awaiting_approval';
    return Chip(
      label: Text(status.replaceAll('_', ' ')),
      backgroundColor: warn ? Colors.amber.shade100 : null,
      visualDensity: VisualDensity.compact,
    );
  }
}

class TaskDetailScreen extends StatefulWidget {
  const TaskDetailScreen({super.key, required this.id});
  final String id;

  @override
  State<TaskDetailScreen> createState() => _TaskDetailScreenState();
}

class _TaskDetailScreenState extends State<TaskDetailScreen> {
  Map<String, dynamic>? _t;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final t = await Api.instance.get('/v1/tasks/${widget.id}') as Map<String, dynamic>;
    if (!mounted) return;
    setState(() => _t = t);
    if (t['status'] == 'queued' || t['status'] == 'running') {
      await Future<void>.delayed(const Duration(seconds: 2));
      if (mounted) await _load();
    }
  }

  Future<void> _decide(String approvalId, bool approved) async {
    try {
      await Api.instance.post('/v1/tasks/${widget.id}/approve', {'approval_id': approvalId, 'approved': approved});
      await _load();
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = _t;
    if (t == null) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    final output = (t['output'] as Map)['report'] ?? (t['output'] as Map)['deliverable'];
    final pending = (t['approvals'] as List).where((a) => a['decision'] == 'pending').toList();
    return Scaffold(
      appBar: AppBar(title: Text('${t['title']}', maxLines: 1, overflow: TextOverflow.ellipsis)),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Text('Status: ${'${t['status']}'.replaceAll('_', ' ')} · ${t['credits_used']} / ${t['budget_cap']} credits'),
        const SizedBox(height: 12),
        for (final a in pending)
          Card(
            color: Colors.amber.shade50,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Approval needed: ${'${a['action_type']}'.replaceAll('_', ' ')}',
                    style: const TextStyle(fontWeight: FontWeight.w700, color: Colors.black)),
                for (final e in ((a['payload'] as Map)['params'] as Map).entries)
                  Text('${e.key}: ${e.value}', style: const TextStyle(color: Colors.black87)),
                const SizedBox(height: 8),
                Row(children: [
                  FilledButton(onPressed: () => _decide('${a['id']}', true), child: const Text('Approve')),
                  const SizedBox(width: 8),
                  OutlinedButton(onPressed: () => _decide('${a['id']}', false), child: const Text('Reject')),
                ]),
              ]),
            ),
          ),
        for (final s in (t['steps'] as List))
          ListTile(
            dense: true,
            leading: Icon(s['status'] == 'done' ? Icons.check_circle : Icons.radio_button_unchecked),
            title: Text('${s['agent_type']}'),
            subtitle: Text('${s['title']}'),
            trailing: Text('${s['status']}'.replaceAll('_', ' ')),
          ),
        if (output != null) ...[
          const Divider(),
          SelectableText('$output'),
        ],
        for (final s in (t['sources'] as List)) Text('[${s['n']}] ${s['title']}', style: const TextStyle(fontSize: 12)),
      ]),
    );
  }
}
