import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../api.dart';

/// Opens the system picker and uploads the chosen file. Returns null if the user cancelled.
Future<FileItem?> pickAndUpload(BuildContext context) async {
  final picked = await FilePicker.platform.pickFiles(
    type: FileType.custom,
    allowedExtensions: uploadExtensions,
    withData: false,
  );
  final f = picked?.files.single;
  if (f == null) return null;
  if (f.path == null && f.bytes == null) {
    throw ApiException(0, 'unreadable', 'Could not read that file');
  }
  return Api.instance.uploadFile(f.name, path: f.path, bytes: f.bytes);
}

class FilesScreen extends StatefulWidget {
  const FilesScreen({super.key});

  @override
  State<FilesScreen> createState() => _FilesScreenState();
}

class _FilesScreenState extends State<FilesScreen> {
  List<FileItem> _files = [];
  String? _error;
  bool _uploading = false;
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final files = await Api.instance.listFiles();
      if (!mounted) return;
      setState(() {
        _files = files;
        _error = null;
      });
      // keep refreshing while anything is still being scanned or indexed
      _poll?.cancel();
      if (files.any((f) => f.pending)) _poll = Timer(const Duration(seconds: 3), _load);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Could not load files');
    }
  }

  Future<void> _upload() async {
    setState(() => _uploading = true);
    try {
      final f = await pickAndUpload(context);
      if (f != null) await _load();
    } on ApiException catch (e) {
      _toast(e.message);
    } catch (_) {
      _toast('Upload failed. Check your connection and try again.');
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _delete(FileItem f) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete file?'),
        content: Text('${f.filename} and its search index will be removed.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Delete')),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await Api.instance.deleteFile(f.id);
      await _load();
    } on ApiException catch (e) {
      _toast(e.message);
    }
  }

  void _toast(String msg) {
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: const Text('Files')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _uploading ? null : _upload,
        icon: _uploading
            ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
            : const Icon(Icons.upload_file),
        label: Text(_uploading ? 'Uploading…' : 'Upload'),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _error != null
            ? ListView(children: [Padding(padding: const EdgeInsets.all(24), child: Text(_error!))])
            : _files.isEmpty
                ? ListView(children: const [
                    Padding(
                      padding: EdgeInsets.all(32),
                      child: Text(
                        'Upload PDFs, Word, Excel, PowerPoint, CSV or text files, then ask questions about them in Chat. '
                        'Answers cite the page or sheet they came from.',
                        textAlign: TextAlign.center,
                      ),
                    ),
                  ])
                : ListView.separated(
                    padding: const EdgeInsets.only(bottom: 96),
                    itemCount: _files.length,
                    separatorBuilder: (_, __) => const Divider(height: 1),
                    itemBuilder: (_, i) {
                      final f = _files[i];
                      final color = f.ready
                          ? Colors.green.shade700
                          : f.pending
                              ? scheme.primary
                              : scheme.error;
                      return ListTile(
                        leading: const Icon(Icons.description_outlined),
                        title: Text(f.filename, maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(f.error ?? '${formatBytes(f.sizeBytes)} · ${f.status}',
                            style: TextStyle(color: f.error != null ? scheme.error : null)),
                        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                          if (f.pending)
                            const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                          else
                            Icon(f.ready ? Icons.check_circle : Icons.error_outline, color: color, size: 20),
                          IconButton(
                            tooltip: 'Delete',
                            icon: const Icon(Icons.delete_outline),
                            onPressed: () => _delete(f),
                          ),
                        ]),
                      );
                    },
                  ),
      ),
    );
  }
}
