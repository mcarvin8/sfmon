# Changelog

## [7.1.0](https://github.com/mcarvin8/sfmon/compare/v7.0.2...v7.1.0) (2026-12-28)


### Features

* guard against high-cardinality labels in tests and at runtime ([#147](https://github.com/mcarvin8/sfmon/issues/147)) ([8c886fc](https://github.com/mcarvin8/sfmon/commit/8c886fcc95ca0541246b895e2d9050ebbb63923e))


### Bug Fixes

* make three dashboard filters work in every org and year ([#145](https://github.com/mcarvin8/sfmon/issues/145)) ([c6c6002](https://github.com/mcarvin8/sfmon/commit/c6c6002a183b83f7516838ee5f06e6135057f02f))

## [7.0.2](https://github.com/mcarvin8/sfmon/compare/v7.0.1...v7.0.2) (2026-12-28)


### Bug Fixes

* list the org's own page apps in the page app variable ([#142](https://github.com/mcarvin8/sfmon/issues/142)) ([c477874](https://github.com/mcarvin8/sfmon/commit/c4778741f02694afbcb32c85d704c74ee6a900b7))

## [7.0.1](https://github.com/mcarvin8/sfmon/compare/v7.0.0...v7.0.1) (2026-12-28)


### Bug Fixes

* link dashboard records to the org they came from ([#140](https://github.com/mcarvin8/sfmon/issues/140)) ([64b0465](https://github.com/mcarvin8/sfmon/commit/64b0465aa77e28698efeed3cb3510765368721c2))

## [7.0.0](https://github.com/mcarvin8/sfmon/compare/v6.1.0...v7.0.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* keep values, IDs and timestamps out of metric labels ([#138](https://github.com/mcarvin8/sfmon/issues/138))

### Bug Fixes

* keep values, IDs and timestamps out of metric labels ([#138](https://github.com/mcarvin8/sfmon/issues/138)) ([2af01a9](https://github.com/mcarvin8/sfmon/commit/2af01a97a015c79951e52f3cade4d3b9e1407397))

## [6.1.0](https://github.com/mcarvin8/sfmon/compare/v6.0.0...v6.1.0) (2026-12-28)


### Features

* open the key dashboard rows by default ([#137](https://github.com/mcarvin8/sfmon/issues/137)) ([1ef8266](https://github.com/mcarvin8/sfmon/commit/1ef82660c82006fd91a1a7992d16bf57952b921a))


### Bug Fixes

* explain an empty Async Apex Execution Summary ([#136](https://github.com/mcarvin8/sfmon/issues/136)) ([9e6a036](https://github.com/mcarvin8/sfmon/commit/9e6a03660b31ab99ade8b8a62e8489c8833a5d18))
* pin the GitHub Action's sfmon to its release ([#134](https://github.com/mcarvin8/sfmon/issues/134)) ([65bffa7](https://github.com/mcarvin8/sfmon/commit/65bffa7fcf239edb8b2e8a81686fa4432715bdb7))

## [6.0.0](https://github.com/mcarvin8/sfmon/compare/v5.0.0...v6.0.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* sfmon_org_limit_usage_percent no longer has the limit_utilized and max_limit labels. Query sfmon_org_limit_used and sfmon_org_limit_max instead. See docs/METRICS_MIGRATION.md.

### Bug Fixes

* export org limit used and max as gauges, not labels ([#132](https://github.com/mcarvin8/sfmon/issues/132)) ([cb6307f](https://github.com/mcarvin8/sfmon/commit/cb6307f8aa1f7337e9bb721984b603ed796b48dc))

## [5.0.0](https://github.com/mcarvin8/sfmon/compare/v4.5.1...v5.0.0) (2026-12-24)


### ⚠ BREAKING CHANGES

* OTLP push for metrics and logs is removed, and with it the OpenTelemetry dependencies. OTEL_EXPORTER_OTLP_ENDPOINT is ignored. Scrape /metrics (an OpenTelemetry Collector's Prometheus receiver can do this) and collect logs from stdout instead.

### Bug Fixes

* serve metrics with prometheus_client and drop OTLP push ([#128](https://github.com/mcarvin8/sfmon/issues/128)) ([7acf105](https://github.com/mcarvin8/sfmon/commit/7acf1057078c90b00ba557b3d38628e48cc47194))

## [4.5.1](https://github.com/mcarvin8/sfmon/compare/v4.5.0...v4.5.1) (2026-12-23)


### Bug Fixes

* include Salesforce's reason when a login is refused ([#125](https://github.com/mcarvin8/sfmon/issues/125)) ([916c373](https://github.com/mcarvin8/sfmon/commit/916c3738c7a70fd96297e69a3ce00c2d36a33f01))

## [4.5.0](https://github.com/mcarvin8/sfmon/compare/v4.4.1...v4.5.0) (2026-12-21)


### Features

* add an org variable to the Grafana dashboards ([#122](https://github.com/mcarvin8/sfmon/issues/122)) ([42b4ab2](https://github.com/mcarvin8/sfmon/commit/42b4ab26fd9c7f864414e426a6afef57a38a7a35))

## [4.4.1](https://github.com/mcarvin8/sfmon/compare/v4.4.0...v4.4.1) (2026-12-21)


### Bug Fixes

* don't log an error when there is no ApexExecution event log ([#117](https://github.com/mcarvin8/sfmon/issues/117)) ([39fe2f8](https://github.com/mcarvin8/sfmon/commit/39fe2f8450931b9547f2e9cce449f6a8320e507a))

## [4.4.0](https://github.com/mcarvin8/sfmon/compare/v4.3.1...v4.4.0) (2026-12-21)


### Features

* export per-org login metrics ([#113](https://github.com/mcarvin8/sfmon/issues/113)) ([87fce4e](https://github.com/mcarvin8/sfmon/commit/87fce4e31e22614f9747bc41a5b2acae365f8013))


### Bug Fixes

* keep the Job Duration (10 Slowest) lines unbroken ([#110](https://github.com/mcarvin8/sfmon/issues/110)) ([d179771](https://github.com/mcarvin8/sfmon/commit/d1797711255a908732b92b795bbcbb077c583548))
* re-authenticate when the limits request hits an expired session ([#115](https://github.com/mcarvin8/sfmon/issues/115)) ([cadc63c](https://github.com/mcarvin8/sfmon/commit/cadc63cafef9f0d35768cde02e2bf3a1a028a50c))
* retry orgs that fail to log in at startup ([#112](https://github.com/mcarvin8/sfmon/issues/112)) ([b11acac](https://github.com/mcarvin8/sfmon/commit/b11acac956ef808c8995c0dbd0eec9e92a3e1e12))

## [4.3.1](https://github.com/mcarvin8/sfmon/compare/v4.3.0...v4.3.1) (2026-12-19)


### Bug Fixes

* keep the Health Check trend one line when the grade changes ([#106](https://github.com/mcarvin8/sfmon/issues/106)) ([76668f8](https://github.com/mcarvin8/sfmon/commit/76668f8197f2bbc9b88cd42b192d569f2dbdd809))

## [4.3.0](https://github.com/mcarvin8/sfmon/compare/v4.2.2...v4.3.0) (2026-12-19)


### Features

* show every sfmon metric on the Grafana dashboards ([#104](https://github.com/mcarvin8/sfmon/issues/104)) ([6412758](https://github.com/mcarvin8/sfmon/commit/64127585b8a00c01349a0218e3682d67b2354e71))


### Bug Fixes

* let the Health Check trend panel draw on ranges shorter than a few days ([#101](https://github.com/mcarvin8/sfmon/issues/101)) ([2903ba4](https://github.com/mcarvin8/sfmon/commit/2903ba44fdcc7c5abaa2931e742704cab26529e0))
* stop dropping scheduled runs that wait for a free worker ([#105](https://github.com/mcarvin8/sfmon/issues/105)) ([a924095](https://github.com/mcarvin8/sfmon/commit/a9240955aa029b2de57c59d7eb8e517d972db594))

## [4.2.2](https://github.com/mcarvin8/sfmon/compare/v4.2.1...v4.2.2) (2026-12-18)


### Bug Fixes

* count every deployment and validation instead of one per deployer and status ([#99](https://github.com/mcarvin8/sfmon/issues/99)) ([fefaa25](https://github.com/mcarvin8/sfmon/commit/fefaa251ea21f1131d70cda1b8cfc3cbf6d41582))

## [4.2.1](https://github.com/mcarvin8/sfmon/compare/v4.2.0...v4.2.1) (2026-12-18)


### Bug Fixes

* don't fail Apex exception and report export jobs when an org has no event log ([#94](https://github.com/mcarvin8/sfmon/issues/94)) ([90bac9b](https://github.com/mcarvin8/sfmon/commit/90bac9b491dac1b5a8370f4a33abcfeed2b02216))
* let the Grafana dashboards use any Prometheus data source ([#98](https://github.com/mcarvin8/sfmon/issues/98)) ([3682a2b](https://github.com/mcarvin8/sfmon/commit/3682a2b09be50c2f0b4c1fd2772f78806b8aae4c))

## [4.2.0](https://github.com/mcarvin8/sfmon/compare/v4.1.0...v4.2.0) (2026-12-18)


### Features

* serve the metrics endpoint over TLS, with optional mTLS ([#93](https://github.com/mcarvin8/sfmon/issues/93)) ([516f9ad](https://github.com/mcarvin8/sfmon/commit/516f9adcb9e1cf03dac4804a0ae9b24bc4174ed6))
* support the Salesforce JWT bearer flow for org login ([#91](https://github.com/mcarvin8/sfmon/issues/91)) ([dcd163b](https://github.com/mcarvin8/sfmon/commit/dcd163b0f0d8ddae885a0348c73e0a10854ad6a3))

## [4.1.0](https://github.com/mcarvin8/sfmon/compare/v4.0.0...v4.1.0) (2026-11-03)


### Features

* add config-defined custom SOQL metrics ([#84](https://github.com/mcarvin8/sfmon/issues/84)) ([38456c2](https://github.com/mcarvin8/sfmon/commit/38456c2f2c1bddb6c985681e0f1217df5de6100d))


### Bug Fixes

* apply each job's gauge updates atomically ([#86](https://github.com/mcarvin8/sfmon/issues/86)) ([86e4c09](https://github.com/mcarvin8/sfmon/commit/86e4c0940f25fd84ae03986f6bd8de4847a1aa12))

## [4.0.0](https://github.com/mcarvin8/sfmon/compare/v3.17.0...v4.0.0) (2026-11-03)


### ⚠ BREAKING CHANGES

* every metric name changes, and labels ApexClassId, profileId, profileName, Page_name and the EPT labels are renamed. Update dashboards and alerts using docs/METRICS_MIGRATION.md, or load prometheus/sfmon-v3-compat.rules.yml to keep v3 queries working.

### Features

* rename all metrics to an sfmon_ prefix with snake_case labels ([#81](https://github.com/mcarvin8/sfmon/issues/81)) ([9038fd8](https://github.com/mcarvin8/sfmon/commit/9038fd8382314866d2725e10a71185345d027741))

## [3.17.0](https://github.com/mcarvin8/sfmon/compare/v3.16.4...v3.17.0) (2026-11-03)


### Features

* add sfmon_job_* self-monitoring metrics ([#80](https://github.com/mcarvin8/sfmon/issues/80)) ([2024a80](https://github.com/mcarvin8/sfmon/commit/2024a80ccecd788add82f9765b20f1acc9f43356))


### Bug Fixes

* **deps:** bound dependency versions ([#79](https://github.com/mcarvin8/sfmon/issues/79)) ([809bfed](https://github.com/mcarvin8/sfmon/commit/809bfedb4aa83e0e80147741e3f2d095af793690))
* **pyproject:** use SPDX license expression ([#76](https://github.com/mcarvin8/sfmon/issues/76)) ([8df7826](https://github.com/mcarvin8/sfmon/commit/8df782682cf9734933c98258899275a23634302f))
* re-authenticate expired Salesforce sessions ([#78](https://github.com/mcarvin8/sfmon/issues/78)) ([62b86b6](https://github.com/mcarvin8/sfmon/commit/62b86b66927bf91d0a6001a37e8d1458de1e489b))

## [3.16.4](https://github.com/mcarvin8/sfmon/compare/v3.16.3...v3.16.4) (2026-11-03)


### Bug Fixes

* **pyproject:** add more python classifiers ([2cbbbe6](https://github.com/mcarvin8/sfmon/commit/2cbbbe61dcdbc465c51fdd3749ca895bbd90c331))

## [3.16.3](https://github.com/mcarvin8/sfmon/compare/v3.16.2...v3.16.3) (2026-10-05)


### Bug Fixes

* use docker token for docker publish ([9a6b46c](https://github.com/mcarvin8/sfmon/commit/9a6b46cc0d8a89ddc630488e30ebf3dfe30e21a2))

## [3.16.2](https://github.com/mcarvin8/sfmon/compare/v3.16.1...v3.16.2) (2026-10-05)


### Bug Fixes

* normalize Salesforce instance URLs ([7f616e6](https://github.com/mcarvin8/sfmon/commit/7f616e6a4fce032bcd42e3452c593928b23ef4b6))

## [3.16.1](https://github.com/mcarvin8/sfmon/compare/v3.16.0...v3.16.1) (2026-10-05)


### Bug Fixes

* add https prefix to requests ([3294409](https://github.com/mcarvin8/sfmon/commit/3294409b4ef54bc8cd7bbfb895a62132cb3c741c))

## [3.16.0](https://github.com/mcarvin8/sfmon/compare/v3.15.0...v3.16.0) (2026-08-27)


### Features

* add GitHub Action wrapper for one-shot job runs ([#69](https://github.com/mcarvin8/sfmon/issues/69)) ([4dd7c4e](https://github.com/mcarvin8/sfmon/commit/4dd7c4ea2042ee16d6aca011cc5f52b4fcff96f4))

## [3.15.0](https://github.com/mcarvin8/sfmon/compare/v3.14.1...v3.15.0) (2026-08-14)


### Features

* add generic Slack alerting layer, wire into limits monitoring ([#64](https://github.com/mcarvin8/sfmon/issues/64)) ([a9e264a](https://github.com/mcarvin8/sfmon/commit/a9e264a99081851fa91efa4b43889686173f89c8))
* add Slack alerting for active Salesforce Trust incidents ([#66](https://github.com/mcarvin8/sfmon/issues/66)) ([1a7e461](https://github.com/mcarvin8/sfmon/commit/1a7e461f9260ad0c5bad33ea033a9e7fff491cab))
* add Slack alerting for Apex Flex Queue depth ([#68](https://github.com/mcarvin8/sfmon/issues/68)) ([c397404](https://github.com/mcarvin8/sfmon/commit/c397404caf40067f754c1341e0ba2159c57e3256))
* add Slack alerting for license usage and Apex character limit ([#67](https://github.com/mcarvin8/sfmon/issues/67)) ([776d79b](https://github.com/mcarvin8/sfmon/commit/776d79b0ae9daab406ced0196e1a0875adaceda4))

## [3.14.1](https://github.com/mcarvin8/sfmon/compare/v3.14.0...v3.14.1) (2026-08-13)


### Bug Fixes

* add 18 missing Salesforce limit descriptions ([81db17d](https://github.com/mcarvin8/sfmon/commit/81db17db3fe70989d0d68d9a225b012bd5ac29ff))

## [3.14.0](https://github.com/mcarvin8/sfmon/compare/v3.13.0...v3.14.0) (2026-08-12)


### Features

* add --once/--job one-shot CLI mode ([#62](https://github.com/mcarvin8/sfmon/issues/62)) ([82bc86e](https://github.com/mcarvin8/sfmon/commit/82bc86e18d1a563679f9fa7e99b5d208adf03c66))
* add AWS Secrets Manager backend for SALESFORCE_AUTH_URL ([#60](https://github.com/mcarvin8/sfmon/issues/60)) ([bb18b62](https://github.com/mcarvin8/sfmon/commit/bb18b6226f0ef30ef5603dffe39205e6cbf0254a))

## [3.13.0](https://github.com/mcarvin8/sfmon/compare/v3.12.0...v3.13.0) (2026-08-12)


### Features

* publish sfmon as a PyPI package alongside the Docker image ([#58](https://github.com/mcarvin8/sfmon/issues/58)) ([f3290a1](https://github.com/mcarvin8/sfmon/commit/f3290a19dd4b8f687b7d2372234a3cae5e2c2d25))

## [3.12.0](https://github.com/mcarvin8/sfmon/compare/v3.11.1...v3.12.0) (2026-08-12)


### Features

* move metrics to OpenTelemetry SDK, add optional OTLP push for metrics and logs ([#56](https://github.com/mcarvin8/sfmon/issues/56)) ([0744dde](https://github.com/mcarvin8/sfmon/commit/0744dde8f4c8fd4b576131ef5f7f4fb40cf4be8e))

## [3.11.1](https://github.com/mcarvin8/sfmon/compare/v3.11.0...v3.11.1) (2026-08-07)


### Bug Fixes

* split event-shaped audit metrics into aggregate gauges + structured logs ([#54](https://github.com/mcarvin8/sfmon/issues/54)) ([3ac06af](https://github.com/mcarvin8/sfmon/commit/3ac06afca8478b1b93154e2eba0d072724bbe664))

## [3.11.0](https://github.com/mcarvin8/sfmon/compare/v3.10.3...v3.11.0) (2026-08-06)


### Features

* fleet mode for monitoring multiple Salesforce orgs from one container ([#52](https://github.com/mcarvin8/sfmon/issues/52)) ([a6c013f](https://github.com/mcarvin8/sfmon/commit/a6c013f98ef5b47db6e65a0520fc74c233cd8255))

## [3.10.3](https://github.com/mcarvin8/sfmon/compare/v3.10.2...v3.10.3) (2026-08-06)


### Bug Fixes

* switch Docker base to python:3.11-slim + add CI build check ([#50](https://github.com/mcarvin8/sfmon/issues/50)) ([35f5a20](https://github.com/mcarvin8/sfmon/commit/35f5a203a975a1f90af9ff23eba9136cd3fdf7df))

## [3.10.2](https://github.com/mcarvin8/sfmon/compare/v3.10.1...v3.10.2) (2026-08-06)


### Bug Fixes

* replace sf CLI auth with direct OAuth2 refresh token flow ([#48](https://github.com/mcarvin8/sfmon/issues/48)) ([cb5829e](https://github.com/mcarvin8/sfmon/commit/cb5829ec16754cab9ac0739edc1aa8c0fc84c6a0))

## [3.10.1](https://github.com/mcarvin8/sfmon/compare/v3.10.0...v3.10.1) (2026-05-28)


### Bug Fixes

* only expose non-test Apex classes in used-limits gauge ([#42](https://github.com/mcarvin8/sfmon/issues/42)) ([f58e974](https://github.com/mcarvin8/sfmon/commit/f58e974f7802cf8d4c7ef70e08ff498e8c9d379e))

## [3.10.0](https://github.com/mcarvin8/sfmon/compare/v3.9.0...v3.10.0) (2026-05-27)


### Features

* **config:** add preset support for ops, audit, and tech-debt and set always-on monitoring functions ([#38](https://github.com/mcarvin8/sfmon/issues/38)) ([1418052](https://github.com/mcarvin8/sfmon/commit/14180526fef26f9899bf1077f6dd2be7b65fd762))

## [3.9.0](https://github.com/mcarvin8/sfmon/compare/v3.8.0...v3.9.0) (2026-05-27)


### Features

* **gauges:** replace Prometheus Gauge with OrgAwareGauge for automatic org labeling ([#35](https://github.com/mcarvin8/sfmon/issues/35)) ([c648cbd](https://github.com/mcarvin8/sfmon/commit/c648cbd2fb80b7eebfa43b3b981051298a876fae))

## [3.8.0](https://github.com/mcarvin8/sfmon/compare/v3.7.3...v3.8.0) (2026-05-27)


### Features

* add per-Apex PMD violations gauge with start lines ([#33](https://github.com/mcarvin8/sfmon/issues/33)) ([175fbb3](https://github.com/mcarvin8/sfmon/commit/175fbb33e043d00f8124d0dd57b19587e826bcca))

## [3.7.3](https://github.com/mcarvin8/sfmon/compare/v3.7.2...v3.7.3) (2026-05-26)


### Bug Fixes

* **docker:** add open container labels ([cdc6a4b](https://github.com/mcarvin8/sfmon/commit/cdc6a4b3425fdaa0bdae108eaa942d31d3ce88a2))

## [3.7.2](https://github.com/mcarvin8/sfmon/compare/v3.7.1...v3.7.2) (2026-03-26)


### Bug Fixes

* **incidents:** only clear incidents after a good request is made ([801dbbc](https://github.com/mcarvin8/sfmon/commit/801dbbcc51419a8eda37678eef7f577978d315d8))

## [3.7.1](https://github.com/mcarvin8/sfmon/compare/v3.7.0...v3.7.1) (2026-03-26)


### Bug Fixes

* update base image to 24.04 ([ce09b42](https://github.com/mcarvin8/sfmon/commit/ce09b42670f887ffda7f5d674498b6f947f7eb37))

## [3.7.0](https://github.com/mcarvin8/sfmon/compare/v3.6.0...v3.7.0) (2026-03-25)


### Features

* **tech-debt:** optional PMD/minimal-perm metrics, report CI workflow, config opt-in ([0bcb173](https://github.com/mcarvin8/sfmon/commit/0bcb173865e5e9d1ef191cf63ef1d12982f95430))

## [3.6.0](https://github.com/mcarvin8/sfmon/compare/v3.5.0...v3.6.0) (2026-03-24)


### Features

* add monitoring for bulk api 2.0 usage ([472fc36](https://github.com/mcarvin8/sfmon/commit/472fc366f9106864719f4112cb7d7fd42c18eebc))

## [3.5.0](https://github.com/mcarvin8/sfmon/compare/v3.4.0...v3.5.0) (2026-03-16)


### Features

* **docker:** allow docker to run as non-root user in a non-writable root filesystem ([fea31b1](https://github.com/mcarvin8/sfmon/commit/fea31b18fd045feac6fa08656417d0b703abefa7))

## [3.4.0](https://github.com/mcarvin8/sfmon/compare/v3.3.2...v3.4.0) (2026-03-13)


### Features

* **connection:** pass URL via stdin on ubuntu to allow to avoid writing to file-system in a secure container ([0a257a5](https://github.com/mcarvin8/sfmon/commit/0a257a5f6e98e3ab9eaa21751ed23a897a63f1d6))

## [3.3.2](https://github.com/mcarvin8/sfmon/compare/v3.3.1...v3.3.2) (2026-03-12)


### Bug Fixes

* **docker:** modify user creation for Kubernetes compatibility ([2296c7f](https://github.com/mcarvin8/sfmon/commit/2296c7f1bcc7562365ae01122d8d22d980e2a9e2))
* **docker:** path to app after user uid update ([fcc5cb7](https://github.com/mcarvin8/sfmon/commit/fcc5cb772fbb5bb75a7f57aa2287aad89ac643d6))

## [3.3.1](https://github.com/mcarvin8/sfmon/compare/v3.3.0...v3.3.1) (2026-03-10)


### Bug Fixes

* salesforce env variable name in reauthenticate function ([83e6082](https://github.com/mcarvin8/sfmon/commit/83e608241ce29d4d3790de2adce1e44d1d1a6ef8))

## [3.3.0](https://github.com/mcarvin8/sfmon/compare/v3.2.2...v3.3.0) (2026-03-10)


### Features

* add reauthenticate function and allow query to reauthenticate when expired session ([d775819](https://github.com/mcarvin8/sfmon/commit/d775819b99d11b205f16031187e8df91a865d411))
* add start date and completed date to deploy metrics ([ec2bd35](https://github.com/mcarvin8/sfmon/commit/ec2bd359d7a776952fb5869987665265cb884fc0))
* monitor custom apex character limit and apex length without comments ([2dc9c2b](https://github.com/mcarvin8/sfmon/commit/2dc9c2b3725431847b3da897cff8ffd925725103))


### Bug Fixes

* exclude audit trail actions where user name is null ([9d5404f](https://github.com/mcarvin8/sfmon/commit/9d5404f29953e6acdd44e6de905026b849935dde))

## [3.2.2](https://github.com/mcarvin8/sfmon/compare/v3.2.1...v3.2.2) (2026-01-29)


### Bug Fixes

* **formatting:** fix f-string in user login script ([e82e1ea](https://github.com/mcarvin8/sfmon/commit/e82e1eadbfb3ba711e5b19c099a33f16bd2a8d66))

## [3.2.1](https://github.com/mcarvin8/sfmon/compare/v3.2.0...v3.2.1) (2026-01-29)


### Bug Fixes

* **connection:** validate exe path ([abac132](https://github.com/mcarvin8/sfmon/commit/abac132b08072cfe55d35e0985a5cc98be1df1a5))
* **docker:** add healthcheck on prometheus metrics port ([84bb604](https://github.com/mcarvin8/sfmon/commit/84bb604808b3890e963d3a810cd0f47c65cc2d43))
* **docker:** add no install recommends flag to apt commands ([9571573](https://github.com/mcarvin8/sfmon/commit/957157353a67c39075b234533ed6bebe5c2a5d01))
* **docker:** add non-root user to container ([28e7c21](https://github.com/mcarvin8/sfmon/commit/28e7c2187f824e0e3edd0e8c44e59c6bc1fbf8fe))
* **docker:** use specific container tag ([e870590](https://github.com/mcarvin8/sfmon/commit/e8705906bb4b1a5614a0428af84c0aeed909988b))
* **scheduler:** only run jobs initially when they are enabled ([eda6502](https://github.com/mcarvin8/sfmon/commit/eda6502ce018f89433c1f95e1248d52114bca396))

## [3.2.0](https://github.com/mcarvin8/sfmon/compare/v3.1.0...v3.2.0) (2026-01-13)


### Features

* add environment variables for customizable monitoring thresholds ([1403ddd](https://github.com/mcarvin8/sfmon/commit/1403ddd43c74356a2590c73da6083da503de6dc5))
* make config file optional - use default schedules when not provided ([b6c47f7](https://github.com/mcarvin8/sfmon/commit/b6c47f78e5fc0b3223cb9d7fdb14ec9fa30d060e))


### Bug Fixes

* optimize job schedules and add missing function ([71c8ac3](https://github.com/mcarvin8/sfmon/commit/71c8ac3740761f1e984f2fc11f2acb49b6c04c06))

## [3.1.0](https://github.com/mcarvin8/sfmon/compare/v3.0.0...v3.1.0) (2026-01-12)


### Features

* restructure codebase into packages and add audit compliance functions ([#7](https://github.com/mcarvin8/sfmon/issues/7)) ([b4b54db](https://github.com/mcarvin8/sfmon/commit/b4b54dbd2da629ac0ab9302cdef869258ac976d6))

## [3.0.0](https://github.com/mcarvin8/sfmon/compare/v2.0.2...v3.0.0) (2026-01-09)


### ⚠ BREAKING CHANGES

* Jobs must now be explicitly defined in config.json to run. Previously, all jobs ran by default unless disabled. Now, only jobs listed in the schedules section will execute.

### Features

* add scheduled apex job monitoring, refactor tech debt monitoring functions ([cf3542a](https://github.com/mcarvin8/sfmon/commit/cf3542afc93437eace36e381f5f9c024421f0b14))
* change job scheduling to opt-in configuration model ([9902b51](https://github.com/mcarvin8/sfmon/commit/9902b5198fd9a13359c2ffa54a5803c430a4b55d))

## [2.0.2](https://github.com/mcarvin8/sfmon/compare/v2.0.1...v2.0.2) (2025-12-29)


### Bug Fixes

* use temp file for connection to sf ([5445e07](https://github.com/mcarvin8/sfmon/commit/5445e076dc7deb963584d3fb63a6ee449c83f0f9))

## [2.0.1](https://github.com/mcarvin8/sfmon/compare/v2.0.0...v2.0.1) (2025-12-10)


### Bug Fixes

* address security injection concerns on sf connection commands ([124f633](https://github.com/mcarvin8/sfmon/commit/124f633ede8ef3572c7b4642ebd9090e39db7864))

## [2.0.0](https://github.com/mcarvin8/sfmon/compare/v1.1.0...v2.0.0) (2025-11-25)


### ⚠ BREAKING CHANGES

* Remove support for SCHEDULE_<JOB_ID> and INTEGRATION_USER_NAMES environment variables. All scheduling and user configuration must now be managed through config.json file.

### Features

* remove environment variable support for scheduling and user config ([55b8495](https://github.com/mcarvin8/sfmon/commit/55b8495d0b62622650cf3c256d628269c976e408))

## [1.1.0](https://github.com/mcarvin8/sfmon/compare/v1.0.0...v1.1.0) (2025-11-24)


### Features

* add QUERY_TIMEOUT_SECONDS environment variable ([5f8941d](https://github.com/mcarvin8/sfmon/commit/5f8941d68e36987564ed7c30afa262dd83110556))
* add tech debt monitoring functions ([4795e2a](https://github.com/mcarvin8/sfmon/commit/4795e2af5c4546a4326be0086ab6e5d9378f662f))

## 1.0.0 (2025-11-24)


### Features

* add bulk api and compliance functions ([3631838](https://github.com/mcarvin8/sfmon/commit/36318387e91bb829079ce197da742ae7079c9a23))
* add init grafana dashboard config ([3c13374](https://github.com/mcarvin8/sfmon/commit/3c13374ce90273d42d21c70838e4979d811e8ae5))
* add latest updates ([ea28433](https://github.com/mcarvin8/sfmon/commit/ea2843372f39bc91244e1469c538ed8b929b658f))
* add more function specific files ([6892e17](https://github.com/mcarvin8/sfmon/commit/6892e17838a4d010822f563574393771ff27d408))
* add sample prometheus config with ecs file scraping ([bbb3876](https://github.com/mcarvin8/sfmon/commit/bbb38762eef0772df3f9965c2e5e2e2df67e8d27))
* add schedules ([f7d69d8](https://github.com/mcarvin8/sfmon/commit/f7d69d8a2efe51060567b89c3b9320b86e9037bd))
* add tooling api query function ([4147e95](https://github.com/mcarvin8/sfmon/commit/4147e95daafde652b0af4c9d8d62e92b876ac4c9))
* add validation deploy metrics ([35173ed](https://github.com/mcarvin8/sfmon/commit/35173ed5fc08cbb868589048107268d791b0b2d0))
* backup latest versions ([24c3f44](https://github.com/mcarvin8/sfmon/commit/24c3f44b7428de47c4c9e0af7dc6e16ce60df672))
* expose average page time data ([1356321](https://github.com/mcarvin8/sfmon/commit/13563212932b76ab132cd2b7272cefde404ee6be))
* focus on just 1 org ([ffd77ef](https://github.com/mcarvin8/sfmon/commit/ffd77ef608577d16d5698623a88604f14547b769))
* init commit ([24c5c88](https://github.com/mcarvin8/sfmon/commit/24c5c88967eb15f400610dc47daa038e5ca3b831))
* latest grafana dashboard json ([6e06357](https://github.com/mcarvin8/sfmon/commit/6e063571523973cc7c543c16fa78f256e73a5b94))
* monitor deprecated apex classes ([22847fc](https://github.com/mcarvin8/sfmon/commit/22847fc5779380c4b60e60906d9a4650e4ec3b76))
* pull ecr and iam role into ecs ([f7de6a2](https://github.com/mcarvin8/sfmon/commit/f7de6a235b7611aaad184aaed286e3bbf564a7d1))
* pull sg ([58b4d02](https://github.com/mcarvin8/sfmon/commit/58b4d027c54ddb4a53696fdf1c1fbe4af1aa5e3c))
* push latest updates and redo repo ([8ea7156](https://github.com/mcarvin8/sfmon/commit/8ea71565669d2f6a004372c24d8cbcf07ea2d534))
* re-add infra for prometheus and ecs ([273e685](https://github.com/mcarvin8/sfmon/commit/273e685fa1172be7950d19043dc9fe85c0c8d207))
* readd apex tech debt function ([56c6e95](https://github.com/mcarvin8/sfmon/commit/56c6e95bd7c029c7e71fd967c0510666f9e94ed8))
* remove simple salesforce dependency ([0b7e29a](https://github.com/mcarvin8/sfmon/commit/0b7e29a9c3ced46e5402047bf98ad210643b411d))
* restore simple salesforce and use apscheduler instead of schedule ([1857cee](https://github.com/mcarvin8/sfmon/commit/1857ceebab39c27d73ac6b64e5bbb5ccfcdfc789))
* separate scripts and docker into prd and sbx folders ([87a11a8](https://github.com/mcarvin8/sfmon/commit/87a11a861be169fd05cf15c325737f9548012ace))
* simplify tf structure ([930e640](https://github.com/mcarvin8/sfmon/commit/930e64065fc6061c13c26c1b7f59af512155620c))
* update tech debt functions ([75f8101](https://github.com/mcarvin8/sfmon/commit/75f8101d64188b80073a44d85906f518cb108c65))
* update terraform structure ([3e2d0e2](https://github.com/mcarvin8/sfmon/commit/3e2d0e215ccbdd7b6eb45e4cdd45d11fc0d56a50))
* update to latest dashboard ([c2f1b7d](https://github.com/mcarvin8/sfmon/commit/c2f1b7db94f5ebc6a599050e5032d96ddcd6dd8c))


### Bug Fixes

* add tech debt gauges ([18dbeca](https://github.com/mcarvin8/sfmon/commit/18dbeca52f27891a1479cd0d5715cd85b9af9b21))
* logic on handling apex exceptions ([f521963](https://github.com/mcarvin8/sfmon/commit/f521963a01a6c1d81e5f3ffc7641f25627fa5c6e))
* new scripts path for docker ([62b8ea0](https://github.com/mcarvin8/sfmon/commit/62b8ea0d6b87f8619cb087fd96f48e68bbe57e09))
* remove unused constant ([4588f36](https://github.com/mcarvin8/sfmon/commit/4588f362559d6eaca7f8f307a4364235128b603a))
* remove unused gauge and clear the api limits gauge ([5d24d7d](https://github.com/mcarvin8/sfmon/commit/5d24d7d247821d5850cbade47b6f07ff0d71e400))
* sfmon cluster name ([c0f642a](https://github.com/mcarvin8/sfmon/commit/c0f642a7d79c8cd32145579a059f0bcdc8a094fd))
