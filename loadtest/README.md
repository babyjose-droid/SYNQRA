# Load testing

Goal (blueprint §15): "load test at forecast peak; graceful provider throttling; queue DLQ and retry policy verified".

1. Deploy to **staging** with only the mock provider enabled (`enabled: false` for real models in `config/models.yaml`,
   or a staging copy of it) so the test measures SYNQRA's own capacity at zero model cost.
2. Raise the sign-up/rate limits for the test (`RATE_LIMIT_PER_MINUTE`) or the test will (correctly) be throttled.
3. Install [k6](https://k6.io) and run, increasing `VUS` until a threshold fails:
   ```bash
   k6 run -e API=https://api.staging.synqra.ai -e VUS=50 -e DURATION=10m loadtest/chat.js
   ```
4. Watch the CloudWatch dashboard `synqra-staging` (latency, errors, DB CPU/connections, queue age) and record the
   peak VUs that stay within thresholds. Size `api_desired_count`, autoscaling and `db_instance_class` from that.
5. Provider throttling: set the mock model to fail (or point one provider at a bad key in staging) and confirm the
   router falls back and the `provider-circuit-open` alarm fires; it clears after the 30 s cool-down.
6. DLQ: send a malformed job to the queue and confirm it lands in the DLQ after retries and the `jobs-dlq` alarm fires.

