# Auth HTTP API v1

Статус: контракт для реализации. Endpoints ещё не реализованы. Нормативные требования
этого документа и [tokens.md](tokens.md) используются auth, links и frontend.
При расхождении с первоначальным AUTH_PLAN эти документы имеют приоритет.
Это собственный API приложения, не реализация OAuth/OIDC.

## Размещение и общие правила

Пользователь выбрал единый site. Production: `https://app.<домен>` — frontend,
`https://api.<домен>` — API; только HTTPS, один регистрируемый домен. В примерах
`app.example.com` и `api.example.com` — заменяемые адреса, не адреса развёртывания.
API reverse proxy направляет `/auth/*` и `/.well-known/jwks.json` в auth, остальные
пути в links. Нужен контроль конфликта существующего slug `auth` перед переключением.
Новый custom slug `auth` будет зарезервирован, ошибка 422.

Dev: frontend `http://localhost:3000`, auth `http://localhost:8001`, links
`http://localhost:8000`. В одном браузерном сценарии нельзя смешивать localhost и 127.0.0.1.
До добавления reverse proxy frontend использует отдельные AUTH_API_URL и LINKS_API_URL.

- Запросы/ответы — JSON UTF-8; POST auth требует `Content-Type: application/json`.
  Неизвестные поля в JSON auth запрещены; неправильное тело — 422.
  Максимальный размер тела auth — 16 KiB, превышение — 413.
- Все ответы `/auth/*`, включая ошибки, содержат `Cache-Control: no-store`.
  Пароли, заголовки Authorization/Cookie/Set-Cookie и тела с токенами не логируются.
- Время в JSON — RFC 3339 UTC (`2026-11-09T10:00:00Z`), UUID — стандартная строка.
- Владелец ссылки берётся только из проверенного `sub`; входной owner_id не принимается.
- Редирект `GET /{slug}` не требует токенов и не проверяет их, даже если браузер прислал
  повреждённый или истёкший Authorization. Сохраняются существующие 302/404.

## Браузерные cookie, Origin и CORS

Access JWT хранится только в памяти frontend. Refresh выдаётся только cookie, не JSON.
Все обращения браузера к auth выполняются с `credentials: "include"`.

| Cookie | Содержимое | Path | HttpOnly | Secure | SameSite | Domain |
| --- | --- | --- | --- | --- | --- | --- |
| `refresh_token` | JWT refresh | `/auth` | да | да | Lax | отсутствует (host-only) |

В dev cookie имеет Secure=false. В production требуется Secure=true.
Refresh Max-Age = оставшиеся целые секунды до абсолютного срока сессии, максимум 2592000;
Expires соответствует этому сроку. Ротация сохраняет абсолютный срок сессии.
Удаление refresh: пустое значение, Max-Age=0, Expires в прошлом и те же Path/Domain/флаги.
После 401 на refresh cookie удаляется; после 403/503 сохраняется.

Origin обязателен для всех POST auth и должен точно совпадать с allowlist
по схеме, хосту и порту. Отсутствующий, `null` или чужой Origin даёт 403 до выполнения
бизнес-операции и изменения cookie. Сервер проверяет Origin и на самом POST-запросе.
Доверенные origins задаются конфигурацией, сравнение по суффиксу домена запрещено.
Cookie SameSite=Lax дополняет эту проверку.

CLI-клиенты также передают разрешённый Origin и используют cookie jar для refresh/logout.
GET /auth/me использует Bearer access. После перезагрузки frontend сразу вызывает
POST /auth/refresh с credentials и JSON-телом `{}`, чтобы получить access в память.

CORS: точный allowlist frontend origins, allow_credentials=true, методы GET/POST/OPTIONS,
заголовки Content-Type/Authorization, expose_headers=WWW-Authenticate.
Preflight OPTIONS проверяет Origin. Для разрешённого origin ответ 204, для остальных
403 без разрешающих CORS-заголовков. Ответы с origin-зависимым CORS включают Vary: Origin.
Запрещены wildcard origins и динамическое доверие произвольным поддоменам.

## Email и пароль

- Регистрация и login используют одну нормализацию email: убрать только внешние ASCII-пробелы,
  привести всю строку к нижнему регистру, проверить формат. В v1 разрешены ASCII email,
  не более 254 символов после нормализации; отображаемое значение совпадает с нормализованным.
  Это политика логинов приложения, включая регистронезависимость local part.
- Не удалять точки, не вырезать `+tag`, не применять специальные правила Gmail и других
  провайдеров. Не допускать управляющих символов, переводов строк и внутренних пробелов.
  Не принимать display name (`Имя <user@example.com>`). MX/DNS-проверка не нужна.
  Поддерживается только dot-atom local part длиной 1–64: ASCII буквы/цифры и
  специальные символы U+0021, U+0023–U+0027, U+002A–U+002B, U+002D, U+002F,
  U+003D, U+003F, U+005E–U+0060, U+007B–U+007E; точка — только между непустыми частями.
  Домен — минимум две DNS-метки по 1–63 ASCII буквы/цифры/дефиса, без дефиса
  в начале/конце и без конечной точки. Quoted local part, IP literals и Unicode email
  в v1 не поддерживаются; punycode-домены допустимы.
- Новый пароль: 15–128 Unicode code points, максимум 512 байт UTF-8; без trim, Unicode
  normalization или изменения регистра. Пробелы разрешены. Не требовать обязательной смеси
  регистра/цифр/спецсимволов и не обрезать пароль. При регистрации все символы, включая
  пробелы, учитываются как введены.
- Login принимает непустой пароль до тех же верхних пределов, без требования минимума 15:
  проверяется точное значение. Это позволяет менять политику регистрации независимо от login.
- Argon2id, нижняя стартовая конфигурация memory_cost=19456 KiB, time_cost=2,
  parallelism=1; перед production замерить нагрузку и при необходимости увеличить стоимость.
  Соль генерируется библиотекой; хеширование выполняется вне event loop.
  Основа стартовых параметров —
  [OWASP Password Storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).

Длина и отсутствие искусственных правил состава соответствуют подходу
[OWASP Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).
Подтверждение email и восстановление пароля в v1 отсутствуют; email нельзя считать подтверждённым.

## JSON-схемы

Ниже JSON Schema 2020-12. Эти схемы задают форму данных; нормализация, длина UTF-8 и
бизнес-проверки дополнительно определены выше. Форматы email/uuid/date-time проверяются сервером,
а не остаются необязательными аннотациями валидатора. Каждый fenced JSON-блок — валидный JSON.

### RegisterRequest

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["email", "password"],
  "properties": {
    "email": {"type": "string", "minLength": 3, "maxLength": 320},
    "password": {"type": "string", "minLength": 15, "maxLength": 128}
  }
}
```

320 — предел сырого email до trim, 254 — после нормализации.
### LoginRequest

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["email", "password"],
  "properties": {
    "email": {"type": "string", "minLength": 3, "maxLength": 320},
    "password": {"type": "string", "minLength": 1, "maxLength": 128}
  }
}
```

### RefreshRequest / LogoutRequest

```json
{"type":"object","additionalProperties":false,"properties":{}}
```

Тело запроса обязательно: пустой объект `{}`. Refresh в теле или query не принимается.

### UserResponse

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["id", "email", "created_at"],
  "properties": {
    "id": {"type": "string", "format": "uuid"},
    "email": {"type": "string", "format": "email", "maxLength": 254},
    "created_at": {"type": "string", "format": "date-time"}
  }
}
```

### TokenResponse

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["access_token", "token_type", "expires_in"],
  "properties": {
    "access_token": {"type": "string", "minLength": 1},
    "token_type": {"const": "bearer"},
    "expires_in": {"type": "integer", "minimum": 1, "maximum": 900}
  }
}
```

### ErrorResponse

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["code", "detail"],
  "properties": {
    "code": {"type": "string", "minLength": 1},
    "detail": {"type": "string", "minLength": 1}
  }
}
```

Эта форма ошибок применяется к auth. Ошибки Bearer-проверки в links используют ту же форму;
существующие ошибки валидации/бизнес-логики links сохраняют `{"detail": "..."}`.
Не отдавать введённый пароль/токен в ошибках валидации.

## Endpoints

| Метод и путь | Аутентификация | Запрос | Успех |
| --- | --- | --- | --- |
| POST /auth/register | Origin | RegisterRequest | 201 UserResponse; login отдельно |
| POST /auth/login | Origin | LoginRequest | 200 TokenResponse + refresh cookie |
| POST /auth/refresh | Origin + refresh cookie | `{}` | 200 TokenResponse + новый refresh |
| POST /auth/logout | Origin, refresh cookie при наличии | `{}` | 204 без тела, удалить refresh |
| GET /auth/me | Bearer access | без тела | 200 UserResponse |
| GET /.well-known/jwks.json | нет | без тела | 200 JWKS, см. tokens.md |

Login создаёт новую сессию и не отзывает сессии других устройств. Регистрация не выдаёт
токены и не заменяет refresh cookie. Me проверяет тип access и audience links по tokens.md,
затем читает текущего пользователя из БД; отсутствующий/отключённый пользователь — 401.

Refresh сверяет JWT, пользователя, сессию и digest; при успехе одноразово погашает старый
refresh и возвращает новую пару. Повтор уже погашенного, ранее выданного токена отзывает
всю его сессию; отзыв фиксируется до ответа 401. Гонки сериализуются блокировкой сессии.
Сбой commit — 503, новая пара не отдаётся. Повтор после потери ответа может завершить сессию;
клиент не повторяет refresh автоматически при сетевой ошибке, предлагает повторный вход.

Logout отзывает сессию после проверки Origin. Сессию определяет проверенный
ранее выданный refresh (в том числе погашенный или истёкший). Истечение JWT можно игнорировать
только для logout, остальные проверки подписи/типов/связи с БД обязательны. Отсутствующий,
повреждённый или неизвестный токен не отзывает чужие сессии: ответ всё равно 204 и очистка cookie.
При недоступности необходимой БД ответ 503, cookie не очищать, чтобы logout можно было повторить.
Идемпотентность logout действует после проверки Origin.

### Ошибки

| HTTP | code | detail / условие |
| --- | --- | --- |
| 401 | invalid_credentials | Неверный email или пароль. Также отключённый пользователь при login. |
| 401 | invalid_token | Токен отсутствует, недействителен или истёк. Включая replay refresh. |
| 403 | origin_not_allowed | Origin запроса отсутствует или не разрешён. |
| 409 | email_taken | Этот email уже зарегистрирован. |
| 413 | request_too_large | Превышен допустимый размер запроса. |
| 415 | unsupported_media_type | Ожидается Content-Type application/json. |
| 422 | invalid_input | Неверный формат ввода. |
| 503 | service_unavailable | Сервис временно недоступен. |

Все 401 защищённых Bearer endpoints: `WWW-Authenticate: Bearer`; при предъявленном
невалидном токене допустимо дополнить `error="invalid_token"`. Login/refresh не являются
Bearer endpoints, этот заголовок на них не требуется. Не раскрывать, какая JWT-проверка упала,
и не отличать неверный пароль от неизвестного email. Регистрация через 409 позволяет узнать
о наличии email — осознанная политика v1. При недоступности БД login/me возвращают 503.
POST auth обрабатывается в порядке размер → Origin → media type → JSON/schema → use case.
Бизнес-операция выполняется после успешного завершения проверок.

## Примеры обмена

POST-запросы ниже содержат обязательный Origin. Браузер отправляет cookie автоматически
при `credentials: "include"`.
Значения токенов обозначены placeholders, не пригодны для проверки подписи.

```http
POST /auth/register HTTP/1.1
Host: api.example.com
Origin: https://app.example.com
Content-Type: application/json

{"email":"Alice@Example.com","password":"a long unique passphrase"}

HTTP/1.1 201 Created
Content-Type: application/json
Cache-Control: no-store

{"id":"b1af0480-8209-4dc5-9993-90d9e537218b","email":"alice@example.com","created_at":"2026-11-09T10:00:00Z"}
```

```http
POST /auth/login HTTP/1.1
Host: api.example.com
Origin: https://app.example.com
Content-Type: application/json

{"email":"alice@example.com","password":"a long unique passphrase"}

HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store
Set-Cookie: refresh_token=<refresh-jwt>; Path=/auth; HttpOnly; Secure; SameSite=Lax; Max-Age=2592000

{"access_token":"<access-jwt>","token_type":"bearer","expires_in":900}
```

```http
POST /auth/refresh HTTP/1.1
Host: api.example.com
Origin: https://app.example.com
Content-Type: application/json
Cookie: refresh_token=<refresh-jwt>

{}

HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store
Set-Cookie: refresh_token=<new-refresh-jwt>; Path=/auth; HttpOnly; Secure; SameSite=Lax; Max-Age=2591100

{"access_token":"<new-access-jwt>","token_type":"bearer","expires_in":900}
```

```http
GET /auth/me HTTP/1.1
Host: api.example.com
Authorization: Bearer <access-jwt>

HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{"id":"b1af0480-8209-4dc5-9993-90d9e537218b","email":"alice@example.com","created_at":"2026-11-09T10:00:00Z"}
```

```http
POST /auth/logout HTTP/1.1
Host: api.example.com
Origin: https://app.example.com
Content-Type: application/json
Cookie: refresh_token=<new-refresh-jwt>

{}

HTTP/1.1 204 No Content
Cache-Control: no-store
Set-Cookie: refresh_token=; Path=/auth; HttpOnly; Secure; SameSite=Lax; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT
```

Пример ошибки: `{"code":"invalid_token","detail":"Токен отсутствует, недействителен или истёк."}`.
После logout access ещё может приниматься до exp с допуском часов (см. tokens.md).

## Контракт links

- `POST /shorten_url`: `{"origin_url":"https://example.com/"}` + Bearer access.
- `POST /custom_url`: то же и `"custom_url":"my-link"`; прежние ограничения slug
  (3–20 символов, `[a-zA-Z0-9_-]`) и глобальная уникальность, плюс резервирование `auth`.
- Явно переданный в JSON `owner_id` отклоняется с 422.
- Успех обоих методов: 200 `{"data":"slug"}`. Без Bearer/с refresh/невалидным access —
  401 без записи в БД; если JWT verifier не может получить необходимый ключ — 503.
- `owner_id` сохраняется из sub. Старые ссылки остаются с nullable owner_id, без миграции
  к выдуманному пользователю. Контракт не добавляет просмотр/удаление/редактирование ссылок.
- `GET /{slug}` сохраняет 302 с Location / 404 независимо от login и доступности auth.

## Критерии приёмки контракта

Реализация должна проверять восстановление access после перезагрузки, разрешённый, чужой,
отсутствующий и null Origin, отклонение чужого Origin на фактическом POST-запросе,
login и регистрацию с нормализацией; точное сохранение пароля; cookie-флаги в dev/prod;
refresh-ротацию, replay и гонку; logout и ошибки БД; me с реальным JWT;
создание ссылок с owner_id; публичный редирект. Использовать существующие фикстуры там,
где они уже выражают нужные зависимости, не создавать их дубликаты.
