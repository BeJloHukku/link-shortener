# Auth

Сервис аутентификации Link Shortener. HTTP-контракт описан в
[auth.md](../../contracts/http/auth.md), контракт JWT и JWKS в
[tokens.md](../../contracts/http/tokens.md).

## Локальный запуск

Требуются Python 3.14, uv и just. Из каталога сервиса:

```sh
cp .env.example .env
just sync
just run
```

- `GET http://localhost:8001/health/live` проверяет, что API запущен.
- `GET http://localhost:8001/health/ready` выполняет `SELECT 1` в PostgreSQL.
  Пока `AUTH_DATABASE_URL` не задан или подключение не работает, ответ будет 503.
- `just check` запускает проверки кода и все тесты, включая PostgreSQL в Docker.
  `just test-fast` запускает тесты без Docker.

В production укажите `AUTH_ENV=prod`, реальный HTTPS issuer, точные HTTPS origins,
`COOKIE_SECURE=true` и адрес отдельной базы `AUTH_DATABASE_URL`.
Разделяйте несколько разрешённых origins запятыми. Для международных доменов используйте Punycode.

Каркас содержит границы слоёв, общий контекст транзакции и HTTP-компоненты.
Таблицы, репозитории с блокировками и пользовательские endpoints добавляются
по следующим шагам плана.
