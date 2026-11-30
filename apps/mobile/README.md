# SYNQRA mobile (Flutter)

Android and iOS client on the same `/v1` API as the web app: sign-in, streaming chat with routing and cost,
conversation history, research and agent runs with **approvals from your phone**, and credit usage.

```bash
cd apps/mobile
flutter create . --project-name synqra --org ai.synqra --platforms android,ios   # first time: generates platform folders
flutter pub get
flutter run --dart-define=API_URL=http://10.0.2.2:8000     # Android emulator → local API
```

Release builds take `--dart-define=API_URL=https://api.<your-domain>`. Tokens are stored with
`flutter_secure_storage` (Keychain / Android Keystore). File upload on mobile is planned next.
