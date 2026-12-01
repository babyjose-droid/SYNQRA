import 'package:flutter/material.dart';

import '../api.dart';
import 'files_screen.dart';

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
  final List<FileItem> _attached = [];

  Future<void> _attach() async {
    List<FileItem> files;
    try {
      files = (await Api.instance.listFiles()).where((f) => f.ready).toList();
    } on ApiException catch (e) {
      _toast(e.message);
      return;
    }
    if (!mounted) return;
    final choice = await showModalBottomSheet<Object>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: ListView(shrinkWrap: true, children: [
          ListTile(
            leading: const Icon(Icons.upload_file),
            title: const Text('Upload a new file'),
            onTap: () => Navigator.pop(ctx, 'upload'),
          ),
          if (files.isNotEmpty) const Divider(),
          for (final f in files)
            ListTile(
              leading: Icon(_attached.any((a) => a.id == f.id) ? Icons.check_box : Icons.check_box_outline_blank),
              title: Text(f.filename, maxLines: 1, overflow: TextOverflow.ellipsis),
              onTap: () => Navigator.pop(ctx, f),
            ),
        ]),
      ),
    );
    if (choice is FileItem) {
      setState(() {
        if (!_attached.any((a) => a.id == choice.id)) {
          if (_attached.length < 10) _attached.add(choice);
        } else {
          _attached.removeWhere((a) => a.id == choice.id);
        }
      });
    } else if (choice == 'upload' && mounted) {
      await _uploadAndAttach();
    }
  }

  Future<void> _uploadAndAttach() async {
    setState(() => _busy = true);
    try {
      var f = await pickAndUpload(context);
      // wait (up to ~1 min) for scanning and indexing so the first question can use it
      for (var i = 0; f != null && f.pending && i < 30; i++) {
        await Future<void>.delayed(const Duration(seconds: 2));
        f = await Api.instance.getFile(f.id);
      }
      if (f == null || !mounted) return;
      final done = f;
      if (done.ready) {
        setState(() => _attached.add(done));
      } else {
        _toast(done.error ?? 'Still processing. Attach it from Files when it is ready.');
      }
    } on ApiException catch (e) {
      _toast(e.message);
    } catch (_) {
      _toast('Upload failed. Check your connection and try again.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _toast(String msg) {
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
  }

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
      await for (final e in Api.instance
          .chat(text, conversationId: _conversationId, fileIds: [for (final f in _attached) f.id])) {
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
            _attached.clear();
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
      if (_attached.isNotEmpty)
        SizedBox(
          height: 44,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12),
            children: [
              for (final f in _attached)
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: InputChip(
                    avatar: const Icon(Icons.description_outlined, size: 16),
                    label: Text(f.filename, overflow: TextOverflow.ellipsis),
                    onDeleted: _busy ? null : () => setState(() => _attached.remove(f)),
                  ),
                ),
            ],
          ),
        ),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
        child: Row(children: [
          IconButton(
            tooltip: 'Attach files',
            onPressed: _busy ? null : _attach,
            icon: const Icon(Icons.attach_file),
          ),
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
