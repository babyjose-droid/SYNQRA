import 'package:flutter/material.dart';

import '../api.dart';

class _Msg {
  _Msg(this.user, this.text);
  final bool user;
  String text;
  String? model;
  String? reason;
  int? credits;
  String? error;
  List<String> citations = [];
  bool done = false;
}

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key});

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final List<_Msg> _msgs = [];
  String? _conversationId;
  bool _busy = false;

  Future<void> _send() async {
    final text = _input.text.trim();
    if (text.isEmpty || _busy) return;
    _input.clear();
    final reply = _Msg(false, '');
    setState(() {
      _busy = true;
      _msgs.addAll([_Msg(true, text), reply]);
    });
    try {
      await for (final e in Api.instance.chat(text, conversationId: _conversationId)) {
        setState(() {
          switch (e.type) {
            case 'route':
              _conversationId = e.data['conversation_id'] as String?;
              reply.model = e.data['display_name'] as String?;
              reply.reason = e.data['reason'] as String?;
              reply.text = '';
            case 'citations':
              reply.citations = [
                for (final s in (e.data['sources'] as List)) '[${s['n']}] ${s['filename']} · ${s['location']}'
              ];
            case 'token':
              reply.text += e.data['text'] as String;
            case 'usage':
              reply.credits = e.data['credits'] as int?;
            case 'done':
              reply.done = true;
            case 'error':
              reply.error = e.data['message'] as String?;
          }
        });
        _scrollDown();
      }
    } on ApiException catch (e) {
      setState(() => reply.error = e.message);
    } catch (_) {
      setState(() => reply.error = 'Connection lost. Please retry.');
    } finally {
      setState(() {
        reply.done = true;
        _busy = false;
      });
    }
  }

  void _scrollDown() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) _scroll.jumpTo(_scroll.position.maxScrollExtent);
    });
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Column(children: [
      ListTile(
        leading: Image.asset('assets/synqra-s.png', width: 28, semanticLabel: ''),
        title: const Text('Chat', style: TextStyle(fontWeight: FontWeight.w700)),
        trailing: IconButton(
          tooltip: 'New chat',
          icon: const Icon(Icons.add),
          onPressed: _busy ? null : () => setState(() {
            _msgs.clear();
            _conversationId = null;
          }),
        ),
      ),
      Expanded(
        child: _msgs.isEmpty
            ? const Center(
                child: Padding(
                  padding: EdgeInsets.all(32),
                  child: Text('Ask anything. SYNQRA picks a suitable model and shows the cost.',
                      textAlign: TextAlign.center),
                ),
              )
            : ListView.builder(
                controller: _scroll,
                padding: const EdgeInsets.all(12),
                itemCount: _msgs.length,
                itemBuilder: (_, i) {
                  final m = _msgs[i];
                  if (m.user) {
                    return Align(
                      alignment: Alignment.centerRight,
                      child: Container(
                        margin: const EdgeInsets.symmetric(vertical: 6),
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(color: scheme.primary, borderRadius: BorderRadius.circular(16)),
                        child: Text(m.text, style: TextStyle(color: scheme.onPrimary)),
                      ),
                    );
                  }
                  return Container(
                    margin: const EdgeInsets.symmetric(vertical: 6),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.surfaceContainerHighest,
                      borderRadius: BorderRadius.circular(16),
                    ),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      if (m.model != null)
                        Text('${m.model} — ${m.reason ?? ''}', style: Theme.of(context).textTheme.labelSmall),
                      const SizedBox(height: 4),
                      SelectableText(m.text.isEmpty && !m.done ? '…' : m.text),
                      for (final c in m.citations) Text(c, style: TextStyle(color: scheme.primary, fontSize: 12)),
                      if (m.error != null) Text(m.error!, style: TextStyle(color: scheme.error)),
                      if (m.credits != null)
                        Text('${formatCredits(m.credits!)} credits', style: Theme.of(context).textTheme.labelSmall),
                    ]),
                  );
                },
              ),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
        child: Row(children: [
          Expanded(
            child: TextField(
              controller: _input,
              minLines: 1,
              maxLines: 5,
              textInputAction: TextInputAction.send,
              onSubmitted: (_) => _send(),
              decoration: const InputDecoration(hintText: 'Message SYNQRA', border: OutlineInputBorder()),
            ),
          ),
          const SizedBox(width: 8),
          IconButton.filled(tooltip: 'Send', onPressed: _busy ? null : _send, icon: const Icon(Icons.arrow_upward)),
        ]),
      ),
    ]);
  }
}
