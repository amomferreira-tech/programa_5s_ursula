# SeaTalk Web App SDK 1.5.0

Source: official npm package `@seatalk/web-app-sdk@1.5.0`, file
`dist/seatalk-js-sdk-1.5.0.min.js`.

Tarball: https://registry.npmjs.org/@seatalk/web-app-sdk/-/web-app-sdk-1.5.0.tgz

SHA-256 of the original distribution file:
`9589e94c38e474773196f430711a2d1bc670f08352a947d84a880b70793b2404`.

License: MIT, reproduced in `SEATALK-LICENSE`.

Local privacy patch: the SDK Logger constructor defaults to disabled
(`constructor(e=!0)` → `constructor(e=!1)`, only in the constructor assigning
`this._enabled`). The upstream bridge otherwise logs successful SSO responses,
including the temporary token. No native bridge protocol was changed.

The SDK is self-hosted and loaded only when the user agent identifies SeaTalk.
Normal browsers keep the existing Google/external SeaTalk login.

Official API references:
- https://open.seatalk.io/docs/web-sdk_get-sso-token
- https://open.seatalk.io/docs/verify-sso-token

Deployment uses the existing SEATALK_APP_ID and SEATALK_APP_SECRET. The Workspace
App mobile/desktop URLs must point to the Programa de 5S / page. Users must be in
the SeaTalk app's Service Scope as well as satisfy the existing Programa de 5S access
rules. The token is verified server-side at /sso/v2/verify and is never persisted.
