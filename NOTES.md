# NOTES — freehand_adv (рабочий форк FreeHand)
Создан 2026-12-18. Путь: ~/projects/freehand_adv/

## Что это
Полный клон microsoft/FreeHand (MIT, github.com/microsoft/FreeHand).
Не заменяет установленный в системе freehand.

## Версии (важно)
- HEAD репо: 3a712af, пакет 0.1.5
- Установленный (uv tool): 0.1.3 — отдельная копия
- Решение: работаем на HEAD; при строгом совпадении — ветка от тега v0.1.3

## Окружение (готово)
- uv sync --extra dev -> .venv (pytest, pyflakes)
- импорт ок: freehand.__version__==0.1.5 (src/freehand/)
- pyflakes чистый; git identity Wireless/wirelessm8@mail.ru
- origin=Wirelessm8/FreeHand (наш форк, пушим сюда); upstream=microsoft/FreeHand

## Команды (из каталога форка)
- Линт:  uv run pyflakes src tests .github/scripts
- Тест:  uv run pytest -q tests/<файл>
- CLI:   uv run freehand ...   (dev-копия)
- runtime/ должен stay stdlib-only py3.9

## Архитектура (разобрано)
- server.py `Hub`: один процесс, один токен, controllers dict, lock,
  busy()=any(c.busy). HTTP ThreadingHTTPServer; POST не блокируется;
  ответ через SSE /api/sessions/<id>/events
- control.py `Controller` (на чат): lock RLock, busy, queued, waiting, worker Thread
- submit(): busy -> в queued (FIFO внутри чата); иначе новый worker, busy=True
- work(): цикл ходов; finally busy=False
- Итог: FIFO есть на уровне ОДНОГО чата; между чатами — параллельно

## Безопасность web
loopback + токен на старте (token_urlsafe(24), кука freehand_token_{порт}
HttpOnly+SameSite=Strict) + пиннинг Host/Origin + CSP frame-ancestors none.
Нет понятия «пользователь»; агент = shell от OS-юзера (wireless).

## Узкое место (таймауты параллельных чатов)
llama-server -np 1 -> один слот инференса; модельные запросы всех чатов
сериализуются на нём. Это источник зависаний, а не очереди freehand.

## Цели
1. Глобальный FIFO по чатам (текущая тема): один чат до конца, остальные ждут.
   - Hub: глобальная queue.Queue + диспетчер; правка Controller.submit
   - Альтернатива: глобальный Semaphore(1)
   - Нужен interrupt, чтобы зависший чат не держал очередь вечно (есть stopping)
2. Мультипользовательность (позже): сложно не UI, а изоляция привилегий (shell)
3. Отдельно: self-hosted TOTP-шлюз перед харнессом

## Следующие шаги
- [ ] Ветка от HEAD (0.1.5) или от v0.1.3?
- [x] GitHub-форк Wirelessm8/FreeHand создан; origin указывает на него
- [ ] feature-branch под FIFO (напр. fifo-queue)
- [ ] Прототип глобальной очереди в Hub + гейт в submit

## Авторизационное окно вместо токена (исследование 2026-12-18)
Задача: заменить «токен в адресе, печатаемый в консоль» на окно авторизации.
Вывод: РЕАЛЬНО минимальными правками. Токен остаётся внутренним секретом;
меняется только «дверь» — вместо ?token=URL показываем логин-форму.

### Как сейчас (0.1.5)
- Hub.__init__ (server.py:240): token = secrets.token_urlsafe(24)
- server.address() (server.py:1306): строка http://127.0.0.1:PORT/?token=TOKEN
- cli.cmd_web (cli.py:937): печатает «Freehand is at URL» + webbrowser.open(URL)
- do_GET (server.py:863): по ?token= сверяет, ставит куку freehand_token_{порт}, 303 на /
- allowed(): Host-пиннинг + Origin + токен (кука или Bearer)
- auth.json = creds провайдеров (ChatGPT), НЕ web-вход

### Дизайн (Подход A — минимальный)
Сохранить hub.token и куку как есть; заменить фронт:
1. GET / без авторизации -> отдавать страницу входа (вместо 403)
2. POST /login -> сверить учётные данные -> при успехе поставить ту же куку
   (freehand_token_{порт}=hub.token) и 303 на /
3. печатать/открывать просто http://127.0.0.1:PORT/ (без токена)
Плюсы: переиспользуем проверенный токен/куку/Host/Origin; минимум кода.
Минус: нужно своё хранилище учётных данных (password hash / TOTP secret).

### Что решить (дизайн-ответвления)
- Способ входа: пароль? TOTP? оба?
- Где хранить: новый файл FREEHAND_HOME/web_auth.json (0600, атомарно,
  как auth.json) — НЕ мешать auth.json провайдеров
- Первый запуск: нет creds -> задать пароль через CLI / показать одноразовый
- Rate-limit попыток входа (от брутфорса)
- Host/Origin-проверка сохраняется и для login-страницы

### PoC (experiments/auth_window_poc.py, порт 8124, НЕ 8123)
Проверено end-to-end:
- GET / без куки -> 303 на /login
- POST /login неверный -> 401
- POST /login верный -> 303 + Set-Cookie (HttpOnly;SameSite=Strict) с токеном
- GET / с кукой -> «приложение»
Токен наружу не отдаётся — пользователь видит только окно входа.

### Грабли, найденные
- parse_qs(bytes) возвращает bytes-ключи -> декодировать тело в str перед парсингом
  (в freehand тело JSON, но для form-эндпоинтов важно)
- bytes-литералы в Python не содержат кириллицу -> HTML через str.encode("utf-8")
- pkill -f <имя> зацепляет собственный шелл, если имя есть в команде -> убивать по PID

## Глобальная FIFO — реализация (ветка fifo-queue)
- src/freehand/fifo.py: GlobalFIFO (enabled/capacity; request/complete/state) + GLOBAL_FIFO singleton.
- control.py: send() — гейт через GLOBAL_FIFO.request (иначе событие globally_queued);
  work() finally — GLOBAL_FIFO.complete() -> begin_queued_turn следующего;
  begin_queued_turn — старт отложенного хода (зеркало первой половины send()).
- cli.py: --global_queue (вкл/выкл, default off), --parallel-chats N (ёмкость, default 1);
  --parallel-chats добавлен в VALUE_OPTIONS (иначе first_message резал значение как задачу).
- Тест: experiments/fifo_state_test.sh (порт 5647) — опрос state.busy: A работает ~4с, B ждёт,
  по завершении A B стартует, затем сам завершается. FIFO подтверждён.
- Лимит параллельных ходов = --parallel-chats (сейчас 1, соответствует llama -np 1).

## Доступ через nginx и авторизация (деплой, ветка fifo-queue)

### Туннель + nginx
- Пользователь не может создавать DNS-записи -> сабдомен отклонён; используется подпуть `/myplain`.
- SSH reverse-туннель: `ssh -R 127.0.0.1:18123:127.0.0.1:8123 ...` (локальный freehand 8123 -> сервер 18123).
  Скрипт `~/Agent/freehand/run_freehand_tunnel.sh` (tunnel-first; FREEHAND_PORT=8123, TUNNEL_PORT=18123,
  BASE_PATH=/myplain, SSH_KEY=~/.ssh/lissewrver, SSH_PORT=5723).
- nginx `sites-available/couchdb.conf`: 80->301 https; 443 для домена; `location /myplain/` и `/api/`
  -> `proxy_pass http://127.0.0.1:18123`; catch-all `/` -> CouchDB 5984.

### FREEHAND_OPEN / FREEHAND_BASE_PATH (server.py)
- `FREEHAND_OPEN=1` — пропускает токен и Host/Origin-гарды freehand (иначе nginx-прокси получает
  «Not this server's host.» / 403). Коммит 0700584.
- `FREEHAND_BASE_PATH=/myplain` — префиксует абсолютные URL ассетов под подпуть. Коммит 7a7bf3a (index.html),
  ea38084 (JS/CSS: `_prefix_js_assets`, не трогает `/api/`).
  Без BASE_PATH страница за подпуть ломается (ассеты 404/уходят не туда).

### Авторизация: cookie-сессия в nginx
- Идея: вход один раз, дальше по cookie (пользователь просил «не спрашивать пароль на каждый элемент»).
- `/__fh_auth` (internal): если нет валидной cookie `fh_access` -> 401; иначе 204.
- `/myplain/` и `/api/`: `auth_request /__fh_auth; error_page 401 = @fh_login;` -> без cookie 302 на вход.
- Cookie `fh_access=<secret>`, Path=/, Max-Age=2592000 (30 дней), HttpOnly, SameSite=Lax.
  Секрет: `openssl rand -hex 24`, лежит в `/tmp/fh_cookie_secret` (локально).

### ВАЖНО: найденная и исправленная дыра (2026-12-19)
- БЫЛО: `/fh-login` с `auth_basic + return 302 + add_header Set-Cookie ... always`.
  `return` обрабатывается в rewrite-фазе РАНЬШЕ access-фазы `auth_basic`, поэтому проверка пароля
  пропускалась, а `always` доваривал Set-Cookie на этот 302. Итог: cookie выдавался ЛЮБОМУ без пароля
  (в access.log только 302, ни одного 401; без WWW-Authenticate). Пользователь в приватке видел сайт
  без входа — это была реальная уязвимость, не кэш.
- СТАЛО: ушёл от капризной связки `auth_basic+return` на форму входа:
  - `/fh-login` = статическая HTML-форма (`/var/www/html/fh-login.html`), без Basic Auth.
  - `/fh-login-check` -> прокси на сервис проверки `127.0.0.1:18124`.
  - Сервис `/opt/fh-auth/fh_login_service.py` (systemd `fh-login.service`, User=root, Restart=always):
    сверяет пароль, при верном отдаёт 302 + Set-Cookie, при неверном 401.
  - Пароль: `sha256(соль+логин:пароль)` в `/etc/nginx/.fh_pass` (chmod 600); логин/пароль те же
    (wireless / 5723376FreeHand), чтобы не менять у пользователя.
- Проверено end-to-end: без cookie -> 302; верный пароль -> 302+cookie; с cookie -> 200 (страница, app.js, /api/state).
- Бэкапы конфигов nginx: .bak, .bak2, .bak3, .bak4-preloginfix, .bak5-preformlogin.

### Теневой бан (защита от брутфорса) — fh_login_service.py
- Счёт неверных попыток по IP (`X-Real-IP` / `X-Forwarded-For`, за nginx).
- После `FAIL_THRESHOLD=5` неверных подряд -> **теневой бан**: в течение бана пароль
  НЕ сверяется с хэшем, и всегда отдаётся тот же 401 «Неверный логин или пароль.»,
  что и при настоящей неудаче (проверено: тело побайтово одинаково, md5 совпадает).
  Брутфорсер не отличает бан от реальной ошибки и «ломает» хэш впустую.
- Длительность теневого бана растёт с каждой повторной ошибке с того же адреса:
  10 -> 20 -> 60 -> 240 -> 1440 минут (24 ч); дальше остаётся 24 ч (`BAN_DURATIONS`).
- После успешного входа история по IP сбрасывается (fails=0, level=0).
- Состояние — в памяти процесса (при `systemctl restart fh-login` сбрасывается).
  Блокировка на уровне потоков (`threading.Lock`), т.к. ThreadingHTTPServer.
