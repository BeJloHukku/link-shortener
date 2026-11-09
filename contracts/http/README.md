# HTTP-контракты

- [Auth API v1](auth.md): endpoints, JSON-схемы, cookie, Origin, CORS, email/пароли
  и интеграция с links.
- [JWT и JWKS v1](tokens.md): claims, подпись, сроки, сессии, кэш и ротация ключей.

Контракты auth описывают целевую реализацию; наличие документа не означает готовность endpoint.
Текущий API links доступен через `/openapi.json` его работающего сервиса.

Production-схема согласована: frontend и API на одном site, отдельные поддомены app и api.
Конкретный домен задаётся при развёртывании; cross-site размещение не входит в контракт v1.
