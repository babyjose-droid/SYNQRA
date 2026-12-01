import 'dart:async';
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

const apiUrl = String.fromEnvironment('API_URL', defaultValue: 'http://10.0.2.2:8000');

class ApiException implements Exception {
  ApiException(this.status, this.code, this.message);
  final int status;
  final String code;
  final String message;
  @override
  String toString() => message;
}

/// Server-Sent Event from /v1/chat/completions.
class ChatEvent {
  ChatEvent(this.type, this.data);
  final String type;
  final Map<String, dynamic> data;
}

class Api {
  Api._();
  static final Api instance = Api._();

  final _storage = const FlutterSecureStorage();
  final http.Client _client = http.Client();
  String? _token;
  String? workspaceId;

  bool get signedIn => _token != null;

  Future<void> load() async {
    _token = await _storage.read(key: 'token');
    workspaceId = await _storage.read(key: 'workspace');
  }

  Future<void> _save(Map<String, dynamic> res) async {
    _token = res['access_token'] as String;
    workspaceId = res['workspace_id'] as String;
    await _storage.write(key: 'token', value: _token);
    await _storage.write(key: 'workspace', value: workspaceId);
  }

  Future<void> logout() async {
    _token = null;
    workspaceId = null;
    await _storage.deleteAll();
  }

  Map<String, String> _headers() => {
        'Content-Type': 'application/json',
        if (_token != null) 'Authorization': 'Bearer $_token',
        if (workspaceId != null) 'X-Workspace-Id': workspaceId!,
      };

  dynamic _decode(http.Response r) {
    final body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    if (r.statusCode >= 400) {
      final err = (body is Map && body['error'] is Map) ? body['error'] as Map : const {};
      throw ApiException(r.statusCode, '${err['code'] ?? 'error'}', '${err['message'] ?? 'Request failed'}');
    }
    return body;
  }

  Future<dynamic> get(String path) async =>
      _decode(await _client.get(Uri.parse('$apiUrl$path'), headers: _headers()));

  Future<dynamic> post(String path, [Map<String, dynamic>? body]) async => _decode(await _client.post(
        Uri.parse('$apiUrl$path'),
        headers: _headers(),
        body: body == null ? null : jsonEncode(body),
      ));

  Future<void> login(String email, String password) async =>
      _save(await post('/v1/auth/login', {'email': email, 'password': password}) as Map<String, dynamic>);

  Future<void> signup(String name, String email, String password) async => _save(await post(
        '/v1/auth/signup',
        {'display_name': name, 'email': email, 'password': password},
      ) as Map<String, dynamic>);

  /// Streams chat events: route, citations, token, usage, done, error.
  Stream<ChatEvent> chat(String message, {String? conversationId}) async* {
    final req = http.Request('POST', Uri.parse('$apiUrl/v1/chat/completions'))
      ..headers.addAll(_headers())
      ..body = jsonEncode({'message': message, if (conversationId != null) 'conversation_id': conversationId});
    final res = await _client.send(req);
    if (res.statusCode >= 400) {
      _decode(await http.Response.fromStream(res));
    }
    var buffer = '';
    await for (final chunk in res.stream.transform(utf8.decoder)) {
      buffer += chunk;
      int idx;
      while ((idx = buffer.indexOf('\n\n')) >= 0) {
        final block = buffer.substring(0, idx);
        buffer = buffer.substring(idx + 2);
        var type = 'message';
        var data = '';
        for (final line in block.split('\n')) {
          if (line.startsWith('event:')) type = line.substring(6).trim();
          if (line.startsWith('data:')) data += line.substring(5).trim();
        }
        if (data.isNotEmpty) yield ChatEvent(type, jsonDecode(data) as Map<String, dynamic>);
      }
    }
  }
}

String formatCredits(num n) {
  final s = n.round().toString();
  if (s.length <= 3) return s;
  // Indian digit grouping: 12,34,567
  final last3 = s.substring(s.length - 3);
  var rest = s.substring(0, s.length - 3);
  final parts = <String>[];
  while (rest.length > 2) {
    parts.insert(0, rest.substring(rest.length - 2));
    rest = rest.substring(0, rest.length - 2);
  }
  if (rest.isNotEmpty) parts.insert(0, rest);
  return '${parts.join(',')},$last3';
}
