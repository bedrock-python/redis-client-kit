# Changelog

## [0.6.0](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.5.0...redis-client-kit-v0.6.0) (2026-12-29)


### Features

* support Python 3.15 ([#79](https://github.com/bedrock-python/redis-client-kit/issues/79)) ([a9f3c12](https://github.com/bedrock-python/redis-client-kit/commit/a9f3c120cd36313eca76fbf34ad1d96aa5261541))

## [0.5.0](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.4.0...redis-client-kit-v0.5.0) (2026-12-24)


### Features

* wait for a free connection when the pool is exhausted ([#74](https://github.com/bedrock-python/redis-client-kit/issues/74)) ([5dc06ff](https://github.com/bedrock-python/redis-client-kit/commit/5dc06ff09c4e775f3a156f564904db806139ee45))


### Bug Fixes

* accept PEM bundles and RSA or EC private keys ([#75](https://github.com/bedrock-python/redis-client-kit/issues/75)) ([5bfb246](https://github.com/bedrock-python/redis-client-kit/commit/5bfb246ceb6adeee3c6a802de3b4e3b539e001c5))
* count a cancelled or interrupted command as an error ([#77](https://github.com/bedrock-python/redis-client-kit/issues/77)) ([3700940](https://github.com/bedrock-python/redis-client-kit/commit/3700940b8899ec2edfaaa269edc70e5b5e99c604))
* let client() work on an instrumented client ([#76](https://github.com/bedrock-python/redis-client-kit/issues/76)) ([1b4d5ca](https://github.com/bedrock-python/redis-client-kit/commit/1b4d5ca85c3dfb031054c65d54bf4e99687dbb76))

## [0.4.0](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.3.0...redis-client-kit-v0.4.0) (2026-10-09)


### ⚠ BREAKING CHANGES

* a hand-written connection object now needs a username attribute (None for the default user); without it the factories raise AttributeError.

### Features

* log in as a Redis ACL user with connection.username ([#49](https://github.com/bedrock-python/redis-client-kit/issues/49)) ([53b09e5](https://github.com/bedrock-python/redis-client-kit/commit/53b09e5132fb8bdcfdd1beadfda5a581c22dd02b))

## [0.3.0](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.2.0...redis-client-kit-v0.3.0) (2026-09-15)


### Features

* ship PrometheusRedisMetricsProvider and a cached get_redis_metrics ([fbe8feb](https://github.com/bedrock-python/redis-client-kit/commit/fbe8feba0b3041d6af4744482419156e7b1ca8e7))

## [0.2.0](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.1.5...redis-client-kit-v0.2.0) (2026-09-07)


### Features

* add an opt-in write probe to the health checks ([#32](https://github.com/bedrock-python/redis-client-kit/issues/32)) ([aabafd1](https://github.com/bedrock-python/redis-client-kit/commit/aabafd1922e3e0cf1b525570f98cdf0f71a2856e))

## [0.1.5](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.1.4...redis-client-kit-v0.1.5) (2026-09-07)


### Bug Fixes

* hand redis.asyncio.Redis the async Retry, not the sync one ([#29](https://github.com/bedrock-python/redis-client-kit/issues/29)) ([e8ee302](https://github.com/bedrock-python/redis-client-kit/commit/e8ee3024b8e402cdb80c531b9284d513111116ea))

## [0.1.4](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.1.3...redis-client-kit-v0.1.4) (2026-09-07)


### Bug Fixes

* hand redis-py a zero-retry Retry when retries are disabled ([#27](https://github.com/bedrock-python/redis-client-kit/issues/27)) ([02d4f55](https://github.com/bedrock-python/redis-client-kit/commit/02d4f5590b6bcdc26d8d13c81cfc80bfd3551f1a))

## [0.1.3](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.1.2...redis-client-kit-v0.1.3) (2026-09-06)


### Bug Fixes

* fail startup on an unreachable Redis, and count translated errors as errors ([#23](https://github.com/bedrock-python/redis-client-kit/issues/23)) ([38187bb](https://github.com/bedrock-python/redis-client-kit/commit/38187bb202f14e8f893e7597926f0cb3cb750b80))

## [0.1.2](https://github.com/bedrock-python/redis-client-kit/compare/redis-client-kit-v0.1.1...redis-client-kit-v0.1.2) (2026-09-05)


### Bug Fixes

* update publish workflow, release-please version search, gitignore ([#5](https://github.com/bedrock-python/redis-client-kit/issues/5)) ([9f82f2b](https://github.com/bedrock-python/redis-client-kit/commit/9f82f2b8cec5d6f32a9184337ddfc3ef3b68b7d3))

## 0.1.1 (2026-05-13)


### Bug Fixes

* correct Python version requirement to 3.10+ ([2764531](https://github.com/bedrock-python/redis-client-kit/commit/2764531eea98083dcd194a3721dbca524a5f926a))

## 0.1.0 (2026-05-13)


### Features

* initial redis-client-kit library ([7f2eda5](https://github.com/bedrock-python/redis-client-kit/commit/7f2eda5350c3bb5ae460f2312508daf216c49adf))

## Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
